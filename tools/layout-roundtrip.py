#!/usr/bin/env python3
"""Round-trip a project through the layout XML tools.

    python tools/layout-roundtrip.py <name> [--keep]

Proves the promise "the markup is a faithful view of the design":

1. `get_layout_xml` renders the design as markup;
2. `lint_layout_xml` must accept that markup (0 errors);
3. `apply_layout_xml` in `patch` mode writes it back;
4. the design JSON must be **byte-identical** afterwards.

A non-zero exit means the emitter or the parser lost or changed something.
The probe runs on a copy under `engine/build/probe/`, so the real project is
never touched. `--keep` leaves the copy behind for inspection.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run_steps(steps: list[dict], probe_dir: pathlib.Path, tag: str) -> list[dict]:
    steps_file = probe_dir / f"steps-{tag}.json"
    out_file = probe_dir / f"result-{tag}.json"
    steps_file.write_text(json.dumps(steps, ensure_ascii=False), encoding="utf-8")
    proc = subprocess.run(
        ["node", str(ROOT / "scripts" / "mcp-cli.mjs"), "--steps", str(steps_file),
         "--out", str(out_file), "--timeout", "300000"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if not out_file.is_file():
        print(proc.stdout[-800:], proc.stderr[-800:], file=sys.stderr)
        raise SystemExit(1)
    return json.loads(out_file.read_text(encoding="utf-8"))["results"]


def payload(result: dict) -> dict:
    if not result.get("text"):
        return {}
    try:
        return json.loads(result["text"])
    except json.JSONDecodeError:
        return {"error": result["text"]}


def main(argv: list[str]) -> int:
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    name = argv[0]
    keep = "--keep" in argv
    source = ROOT / "projects" / name / f"{name}.eez-project"
    if not source.is_file():
        print(f"no design file: {source}", file=sys.stderr)
        return 2

    probe_dir = ROOT / "engine" / "build" / "probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    probe = probe_dir / f"{name}.eez-project"
    shutil.copyfile(source, probe)
    original = json.loads(probe.read_text(encoding="utf-8"))
    url = str(probe).replace("\\", "/")

    emitted = payload(run_steps([{"tool": "get_layout_xml", "args": {"path": url}}], probe_dir, "emit")[0])
    if "xml" not in emitted:
        print("get_layout_xml failed:", emitted.get("error") or emitted, file=sys.stderr)
        return 1
    print(f"{name}: {len(emitted['screens'])} screens, "
          f"{sum(s['widgets'] for s in emitted['screens'])} widgets, "
          f"{len(emitted['xml'])} markup chars")
    lint = emitted["lint"]
    print(f"  emit lint: {'ok' if lint['valid'] else 'FAILED'} "
          f"({len(lint['errors'])} errors, {len(lint['warnings'])} warnings)")
    if not lint["valid"]:
        for error in lint["errors"][:10]:
            print("   ", error)
        return 1
    if emitted.get("unsupported_style_props"):
        print("  unsupported style props:", emitted["unsupported_style_props"])

    applied = payload(run_steps([{
        "tool": "apply_layout_xml",
        "args": {"path": url, "xml": emitted["xml"], "mode": "patch", "export": False},
    }], probe_dir, "patch")[0])
    if "applied" not in applied:
        print("apply_layout_xml failed:", applied.get("error") or applied, file=sys.stderr)
        return 1
    counts = applied["applied"]["screens"]
    print("  patch: " + ", ".join(
        f"{s['screen']} +{s['created']} ~{s['updated']} -{s['removed']}" for s in counts[:4]
    ) + (" ..." if len(counts) > 4 else ""))

    after = json.loads(probe.read_text(encoding="utf-8"))
    identical = after == original
    print(f"  byte-identical after round-trip: {identical}")
    if not keep:
        shutil.rmtree(probe_dir, ignore_errors=True)
    return 0 if identical else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))