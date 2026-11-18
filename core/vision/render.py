"""Drive the simulator for pixel-exact frames, and render HTML references.

Two halves, both standard library only:

* :func:`capture_frames` talks to ``sim_sdl.exe`` over its pipe protocol
  (``GOTO`` / ``CMD`` / ``SET`` / ``SNAP``). ``SNAP`` uses LVGL's software
  snapshot, so the file is exactly ``SCREEN_WIDTH x SCREEN_HEIGHT`` - no window
  frame, no DPI scaling, no desktop compositor. That is the only honest source
  for a pixel diff.
* :func:`render_html` renders an HTML prototype at the display's exact
  viewport with headless Edge/Chrome, which is how a reference image is
  produced when the design came from a web mockup.

A third helper, :func:`compare_project`, glues them to the project layout:
``shots/reference/<page>.png`` vs ``shots/sdl/<page>.png``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from core.vision.diff import Box, CompareOptions, compare_images, write_preview, write_report
from core.vision.png import read_png

__all__ = [
    "FrameRequest",
    "FrameResult",
    "find_simulator",
    "capture_frames",
    "render_html",
    "find_browser",
    "compare_project",
    "default_shots_dir",
]

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# simulator frames
# ---------------------------------------------------------------------------


@dataclass
class FrameRequest:
    """One screen to capture, plus the pipe lines that set up its state."""

    screen: str = ""
    out: str | Path = ""
    lines: list[str] = field(default_factory=list)


@dataclass
class FrameResult:
    screen: str
    path: str
    width: int
    height: int
    state: dict[str, str]
    log: list[str]

    def to_dict(self, include_state: bool = False) -> dict[str, Any]:
        """Compact frame entry.

        The full STATE line of this project is ~2.5 KB and a 76-page batch used
        to return it (plus 8 log lines) for every frame - 1.8 MB of JSON handed
        to the model for no benefit. State is now opt-in and the last frame's
        state is available once, outside the list.
        """
        out: dict[str, Any] = {
            "screen": self.screen,
            "path": self.path,
            "width": self.width,
            "height": self.height,
        }
        if include_state:
            out["state"] = self.state
        return out


def find_simulator(root: Path | None = None) -> Path:
    base = (root or ROOT) / "engine" / "build"
    for name in ("sim_sdl.exe", "sim_sdl"):
        path = base / name
        if path.is_file():
            return path
    raise FileNotFoundError(
        "simulator not built: run `python -m core.cli build <project>` first"
    )


def _state_from_line(line: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for token in line.split()[2:]:
        if "=" not in token:
            continue
        key, _, value = token.partition("=")
        out[key] = value.strip('"')
    return out


class _SimSession:
    """A running sim with a reader thread and predicate waits.

    A thread owns stdout: a text-mode pipe blocks in ``readline()`` until the
    child writes, so polling from the main thread would deadlock the first
    time the simulator is quiet.
    """

    def __init__(self, exe: Path, cwd: Path, env: dict[str, str]):
        self.proc = subprocess.Popen(
            [str(exe)],
            cwd=str(cwd),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self.lines: list[str] = []
        self.state: dict[str, str] = {}
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        assert self.proc.stdout is not None
        for raw in self.proc.stdout:
            line = raw.strip()
            if not line:
                continue
            with self._lock:
                self.lines.append(line)
                if line.startswith("STATE "):
                    self.state = _state_from_line(line)

    def _snapshot(self) -> tuple[list[str], dict[str, str]]:
        with self._lock:
            return list(self.lines), dict(self.state)

    def wait_for(self, predicate, timeout: float, label: str, since: int = 0) -> str | None:
        """Wait for a line matching ``predicate``, scanning from ``since``.

        ``since`` matters: without it the ACK of the previous frame matches the
        next wait and every capture reports the previous frame's answer.
        Process exit ends the wait immediately: reporting "timed out" for a
        simulator that already died hides the real failure.
        """
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            lines, _ = self._snapshot()
            for line in lines[since:]:
                if predicate(line):
                    return line
            if self.proc.poll() is not None:
                return None
            time.sleep(0.02)
        return None

    def send(self, line: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(line.rstrip() + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.write("QUIT\n")
                self.proc.stdin.flush()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def _start_session(exe: Path, env: dict[str, str], boot_timeout: float) -> _SimSession:
    session = _SimSession(exe, exe.parent, env)
    if not session.wait_for(lambda l: l.startswith("STATE "), boot_timeout, "boot"):
        session.close()
        raise RuntimeError("simulator did not report STATE; is the UI built?")
    return session


def _capture_one(
    session: _SimSession,
    request: FrameRequest,
    root: Path | None,
    frame_timeout: float,
) -> FrameResult:
    """Capture a single request; raises ValueError with a readable reason."""
    if request.screen:
        start = len(session.lines)
        session.send("GOTO " + request.screen)
        ack = session.wait_for(
            lambda l: l.startswith("ACK GOTO") or l.startswith("ERR GOTO"),
            frame_timeout,
            "goto",
            since=start,
        )
        if not ack or ack.startswith("ERR"):
            raise ValueError(ack or "GOTO timed out")
    for line in request.lines:
        session.send(line)
        time.sleep(0.02)

    out = Path(request.out)
    if not out.is_absolute():
        out = (root or ROOT) / out
    out.parent.mkdir(parents=True, exist_ok=True)
    start = len(session.lines)
    session.send(f"SNAP {out}")
    ack = session.wait_for(
        lambda l: l.startswith("ACK SNAP") or l.startswith("ERR SNAP"),
        frame_timeout,
        "snap",
        since=start,
    )
    if not ack or ack.startswith("ERR"):
        raise ValueError(ack or "SNAP timed out (the simulator stopped responding)")
    # ACK SNAP <path> screen=<name> <w>x<h>
    w = h = 0
    for token in ack.split():
        if "x" in token and token.replace("x", "").isdigit():
            w, _, h = token.partition("x")
            w, h = int(w), int(h)
    screen = request.screen
    for token in ack.split():
        if token.startswith("screen="):
            screen = token.split("=", 1)[1]
    if not out.is_file():
        raise ValueError(f"SNAP wrote no file ({out})")
    log, state = session._snapshot()
    return FrameResult(
        screen=screen,
        path=str(out),
        width=w or read_png(out).width,
        height=h or read_png(out).height,
        state=state,
        log=log[-8:],
    )


def capture_frames(
    requests: Sequence[FrameRequest],
    root: Path | None = None,
    boot_timeout: float = 20.0,
    frame_timeout: float = 20.0,
    max_restarts: int = 5,
    include_state: bool = False,
) -> dict[str, Any]:
    """Render one PNG per request; returns ``{"frames": [...], "errors": [...]}``.

    Long batches can wedge LVGL's snapshot path on one page (after ~60 screens
    on a 76-page design the native sim stops answering). A wedged simulator is
    not recoverable in-process, so the remaining pages are captured on a fresh
    simulator: the tool reports the page that stalled and still measures the
    rest, instead of losing everything after the first bad frame.
    """
    exe = find_simulator(root)
    env = dict(os.environ)
    env["AIDOGUI_SIM_PIPE"] = "1"
    session: _SimSession | None = None
    frames: list[FrameResult] = []
    errors: list[str] = []
    restarts = 0
    last_state: dict[str, str] = {}
    try:
        session = _start_session(exe, env, boot_timeout)
        for request in requests:
            try:
                frame = _capture_one(session, request, root, frame_timeout)
                last_state = frame.state
                frames.append(frame)
                continue
            except ValueError as exc:
                reason = str(exc)
            if restarts >= max_restarts:
                errors.append(f"{request.screen}: {reason}")
                continue
            # The simulator is wedged or gone: restart and retry this one frame.
            restarts += 1
            session.close()
            session = _start_session(exe, env, boot_timeout)
            try:
                frame = _capture_one(session, request, root, frame_timeout)
                last_state = frame.state
                frames.append(frame)
            except ValueError as exc:
                errors.append(f"{request.screen}: {exc}")
    finally:
        if session is not None:
            session.close()

    result = {
        "frames": [f.to_dict(include_state) for f in frames],
        "errors": errors,
        "restarts": restarts,
        # Partial success is still usable: a batch that captured 75 of 76 pages
        # must not be discarded because one page wedged the native simulator.
        "partial": bool(errors and frames),
        "ok": bool(frames),
    }
    if include_state and last_state:
        result["state"] = last_state
    return result


# ---------------------------------------------------------------------------
# HTML reference rendering
# ---------------------------------------------------------------------------


def find_browser(explicit: str | None = None) -> Path | None:
    if explicit:
        path = Path(explicit)
        return path if path.is_file() else None
    candidates: list[Path] = []
    for var in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if not base:
            continue
        candidates += [
            Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
    for name in ("msedge", "chrome", "chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for path in candidates:
        if path.is_file():
            return path
    return None


def _source_url(source: Path, query: str | None) -> str:
    """A file:// URL with the query string the page expects (``?page=...``).

    The reference prototypes drive their LCD from the query string; without
    this argument a caller had to emit one HTML file per page state.
    """
    url = source.as_uri()
    if query:
        q = str(query).lstrip("?")
        url += ("&" if "?" in url else "?") + q
    return url


def _query_page_name(query: str, index: int) -> str:
    """``page=mainMenu&focus=1`` -> ``mainMenu``; falls back to ``01``."""
    params = urllib.parse.parse_qs(str(query).lstrip("?"))
    for key in ("page", "screen", "id", "base"):
        value = (params.get(key) or [""])[0]
        if value:
            name = re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_")
            if name:
                return name
    return f"{index + 1:02d}"


def render_html(
    html: str | Path,
    out: str | Path,
    width: int,
    height: int,
    browser: str | None = None,
    extra_args: Sequence[str] = (),
    query: str | None = None,
) -> dict[str, Any]:
    """Screenshot an HTML file at exactly ``width x height`` (device scale 1)."""
    source = Path(html).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"html not found: {source}")
    exe = find_browser(browser)
    if not exe:
        raise FileNotFoundError(
            "no headless browser found (Edge or Chrome); pass --browser <exe>"
        )
    target = Path(out).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()  # never report a stale screenshot as a fresh render
    # A private profile keeps the run independent of a browser the user already
    # has open: Chrome/Edge otherwise hand the flags to the running instance and
    # return without writing anything. One fresh profile per call, in the temp
    # dir, removed afterwards - a shared profile made headless Edge hang.
    profile = Path(tempfile.mkdtemp(prefix="mvp-pixel-browser-"))
    args = [
        str(exe),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        "--force-device-scale-factor=1",
        "--allow-file-access-from-files",
        f"--user-data-dir={profile}",
        f"--window-size={int(width)},{int(height)}",
        f"--screenshot={target}",
        *extra_args,
        _source_url(source, query),
    ]
    log_path = profile / "browser.log"
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)
    # Headless Edge/Chrome writes the screenshot and then may sit there for
    # minutes (crashpad / GPU process shutdown). Wait for the FILE, not the
    # process, then stop the process ourselves. Output goes to a file: a pipe
    # would fill up with the browser's own chatter and stall the child.
    deadline = time.monotonic() + 90.0
    last_size = -1
    stable_since = 0.0
    while time.monotonic() < deadline:
        if target.is_file():
            size = target.stat().st_size
            if size > 0 and size == last_size:
                if time.monotonic() - stable_since >= 0.25:
                    break
            else:
                last_size = size
                stable_since = time.monotonic()
        elif proc.poll() is not None:
            break
        time.sleep(0.1)

    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    log_tail = ""
    try:
        log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-1200:]
    except OSError:
        pass
    shutil.rmtree(profile, ignore_errors=True)

    if not target.is_file():
        raise RuntimeError("headless render failed: " + (log_tail or "no screenshot produced"))
    img = read_png(target)
    return {
        "html": str(source),
        "out": str(target),
        "browser": str(exe),
        "width": img.width,
        "height": img.height,
        "requested": [int(width), int(height)],
        "query": query or "",
    }


def render_html_many(
    html: str | Path,
    queries: Sequence[str],
    out_dir: str | Path,
    width: int,
    height: int,
    browser: str | None = None,
) -> dict[str, Any]:
    """Render one PNG per query string, named after its ``page=`` value.

    ``queries`` are the reference prototype's own page selectors
    (``page=mainMenu&focus=1``); this replaces the "emit one HTML file per
    page" workaround that the single-file, no-query signature forced.
    """
    source = Path(html).resolve()
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    files: list[dict[str, Any]] = []
    errors: list[str] = []
    for index, query in enumerate(queries):
        name = _query_page_name(query, index)
        out = target_dir / f"{name}.png"
        try:
            rendered = render_html(source, out, width, height, browser=browser, query=query)
            files.append(
                {
                    "page": name,
                    "query": query,
                    "file": out.name,
                    "out": rendered["out"],
                    "width": rendered["width"],
                    "height": rendered["height"],
                }
            )
        except Exception as exc:  # keep going: one bad page must not stop the batch
            errors.append(f"{name} ({query}): {exc}")
    return {
        "html": str(source),
        "dir": str(target_dir),
        "files": files,
        "errors": errors,
        "ok": bool(files),
    }


# ---------------------------------------------------------------------------
# project layout + batch comparison
# ---------------------------------------------------------------------------

#: Where the three pixel sources live, relative to ``projects/<name>/``.
SHOT_SOURCES = ("reference", "canvas", "sdl")


def default_shots_dir(project_root: Path, source: str) -> Path:
    return Path(project_root) / "shots" / source


def _reference_index(directory: Path) -> dict[str, Path]:
    """Map a stem (screen name) to a PNG, case-insensitively."""
    index: dict[str, Path] = {}
    if not directory.is_dir():
        return index
    for path in sorted(directory.rglob("*.png")):
        index.setdefault(path.stem.lower(), path)
    return index


def compare_project(
    project_root: Path,
    screens: Sequence[str],
    source: str = "sdl",
    reference_dir: Path | None = None,
    options: CompareOptions | None = None,
    boxes_by_screen: dict[str, list[Box]] | None = None,
    preview_scale: int = 1,
) -> dict[str, Any]:
    """Diff ``shots/reference`` against ``shots/<source>`` for each screen.

    Missing pairs are reported, not raised: a first run usually has references
    for some pages only, and the agent needs to see which ones it can measure.
    """
    opts = options or CompareOptions()
    ref_dir = Path(reference_dir) if reference_dir else default_shots_dir(project_root, "reference")
    cur_dir = default_shots_dir(project_root, source)
    refs = _reference_index(ref_dir)
    curs = _reference_index(cur_dir)
    diff_dir = Path(project_root) / "shots" / "diff"
    diff_dir.mkdir(parents=True, exist_ok=True)

    pages: list[dict[str, Any]] = []
    for screen in screens:
        key = screen.lower()
        ref_path = refs.get(key)
        cur_path = curs.get(key)
        row: dict[str, Any] = {"screen": screen}
        if not ref_path:
            row["status"] = "no_reference"
            row["hint"] = f"put the reference PNG at {ref_dir}/{screen}.png"
            pages.append(row)
            continue
        if not cur_path:
            row["status"] = "no_frame"
            row["hint"] = f"render the frame first ({cur_dir}/{screen}.png)"
            pages.append(row)
            continue
        report = compare_images(
            read_png(ref_path),
            read_png(cur_path),
            opts,
            (boxes_by_screen or {}).get(screen),
            reference_path=str(ref_path),
            current_path=str(cur_path),
        )
        preview = diff_dir / f"{screen}.diff.png"
        write_preview(preview, read_png(ref_path), read_png(cur_path), opts.threshold, preview_scale)
        write_report(diff_dir / f"{screen}.json", report)
        row.update(
            {
                "status": "compared",
                "pass": report["pass"],
                "diff_ratio": report.get("diff_ratio"),
                "mean_abs_diff": report.get("mean_abs_diff"),
                "changed_pixels": report.get("changed_pixels"),
                "diff_bbox": report.get("diff_bbox"),
                "background_delta": (report.get("background") or {}).get("delta"),
                "notes": report.get("notes") or [],
                "preview": str(preview),
                "report": str(diff_dir / f"{screen}.json"),
                "regions": len(report.get("regions") or []),
                "top_hint": (report.get("regions") or [{}])[0].get("hint") if report.get("regions") else None,
            }
        )
        pages.append(row)

    compared = [p for p in pages if p.get("status") == "compared"]
    ratios = [p["diff_ratio"] for p in compared if p.get("diff_ratio") is not None]
    summary = {
        "project": project_root.name,
        "source": source,
        "reference_dir": str(ref_dir),
        "frame_dir": str(cur_dir),
        "screens": len(screens),
        "compared": len(compared),
        "missing_reference": sum(1 for p in pages if p.get("status") == "no_reference"),
        "missing_frame": sum(1 for p in pages if p.get("status") == "no_frame"),
        "passed": sum(1 for p in compared if p.get("pass")),
        "failed": sum(1 for p in compared if not p.get("pass")),
        "mean_diff_ratio": round(sum(ratios) / len(ratios), 6) if ratios else None,
        "worst": max(compared, key=lambda p: p.get("diff_ratio") or 0)["screen"] if compared else None,
        "pages": pages,
    }
    write_report(Path(project_root) / "shots" / f"summary-{source}.json", summary)
    return summary