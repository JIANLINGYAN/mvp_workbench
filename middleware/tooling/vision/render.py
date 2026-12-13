"""Render an HTML prototype to a pixel-exact reference PNG.

Standard library only. Headless Edge/Chrome at ``width x height`` with device
scale 1, a private profile per call, and a wait-for-file strategy (the browser
process often lingers after the screenshot is written).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Sequence

from middleware.tooling.vision.png import read_png

__all__ = ["find_browser", "render_html", "render_html_many"]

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
