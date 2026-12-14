#!/usr/bin/env python3
"""Reproducible live-path benchmark (UI-MARKUP -> ui.bin -> real LVGL reload).

Reuses workstream D's :class:`aiui.live.LiveRunner` (the same machinery as
``middleware/tests/python/test_live.py``) on a throwaway copy of
``test_examples/ui-markup/app.ui.xml`` and prints JSON:

  * ``cold_start_ms``            sandbox compile/build + real SDL/LVGL sim start
  * ``compile_ms_median``        A: ``ui_markup.compile_markup`` (parse -> IR)
  * ``serialize_ms_median``      B: ``ui_bin.serialize`` (IR -> deterministic ui.bin)
  * ``host_compile_bin_ms_median`` A+B, without the sim round trip
  * ``attribute_reload_ms``      per-edit ``reload.last_ms`` (C: ``aiui_ui_reload``
                                 + view rebuild inside the running sim)
  * ``attribute_reload_median_ms`` / ``_max_ms`` / ``_wall_median_ms``
  * ``schema_rebuild_ms``        contract/schema edit: rebuild sandbox C + restart
                                 sim with state replayed (wall clock)

The acceptance target for a markup-only edit is ``< 100 ms`` (``live.RELOAD_BUDGET_MS``);
the script fails if any run exceeds the budget.

Usage::

    python3 middleware/tooling/scripts/bench_live.py [--samples 9] [--json-only]

Requires the real simulator toolchain (gcc + cmake + SDL2 + LVGL 9.5.0).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GENERATOR = ROOT / "middleware" / "generator"
FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"
TOOLS = ROOT / "tools"
if str(GENERATOR) not in sys.path:
    sys.path.insert(0, str(GENERATOR))

from aiui import live, ui_bin, ui_markup  # noqa: E402

SETTINGS_TITLE = '<label id="settings_title" text="Settings"'


def _find_lvgl() -> Path | None:
    """LVGL 9.5.0 source, same search order as aiui.live (env, portable, vendor)."""
    candidates: list[Path] = []
    env = os.environ.get("AIUI_LVGL_DIR", "").strip()
    if env:
        candidates.append(Path(env).expanduser())
    candidates += [
        TOOLS / "opt" / "lvgl-9.5.0",
        ROOT / "middleware" / "tooling" / "engine" / "vendor" / "lvgl",
    ]
    for rel in (os.environ.get("AIUI_CI_PROJECT", "test_examples/demo-2s"), "test_examples/demo-2s"):
        candidates.append(ROOT / rel / ".aiui" / "vendor" / "lvgl" / "9.5.0")
    for candidate in candidates:
        if (candidate / "lvgl.h").is_file():
            return candidate.resolve()
    return None


def _toolchain_problem() -> str | None:
    """The portable tools/ tree is optional; system gcc/cmake + vendor LVGL also work."""
    missing = []
    if not (TOOLS / "bin" / "gcc").exists() and not shutil.which("gcc"):
        missing.append("gcc")
    if not (TOOLS / "bin" / "cmake").exists() and not shutil.which("cmake"):
        missing.append("cmake")
    if _find_lvgl() is None:
        missing.append("LVGL 9.5.0 source")
    if missing:
        return (
            "bench_live needs the real simulator toolchain; missing: "
            + ", ".join(missing)
            + " — run middleware/tooling/scripts/bootstrap.sh (or fetch-lvgl)"
        )
    return None


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 2)


def benchmark(*, samples: int = 9) -> dict[str, object]:
    problem = _toolchain_problem()
    if problem:
        raise SystemExit(problem)
    samples = max(1, int(samples))
    lvgl = _find_lvgl()
    if lvgl is not None and not (TOOLS / "opt" / "lvgl-9.5.0" / "lvgl.h").is_file():
        os.environ["AIUI_LVGL_DIR"] = str(lvgl)

    tmp = Path(tempfile.mkdtemp(prefix="aiui-bench-live-"))
    markup = tmp / "app.ui.xml"
    shutil.copy2(FIXTURE, markup)
    original = markup.read_text(encoding="utf-8")
    runner: live.LiveRunner | None = None
    out: dict[str, object] = {"samples": samples, "budget_ms": live.RELOAD_BUDGET_MS}
    try:
        # A/B host compile breakdown (median over 5 runs; the pure Python path).
        compile_ms: list[float] = []
        serialize_ms: list[float] = []
        for _ in range(5):
            started = time.perf_counter()
            ir, diagnostics = ui_markup.compile_markup(original, source_name="app.ui.xml")
            compile_ms.append(_ms(started))
            if [d for d in diagnostics if d.severity == "error"]:
                raise SystemExit(f"fixture does not compile: {diagnostics[:3]}")
            started = time.perf_counter()
            blob = ui_bin.serialize(ir)
            serialize_ms.append(_ms(started))
            if not blob:
                raise SystemExit("ui_bin.serialize returned no bytes")
        out["compile_ms_median"] = round(statistics.median(compile_ms), 2)
        out["serialize_ms_median"] = round(statistics.median(serialize_ms), 2)
        out["host_compile_bin_ms_median"] = round(
            statistics.median(c + s for c, s in zip(compile_ms, serialize_ms)), 2
        )

        # Cold start: sandbox C build + real sim start (first run only).
        started = time.perf_counter()
        runner = live.LiveRunner(tmp)
        runner.start()
        out["cold_start_ms"] = int((time.perf_counter() - started) * 1000)

        # Attribute-only edits -> in-place hot reload (state/screen preserved).
        reload_ms: list[int] = []
        wall_ms: list[float] = []
        for index in range(samples):
            markup.write_text(
                original.replace(SETTINGS_TITLE, f'<label id="settings_title" text="Settings-{index}"'),
                encoding="utf-8",
            )
            started = time.perf_counter()
            result = runner.reload()
            wall = _ms(started)
            if not result.get("ok"):
                raise SystemExit(f"attribute reload failed: {result}")
            if result.get("sources_changed"):
                raise SystemExit("attribute edit unexpectedly triggered a C rebuild")
            reload_ms.append(int((result.get("reload") or {}).get("last_ms") or 0))
            wall_ms.append(wall)
        out["attribute_reload_ms"] = reload_ms
        out["attribute_reload_median_ms"] = statistics.median(reload_ms)
        out["attribute_reload_max_ms"] = max(reload_ms)
        out["attribute_reload_wall_median_ms"] = round(statistics.median(wall_ms), 2)

        # Restore the original markup before the schema edit.
        markup.write_text(original, encoding="utf-8")
        if not runner.reload().get("ok"):
            raise SystemExit("restore reload failed")
        # Contract/schema edit -> sandbox C rebuild + sim restart (state replayed).
        markup.write_text(original.replace('max="30"', 'max="35"'), encoding="utf-8")
        started = time.perf_counter()
        schema = runner.reload()
        out["schema_rebuild_ms"] = int(_ms(started))
        if not schema.get("ok") or not schema.get("sources_changed"):
            raise SystemExit(f"schema edit did not trigger the rebuild path: {schema}")
        state = runner.state()
        out["schema_state_preserved"] = bool(state.get("subjects", {}).get("target_c") is not None)
        out["ok"] = max(reload_ms) < live.RELOAD_BUDGET_MS
        out["reload_budget_ok"] = out["ok"]
        return out
    finally:
        if runner is not None:
            try:
                runner.close()
            except Exception:  # noqa: BLE001 - best effort
                pass
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--samples", type=int, default=9, help="attribute edit/reload samples (default 9)")
    parser.add_argument("--json-only", action="store_true", help="print only the JSON result")
    args = parser.parse_args(argv)
    try:
        result = benchmark(samples=args.samples)
    except SystemExit as exc:
        print(f"BENCH SKIPPED: {exc}", file=sys.stderr)
        return 2
    if not args.json_only:
        print(
            f"cold start {result['cold_start_ms']} ms | host compile+bin "
            f"{result['host_compile_bin_ms_median']} ms | attribute reload median "
            f"{result['attribute_reload_median_ms']} ms, max {result['attribute_reload_max_ms']} ms "
            f"(budget {result['budget_ms']} ms) | schema rebuild {result['schema_rebuild_ms']} ms"
        )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
