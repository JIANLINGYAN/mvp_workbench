#!/usr/bin/env python3
"""Regenerate the committed UI-BIN golden fixture from ``ir_home.json``.

    python3 middleware/tests/python/fixtures/ui_bin/build_fixture.py

The fixture is the shared, tiny ``ui.bin`` used by the Python tests and by the
C runtime-loader tests (workstream C) so neither has to wait for the markup
frontend (workstream A) or a full project build.  The output is deterministic:
running this script twice must produce byte-identical ``ui.bin``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
GENERATOR = ROOT / "middleware" / "generator"


def _import_ui_bin():
    if str(GENERATOR) not in sys.path:
        sys.path.insert(0, str(GENERATOR))
    from aiui import ui_bin  # noqa: PLC0415

    return ui_bin


def build(ir_path: Path = HERE / "ir_home.json", output_path: Path = HERE / "ui.bin") -> bytes:
    """Serialize ``ir_path`` and (over)write ``output_path``; returns the bytes."""
    ui_bin = _import_ui_bin()
    ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
    blob = ui_bin.serialize(ir)
    Path(output_path).write_bytes(blob)
    return blob


def main() -> int:
    ui_bin = _import_ui_bin()
    blob = build()
    print(f"wrote {HERE / 'ui.bin'} ({len(blob)} bytes)")
    print(f"sha256 {ui_bin.sha256(blob)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
