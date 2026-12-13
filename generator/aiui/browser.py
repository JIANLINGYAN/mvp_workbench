"""Headless browser discovery and deterministic screenshots.

Two capture paths exist:

* **CDP** (default): a real page session that waits for ``document.fonts.ready``
  and two animation frames before capturing.  This is what makes text
  deterministic; ``chrome --screenshot`` raced with web-font application.
* **flag** (``AIUI_BROWSER_MODE=flag``): the old one-shot ``--screenshot``
  path, kept only for hosts where remote debugging is blocked.

Chrome/Edge/Chromium/Brave is the only external dependency of the design loop, so a missing
browser is an environment error with an install hint.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from .errors import AIUIError, EnvironmentError

COMMON_NAMES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "chrome",
    "msedge",
    "microsoft-edge",
    "headless_shell",
    "brave-origin",
    "brave-origin-stable",
    "brave-browser",
    "brave",
)

WINDOWS_PATHS = (
    r"Microsoft\Edge\Application\msedge.exe",
    r"Google\Chrome\Application\chrome.exe",
)


def _playwright_candidates() -> list[Path]:
    roots: list[Path] = []
    env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env:
        roots.append(Path(env))
    roots += [
        Path.home() / ".cache" / "ms-playwright",
        Path.cwd() / ".tmp" / "cache" / "ms-playwright",
    ]
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for pattern in (
            "chromium-*/chrome-linux/chrome",
            "chromium_headless_shell-*/chrome-linux/headless_shell",
            "chromium-*/chrome-win/chrome.exe",
        ):
            found.extend(sorted(root.glob(pattern), reverse=True))
    return found


def find_browser(explicit: str | Path | None = None) -> Path:
    """Locate a Chrome/Edge/Chromium/Brave binary or raise EnvironmentError."""
    if explicit:
        path = Path(explicit).expanduser()
        if path.is_file():
            return path.resolve()
        raise EnvironmentError(
            "ENV001",
            f"browser not found: {path}",
            "pass --browser <path to chrome/edge> or install Chromium",
        )

    env = os.environ.get("AIUI_BROWSER")
    if env and Path(env).is_file():
        return Path(env).resolve()

    for name in COMMON_NAMES:
        found = shutil.which(name)
        if found:
            return Path(found).resolve()

    for candidate in _playwright_candidates():
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate.resolve()

    for var in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if not base:
            continue
        for rel in WINDOWS_PATHS:
            path = Path(base) / rel
            if path.is_file():
                return path.resolve()

    raise EnvironmentError(
        "ENV001",
        "no headless Chrome/Edge/Chromium found",
        "install Chrome/Chromium or set AIUI_BROWSER=/path/to/chrome; "
        "the design stage needs it for screenshots and scenario self-tests",
    )


def _as_url(target: str | Path) -> str:
    text = str(target)
    if re.match(r"^[a-z]+://", text):
        return text
    return Path(target).resolve().as_uri()


def _png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as fh:
            head = fh.read(24)
    except OSError:
        return None
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def screenshot(
    target: str | Path,
    out: str | Path,
    *,
    width: int,
    height: int,
    browser: str | Path | None = None,
    require_aiui_ready: bool = True,
    extra_args: list[str] | None = None,
    timeout: float = 45.0,
    virtual_time_ms: int = 2000,
) -> dict[str, Any]:
    """Screenshot a file/URL at exactly width x height.  Returns metadata."""
    if os.environ.get("AIUI_BROWSER_MODE") == "flag":
        return _screenshot_flag(
            target,
            out,
            width=width,
            height=height,
            browser=browser,
            extra_args=extra_args,
            timeout=timeout,
            virtual_time_ms=virtual_time_ms,
        )

    from .cdp import Browser

    output = Path(out).resolve()
    last: AIUIError | None = None
    for attempt in range(3):
        try:
            with Browser(browser=browser, timeout=timeout) as page:
                page.set_viewport(width, height)
                page.navigate(_as_url(target), require_aiui_ready=require_aiui_ready)
                info = page.screenshot(output)
                info["browser"] = str(page.exe)
                info["attempts"] = attempt + 1
                return info
        except AIUIError as exc:
            # Font decode / first-paint races are transient in headless Chrome;
            # a fresh profile + forced font load almost always fixes them.
            last = exc
            if exc.code not in ("ENV_FONT", "ENV_JS", "ENV_CDP"):
                raise
            time.sleep(0.2)
    assert last is not None
    raise last


def _screenshot_flag(
    target: str | Path,
    out: str | Path,
    *,
    width: int,
    height: int,
    browser: str | Path | None = None,
    extra_args: list[str] | None = None,
    timeout: float = 45.0,
    virtual_time_ms: int = 2000,
) -> dict[str, Any]:
    exe = find_browser(browser)
    target_path = Path(out).resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if target_path.exists():
        target_path.unlink()

    tmp = Path(tempfile.mkdtemp(prefix="aiui-chrome-"))
    try:
        home = tmp / "home"
        profile = tmp / "profile"
        home.mkdir()
        args = [
            str(exe),
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--disable-crash-reporter",
            "--disable-extensions",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            "--force-color-profile=srgb",
            "--font-render-hinting=none",
            f"--window-size={width},{height}",
            f"--user-data-dir={profile}",
            f"--screenshot={target_path}",
            f"--virtual-time-budget={virtual_time_ms}",
            "--run-all-compositor-stages-before-draw",
            "--no-first-run",
            "--no-default-browser-check",
            *(
                extra_args
                if extra_args is not None
                else ["--disable-lcd-text"]
            ),
        ]
        env = dict(os.environ)
        env["HOME"] = str(home)
        env["XDG_CONFIG_HOME"] = str(home / ".config")
        try:
            proc = subprocess.run(
                [*args, _as_url(target)],
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            raise AIUIError(
                "ENV004",
                f"browser timed out after {timeout:.0f}s",
                "the page may be stuck; check design/prototype.html for JS errors",
                exit_code=3,
            ) from None
        if not target_path.is_file():
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            tail = detail[-1] if detail else "no output"
            raise AIUIError(
                "ENV002",
                f"screenshot failed: {tail}",
                "run the prototype in a browser and check the JS console",
                exit_code=3,
                details={"browser": str(exe), "target": str(target)},
            )
        size = _png_size(target_path)
        if size != (width, height):
            raise AIUIError(
                "ENV003",
                f"screenshot is {size}, expected {(width, height)}",
                "the page is scrolling or scaling; shot mode must set body margin 0 "
                "and the device canvas to the exact display size",
                exit_code=3,
            )
        return {
            "ok": True,
            "path": str(target_path),
            "width": width,
            "height": height,
            "browser": str(exe),
            "bytes": target_path.stat().st_size,
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def dump_dom(
    target: str | Path,
    *,
    browser: str | Path | None = None,
    timeout: float = 45.0,
    virtual_time_ms: int = 2000,
    require_aiui_ready: bool = False,
) -> str:
    from .cdp import Browser

    with Browser(browser=browser, timeout=timeout) as page:
        page.navigate(_as_url(target), require_aiui_ready=require_aiui_ready)
        return page.html()


def run_selftest(
    target: str | Path,
    *,
    browser: str | Path | None = None,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Run the prototype's scenario self-test and return its JSON result."""
    from .cdp import Browser

    last: AIUIError | None = None
    for attempt in range(3):
        try:
            with Browser(browser=browser, timeout=timeout) as page:
                page.navigate(_as_url(target), require_aiui_ready=True, require_fonts=False)
                return page.selftest()
        except AIUIError as exc:
            last = exc
            if exc.code not in ("ENV_FONT", "ENV_JS", "ENV_CDP"):
                raise
            time.sleep(0.15)
    assert last is not None
    raise last


def wait_for_file(path: Path, *, timeout: float = 5.0) -> bool:
    """Small helper for callers that stream a file (kept for tooling)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.is_file() and path.stat().st_size > 0:
            return True
        time.sleep(0.05)
    return path.is_file()
