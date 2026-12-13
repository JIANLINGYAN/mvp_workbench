"""End-to-end verification: build, tests, scenarios, pixels, structure, perf.

The report is deliberately agent-shaped: one JSON file with per-screen metrics
and a small list of ``next_actions`` that point at the design instead of the
generated C.
"""

from __future__ import annotations

import base64
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import build as build_mod
from .errors import AIUIError
from .hashing import sha256_file
from .jsonio import read_json, write_json, write_text
from .paths import COMPONENT_ROOT, Project
from . import workflow as wfmod

sys.path.insert(0, str(COMPONENT_ROOT))
try:
    from middleware.tooling.devpanel.client import SimClient
    from middleware.tooling.vision import CompareOptions, compare_files, create_heatmap
except Exception:  # noqa: BLE001
    SimClient = None  # type: ignore


TYPE_MAP = {
    "obj": {"obj"},
    "button": {"button"},
    "label": {"label"},
    "image": {"image"},
    "slider": {"slider"},
    "bar": {"bar"},
    "arc": {"arc"},
    "switch": {"switch"},
    "checkbox": {"checkbox"},
    "dropdown": {"dropdown"},
    "roller": {"roller"},
    "led": {"obj"},
    "line": {"obj"},
}


def _flatten_ir(ir: dict[str, Any], screen_id: str | None = None) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for screen in ir.get("screens") or []:
        if screen_id and screen.get("id") != screen_id:
            continue
        stack = [screen.get("root")]
        while stack:
            node = stack.pop()
            if not isinstance(node, dict):
                continue
            nid = node.get("id")
            if nid:
                out[nid] = node
            for child in node.get("children") or []:
                stack.append(child)
    return out


def _flatten_tree(tree: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}

    def walk(node: dict[str, Any]) -> None:
        name = node.get("name")
        if name:
            out[name] = node
        for child in node.get("children") or []:
            walk(child)

    walk(tree)
    return out


def _geometry(node: dict[str, Any]) -> tuple[int, int, int, int] | None:
    layout = node.get("layout") or {}
    if layout.get("type", "abs") != "abs":
        return None
    pos = layout.get("pos")
    size = layout.get("size")
    if not pos or not size:
        return None
    return (int(pos[0]), int(pos[1]), int(size[0]), int(size[1]))


def structure_diff(ir: dict[str, Any], tree: dict[str, Any], *, pos_tol: int = 2, screen_id: str | None = None) -> dict[str, Any]:
    expected = _flatten_ir(ir, screen_id)
    actual = _flatten_tree(tree)
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    matched = 0
    type_mismatch: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    text_mismatch: list[dict[str, Any]] = []
    for nid in sorted(set(expected) & set(actual)):
        exp, act = expected[nid], actual[nid]
        typ = exp.get("type", "obj")
        if act.get("type") not in TYPE_MAP.get(typ, {typ}):
            type_mismatch.append({"id": nid, "expected": typ, "actual": act.get("type")})
            continue
        geo = _geometry(exp)
        if geo and typ != "label":
            ax, ay = int(act.get("x", 0)), int(act.get("y", 0))
            aw, ah = int(act.get("w", 0)), int(act.get("h", 0))
            if abs(ax - geo[0]) > pos_tol or abs(ay - geo[1]) > pos_tol or abs(aw - geo[2]) > pos_tol or abs(ah - geo[3]) > pos_tol:
                moved.append({"id": nid, "expected": list(geo), "actual": [ax, ay, aw, ah]})
                continue
        binds = exp.get("bind")
        has_text_bind = any(isinstance(b, dict) and b.get("prop") == "text" for b in (binds if isinstance(binds, list) else [binds] if binds else []))
        if typ in ("label", "checkbox") and not has_text_bind and exp.get("props", {}).get("text") is not None:
            if act.get("text") != exp["props"]["text"]:
                text_mismatch.append({"id": nid, "expected": exp["props"]["text"], "actual": act.get("text")})
                continue
        matched += 1
    denom = 2 * matched + len(missing) + len(extra) + len(type_mismatch) + len(moved)
    f1 = (2 * matched / denom) if denom else 1.0
    return {
        "f1": round(f1, 4),
        "matched": matched,
        "missing": missing,
        "extra": extra,
        "type_mismatch": type_mismatch,
        "moved": moved,
        "text_mismatch": text_mismatch,
        "expected_nodes": len(expected),
        "actual_nodes": len(actual),
    }


def _budget(project: Project, strict: bool) -> dict[str, Any]:
    defaults = {
        "pixel": {"max_ratio": 0.04, "max_mean": 8.0},
        "structure": {"f1_min": 0.95, "pos_tol": 2},
        "perf": {"heap_used_max": 1048576},
    }
    path = project.root / "budget.json"
    if path.is_file():
        try:
            data = read_json(path, what="budget")
            for key, value in defaults.items():
                merged = dict(value)
                merged.update(data.get(key) or {})
                defaults[key] = merged
        except AIUIError:
            pass
    if strict:
        defaults["pixel"]["max_ratio"] = min(defaults["pixel"]["max_ratio"], 0.01)
        defaults["pixel"]["max_mean"] = min(defaults["pixel"]["max_mean"], 2.0)
        defaults["structure"]["f1_min"] = max(defaults["structure"]["f1_min"], 0.98)
    return defaults


def _render_shot(project: Project, sim: str, shot: dict[str, Any], out: Path) -> dict[str, Any]:
    client = SimClient(sim, project.root)
    try:
        # Drain the app's initial published states before overriding for a shot;
        # otherwise the pending SCREEN=0 resets the forced screen on the next tick.
        client.tick(20)
        screen = shot.get("screen")
        if screen:
            client.force_screen(screen)
        for name, value in (shot.get("set") or {}).items():
            if isinstance(value, bool):
                value = "true" if value else "false"
            client.set_state(name, value)
        client.tick(120)
        state = client.state()
        tree = client.tree()
        perf = client.perf()
        client.snap(out)
        return {"state": state, "tree": tree, "perf": perf}
    finally:
        client.close()


def _leak_check(project: Project, sim: str, ir: dict[str, Any]) -> dict[str, Any]:
    client = SimClient(sim, project.root)
    try:
        client.tick(50)
        before = client.perf()
        screens = [s["id"] for s in ir.get("screens") or []] or ["main"]
        for i in range(200):
            client.force_screen(screens[i % len(screens)])
            client.tick(10)
        after = client.perf()
        delta = int(after.get("heap_used", 0)) - int(before.get("heap_used", 0))
        return {"before": before.get("heap_used"), "after": after.get("heap_used"), "delta": delta, "pass": delta <= 4096}
    finally:
        client.close()


def _html_report(report: dict[str, Any], out: Path) -> Path:
    rows = []
    for screen in report.get("screens") or []:
        def img(path: str | None) -> str:
            if not path or not Path(path).is_file():
                return ""
            data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
            return f'<img src="data:image/png;base64,{data}" style="max-width:320px;border:1px solid #ddd"/>'

        pixel = screen.get("pixel") or {}
        struct = screen.get("structure") or {}
        rows.append(
            "<section><h2>"
            + screen["name"]
            + f" <small>{'PASS' if screen.get('pass') else 'FAIL'}</small></h2>"
            + '<div style="display:flex;gap:12px;flex-wrap:wrap">'
            + img(screen.get("reference"))
            + img(screen.get("current"))
            + img(screen.get("heatmap"))
            + "</div><pre>"
            + json.dumps(
                {
                    "pixel": {k: pixel.get(k) for k in ("diff_ratio", "changed_pixels", "mean_abs_diff", "pass")},
                    "structure": {k: struct.get(k) for k in ("f1", "missing", "moved", "type_mismatch")},
                    "perf": screen.get("perf"),
                },
                ensure_ascii=False,
                indent=2,
            )
            + "</pre></section>"
        )
    html = (
        "<!doctype html><meta charset='utf-8'><title>aiui verify</title>"
        "<style>body{font-family:system-ui;margin:24px}section{border-top:1px solid #ddd;padding:12px 0}pre{background:#f6f6f6;padding:8px}</style>"
        f"<h1>aiui verify — {'PASS' if report.get('ok') else 'FAIL'}</h1>"
        f"<p>{report.get('summary', '')}</p>"
        + "".join(rows)
        + "</body>"
    )
    path = out / "report.html"
    write_text(path, html)
    return path


def verify(project: Project, *, rebuild: bool = True, strict: bool = False) -> dict[str, Any]:
    if SimClient is None:
        raise AIUIError("ENV_VERIFY", "simulator client/vision tools unavailable", "the component checkout is incomplete")
    budget = _budget(project, strict)
    if rebuild:
        build_info = build_mod.build(project)
    else:
        build_info = read_json(project.root / "build" / "build.json", what="build.json")
    tests = build_mod.run_tests(project)
    size_info = build_mod.size(project)

    from . import lint as lint_mod

    lint_report = lint_mod.run(project)
    expected = read_json(project.ir_path, what="IR")
    ref_index_path = project.root / "reference" / "index.json"
    ref_index = read_json(ref_index_path, what="reference index") if ref_index_path.is_file() else {"shots": []}
    shots = ref_index.get("shots") or []
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    report_dir = project.aiui_dir / "reports" / f"verify-{stamp}"
    (report_dir / "shots").mkdir(parents=True, exist_ok=True)
    (report_dir / "heatmaps").mkdir(parents=True, exist_ok=True)

    screen_reports: list[dict[str, Any]] = []
    failures: list[str] = []
    sim = build_info.get("sim")
    if not sim:
        failures.append("simulator binary missing")
    for shot in shots:
        name = shot.get("name", "shot")
        reference = project.root / "reference" / shot.get("file", "")
        current = report_dir / "shots" / f"{name}.png"
        result: dict[str, Any] = {"name": name, "reference": str(reference), "current": str(current)}
        if sim and reference.is_file():
            rendered = _render_shot(project, sim, shot, current)
            result["state"] = rendered["state"]
            result["perf"] = rendered["perf"]
            opts = CompareOptions(
                max_ratio=float(budget["pixel"]["max_ratio"]),
                max_mean=float(budget["pixel"]["max_mean"]),
                shift_search=6,
            )
            pixel = compare_files(reference, current, opts)
            result["pixel"] = pixel
            result["structure"] = structure_diff(
                expected,
                rendered["tree"],
                pos_tol=int(budget["structure"]["pos_tol"]),
                screen_id=shot.get("screen"),
            )
            heat = report_dir / "heatmaps" / f"{name}.png"
            try:
                from middleware.tooling.vision import HeatmapOptions, create_heatmap

                create_heatmap(reference, current, heat, options=HeatmapOptions(mode="overlay"))
                result["heatmap"] = str(heat)
            except Exception:  # noqa: BLE001
                pass
            result["pass"] = bool(pixel.get("pass")) and float(result["structure"]["f1"]) >= float(budget["structure"]["f1_min"])
            if not pixel.get("pass"):
                failures.append(f"{name}: pixels {pixel.get('summary', '')}")
            if float(result["structure"]["f1"]) < float(budget["structure"]["f1_min"]):
                failures.append(f"{name}: structure F1 {result['structure']['f1']} < {budget['structure']['f1_min']}")
            heap = int(rendered["perf"].get("heap_used", 0)) if isinstance(rendered.get("perf"), dict) else 0
            if heap > int(budget["perf"]["heap_used_max"]):
                failures.append(f"{name}: heap_used {heap} > {budget['perf']['heap_used_max']}")
        else:
            result["pass"] = False
            failures.append(f"{name}: reference image missing")
        screen_reports.append(result)

    leak = None
    if sim:
        leak = _leak_check(project, sim, expected)
        if not leak["pass"]:
            failures.append(f"leak: heap delta {leak['delta']} bytes over 200 screen switches")
    if not tests.get("ok"):
        failures.append("generated C tests failed")
    if not lint_report.get("ok"):
        failures.append("lint failed")

    report = {
        "ok": not failures,
        "created_at": wfmod.now_iso(),
        "project": str(project.root),
        "build": build_info,
        "tests": tests,
        "lint": lint_report,
        "leak": leak,
        "size": size_info,
        "budget": budget,
        "screens": screen_reports,
        "failures": failures,
        "summary": (
            f"{len(screen_reports)} screen(s), {len(failures)} failure(s)"
            + (f", avg F1 {sum(float(s.get('structure', {}).get('f1', 0)) for s in screen_reports) / max(1, len(screen_reports)):.3f}" if screen_reports else "")
        ),
    }
    write_json(report_dir / "report.json", report)
    _html_report(report, report_dir)
    data = wfmod.load(project)
    if report["ok"]:
        data["stage"] = "verified"
        data["gates"]["generated"] = True
        data["gates"]["verified"] = True
        data["gates"]["accepted"] = False
    else:
        data["gates"]["verified"] = False
        data["gates"]["accepted"] = False
    wfmod.save(project, data)
    report["report_dir"] = str(report_dir)
    return report
