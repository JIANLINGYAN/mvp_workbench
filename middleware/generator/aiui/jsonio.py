"""Small JSON helpers: canonical bytes, atomic writes, readable parse errors."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .errors import AIUIError


def compact(obj: Any) -> str:
    """Canonical JSON used for hashing and for embedding in HTML."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def pretty(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n"


def read_json(path: Path, *, what: str = "JSON file") -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise AIUIError(
            "E_NOT_FOUND",
            f"{what} not found: {path}",
            "run `aiui design new --project <dir>` first, or pass --project",
        ) from None
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        line = text.splitlines()[exc.lineno - 1] if exc.lineno - 1 < len(text.splitlines()) else ""
        raise AIUIError(
            "E_JSON",
            f"{what} is not valid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}",
            f"offending line: {line.strip()[:160]}",
        ) from None


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic replace so an interrupted run never leaves a half-written spec.
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o644)
        except OSError:
            pass
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def write_json(path: Path, obj: Any, *, canonical: bool = False) -> None:
    write_text(path, compact(obj) + "\n" if canonical else pretty(obj))


def read_text(path: Path, *, what: str = "file") -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise AIUIError("E_NOT_FOUND", f"{what} not found: {path}", "") from None
