"""Build, render and check the fixed-format HTML prototype.

The HTML is a self-contained artifact: the runtime CSS/JS, the spec and all
referenced images/fonts are inlined.  That makes the approved file the design
source of truth: what the user signed off is exactly what the extractor reads,
even months later on another machine.
"""

from __future__ import annotations

import base64
import html as htmllib
import json
import time
import mimetypes
import shutil
from pathlib import Path
from typing import Any

from . import PROTO_VERSION, version_string
from .browser import run_selftest, screenshot
from .errors import AIUIError, IssueList
from .hashing import sha256_bytes, sha256_file, sha256_value
from .jsonio import read_json, write_json, write_text
from .paths import COMPONENT_ROOT, Project
from .spec import load_and_validate, validate
from . import workflow as wfmod
from . import receipt as receipt_mod

PROTO_DIR = COMPONENT_ROOT / "middleware" / "generator" / "aiui" / "proto"
TEMPLATE = PROTO_DIR / "template.html"
RUNTIME_CSS = PROTO_DIR / "runtime.css"
RUNTIME_JS = PROTO_DIR / "runtime.js"
SHOTS_INDEX = "index.json"
MAX_INLINE_BYTES = 8 * 1024 * 1024


def _read(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AIUIError("E_RUNTIME", f"cannot read {what}: {path} ({exc})", "the component install is incomplete") from None


def _data_uri(path: Path) -> str:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise AIUIError("E_ASSET", f"cannot read asset: {path} ({exc})", "fix assets[].path") from None
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    if path.suffix.lower() == ".svg":
        mime = "image/svg+xml"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _font_format(path: Path) -> str:
    return {
        ".ttf": "truetype",
        ".otf": "opentype",
        ".woff": "woff",
        ".woff2": "woff2",
    }.get(path.suffix.lower(), "truetype")


def _font_face(
    project: Project, spec: dict[str, Any]
) -> tuple[str, dict[str, dict[str, Any]], dict[str, dict[str, str]]]:
    """Build the runtime font map and the binary font payload.

    Fonts are NOT declared with CSS ``@font-face`` + data URI: in headless
    Chrome that fetch fails at random (``NetworkError``), which shows up as
    disappearing text.  The bytes are embedded as base64 in the boot script and
    registered through the ``FontFace`` constructor from an ArrayBuffer, which
    is deterministic.
    """
    theme = spec.get("theme") or {}
    fonts = theme.get("fonts") or {}
    faces: dict[str, tuple[str, str]] = {}  # resolved path -> (family, suffix)
    mapping: dict[str, dict[str, Any]] = {}
    payload: dict[str, dict[str, str]] = {}
    for name, desc in fonts.items():
        weight = desc.get("weight", 400)
        size = desc.get("size", 16)
        family = "sans-serif"
        if desc.get("file"):
            path = (project.design_dir / desc["file"]).resolve()
            key = str(path)
            if key not in faces:
                digest = sha256_file(path)[:10]
                css_family = f"AIUI Sans {digest}"
                data = base64.b64encode(path.read_bytes()).decode("ascii")
                payload[css_family] = {
                    "format": path.suffix.lower().lstrip("."),
                    "weight": "100 900",
                    "data": data,
                }
                faces[key] = (css_family, path.suffix.lower())
            css_family = faces[key][0]
            family = f"'{css_family}', 'Noto Sans', sans-serif"
        elif desc.get("family"):
            raw = str(desc["family"]).replace('"', '\\"')
            family = f'"{raw}", "Noto Sans", sans-serif'
        elif desc.get("builtin"):
            family = 'Montserrat, "Noto Sans", sans-serif'
        mapping[name] = {"family": family, "size": size, "weight": weight}
    return "", mapping, payload


def _assets(project: Project, spec: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for asset in spec.get("assets") or []:
        path = (project.design_dir / asset["path"]).resolve()
        if path.is_file():
            out[asset["id"]] = _data_uri(path)
    return out


def _caption(spec: dict[str, Any]) -> str:
    meta = spec.get("meta") or {}
    display = meta.get("display") or {}
    return (
        f"{meta.get('name', 'prototype')} · "
        f"{display.get('width', '?')}×{display.get('height', '?')} · "
        f"{meta.get('input', 'touch')} · "
        f"{len(spec.get('screens') or [])} screens"
    )


def _build_live(project: Project, *, check_only: bool = False) -> dict[str, Any]:
    """Live-mode ``design build``: validate markup + deterministic ``ui.bin``.

    Live projects have ``design/*.ui.xml`` and no ``prototype.html``; the
    deterministic build artifact is the compiled ``ui.bin`` (stored in the live
    sandbox by ``aiui live`` and frozen under ``design/approved/ui.bin`` by
    ``design approve --receipt``).  Building never writes the legacy HTML.
    """
    compiled = receipt_mod.compile_live(project)
    if compiled["markup"] is None:
        raise AIUIError(
            "E_SPEC",
            "no design/*.ui.xml markup found",
            "create design/app.ui.xml (the live design truth) or run `aiui design new`",
            exit_code=1,
        )
    if compiled["errors"]:
        first = compiled["errors"][0]
        raise AIUIError(
            "E_SPEC",
            "markup does not compile; fix the diagnostics before building",
            str(first.get("message") or "see diagnostics"),
            exit_code=1,
            details={"diagnostics": compiled["errors"], "issues": compiled["diagnostics"]},
        )
    data = wfmod.load(project)
    approval = _load_approval(project)
    if approval is not None:
        if approval.get("mode") != "live" or approval.get("markup_sha256") != compiled["markup_sha256"]:
            data = wfmod.invalidate(project, data, "markup changed after approval")
            data = wfmod.load(project)
    traces = receipt_mod.collect_traces(project, compiled["markup_sha256"])
    waivers = receipt_mod.receipt_waivers(project)
    audit = receipt_mod.audit_model(
        compiled["ir"], source=compiled["rel"], traces=traces, waivers=waivers,
        raw_text=compiled["raw"],
    )
    try:
        receipt_mod.verify_approval(project)
        approved = True
    except AIUIError:
        approved = False
    inspection = receipt_mod.inspect_receipt(project, mode="verify" if approved else "check")
    data["hashes"]["spec"] = compiled["markup_sha256"]
    data["hashes"]["markup"] = compiled["markup_sha256"]
    data["hashes"]["ui_bin"] = compiled["ui_bin_sha256"]
    data["hashes"]["html"] = None
    data["gates"]["spec_valid"] = True
    data["gates"]["live"] = True
    data["gates"]["audit"] = not receipt_mod.audit_errors(audit)
    data["gates"]["receipt"] = bool(inspection["valid"])
    data["gates"]["user_approved"] = approved
    if data["stage"] in ("intake", "grill", "prototype", "review") and not approved:
        data["stage"] = "live"
    wfmod.save(project, data)
    result: dict[str, Any] = {
        "ok": True,
        "mode": "live",
        "spec": str(compiled["markup"]),
        "html": None,
        "spec_sha256": compiled["markup_sha256"],
        "markup_sha256": compiled["markup_sha256"],
        "ui_bin_sha256": compiled["ui_bin_sha256"],
        "html_sha256": None,
        "bytes": len(compiled["blob"] or b""),
        "issues": compiled["diagnostics"],
        "warnings": len([d for d in compiled["diagnostics"] if d.get("severity") != "error"]),
    }
    if check_only:
        result["check_only"] = True
    return result


def build(project: Project, *, check_only: bool = False) -> dict[str, Any]:
    """Validate + build the design artifact (live: ui.bin; legacy: prototype.html)."""
    if receipt_mod.is_live_mode(project):
        return _build_live(project, check_only=check_only)
    spec, issues = load_and_validate(project)
    if issues.has_errors():
        raise AIUIError(
            "E_SPEC",
            "prototype spec has errors; fix them before building",
            issues.errors[0].message,
            exit_code=1,
            details={"issues": issues.as_list(), "warnings": len(issues.warnings)},
        )

    template = _read(TEMPLATE, "prototype template")
    font_css, font_map, font_data = _font_face(project, spec)
    assets = _assets(project, spec)
    spec_json = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    meta = spec.get("meta") or {}
    title = f"{meta.get('name', 'prototype')} · aiui prototype"
    caption = htmllib.escape(_caption(spec), quote=True)

    doc = (
        template.replace("__LANG__", htmllib.escape(str(meta.get("language", "en")), quote=True))
        .replace("__TITLE__", htmllib.escape(title, quote=True))
        .replace("__FONT_FACE__", font_css)
        .replace("__RUNTIME_CSS__", _read(RUNTIME_CSS, "prototype CSS"))
        .replace("__CAPTION__", caption)
        .replace("__SPEC_JSON__", spec_json)
        .replace("__FONTS_JSON__", json.dumps(font_map, ensure_ascii=False))
        .replace("__FONT_DATA_JSON__", json.dumps(font_data, ensure_ascii=False))
        .replace("__ASSETS_JSON__", json.dumps(assets, ensure_ascii=False))
        .replace("__RUNTIME_JS__", _read(RUNTIME_JS, "prototype runtime"))
    )
    size = len(doc.encode("utf-8"))
    if size > MAX_INLINE_BYTES:
        issues.warning(
            "SP022",
            "/assets",
            f"prototype HTML is {size / 1e6:.1f} MB after inlining",
            "split large images or reduce their resolution",
        )

    spec_hash = sha256_value(spec)
    html_hash = sha256_bytes(doc.encode("utf-8"))
    result = {
        "ok": True,
        "spec": str(project.spec_path),
        "html": str(project.html_path),
        "spec_sha256": spec_hash,
        "html_sha256": html_hash,
        "bytes": size,
        "issues": issues.as_list(),
        "warnings": len(issues.warnings),
    }
    if check_only:
        result["check_only"] = True
        return result

    write_text(project.html_path, doc)

    data = wfmod.load(project)
    approval = _load_approval(project)
    if approval and (
        approval.get("spec_sha256") != spec_hash or approval.get("html_sha256") != html_hash
    ):
        data = wfmod.invalidate(project, data, "prototype changed after approval")

    data["hashes"]["spec"] = spec_hash
    data["hashes"]["html"] = html_hash
    data["gates"]["spec_valid"] = not issues.has_errors()
    data["gates"]["live"] = False
    data["gates"]["shots"] = _shots_ok(project, spec_hash, html_hash)
    data["gates"]["scenarios"] = False if spec.get("scenarios") else True
    data["gates"]["user_approved"] = _approval_valid(project, spec_hash, html_hash)
    if data["stage"] in ("intake", "grill", "prototype", "review") and not data["gates"]["user_approved"]:
        data["stage"] = "prototype"
    wfmod.record_question_counts(data, spec)
    wfmod.save(project, data)

    # Never print a giant artifact into the agent's context; the hashes are enough.
    result["warnings"] = len(issues.warnings)
    return result


def _load_approval(project: Project) -> dict[str, Any] | None:
    if not project.approval_path.is_file():
        return None
    try:
        return read_json(project.approval_path, what="approval")
    except AIUIError:
        return None


def _approval_valid(project: Project, spec_hash: str, html_hash: str) -> bool:
    """True when a legacy HTML approval is intact (receipt rules live in receipt.py)."""
    approval = _load_approval(project)
    if not approval:
        return False
    if approval.get("spec_sha256") != spec_hash or approval.get("html_sha256") != html_hash:
        return False
    try:
        info = receipt_mod.verify_approval(project, approval)
    except AIUIError:
        return False
    return info.get("mode") == "legacy"


def _shots_dir(project: Project) -> Path:
    return project.shots_dir


def shots_index_path(project: Project) -> Path:
    return project.shots_dir / SHOTS_INDEX


def load_shots_index(project: Project) -> dict[str, Any] | None:
    path = shots_index_path(project)
    if not path.is_file():
        return None
    try:
        return read_json(path, what="shots index")
    except AIUIError:
        return None


def _shots_ok(project: Project, spec_hash: str, html_hash: str | None = None) -> bool:
    """Legacy shots index: must belong to the same spec AND deterministic HTML build."""
    index = load_shots_index(project)
    if not index or index.get("spec_sha256") != spec_hash:
        return False
    if html_hash is not None and index.get("html_sha256") != html_hash:
        return False
    for shot in index.get("shots") or []:
        path = project.shots_dir / shot.get("file", "")
        if not path.is_file():
            return False
        if shot.get("sha256") and sha256_file(path) != shot["sha256"]:
            return False
    return True


def shot_plan(spec: dict[str, Any]) -> list[dict[str, Any]]:
    shots = spec.get("shots") or []
    if shots:
        return list(shots)
    return [
        {"name": f"{screen['id']}_idle", "screen": screen["id"], "set": {}}
        for screen in spec.get("screens") or []
    ]


def _shot_url(project: Project, shot: dict[str, Any]) -> str:
    from urllib.parse import quote

    pairs = []
    for name, value in (shot.get("set") or {}).items():
        if isinstance(value, bool):
            value = "1" if value else "0"
        pairs.append(f"{quote(str(name))}:{quote(str(value))}")
    query = f"?shot=1&screen={quote(str(shot['screen']))}"
    if pairs:
        query += "&set=" + ",".join(pairs)
    return project.html_path.resolve().as_uri() + query


def shot_all(project: Project, *, browser: str | None = None) -> dict[str, Any]:
    spec, issues = load_and_validate(project)
    if issues.has_errors():
        raise AIUIError(
            "E_SPEC",
            "spec has errors; refusing to render",
            issues.errors[0].message,
            exit_code=1,
            details={"issues": issues.as_list()},
        )
    if not project.html_path.is_file():
        raise AIUIError("E_NOT_BUILT", "prototype.html does not exist", "run `aiui design build` first", exit_code=1)
    expected = sha256_value(spec)
    data = wfmod.load(project)
    if data["hashes"].get("spec") and data["hashes"]["spec"] != expected:
        raise AIUIError(
            "E_STALE_BUILD",
            "prototype.html was built from an older spec",
            "run `aiui design build` to rebuild before shooting",
        )

    meta = spec.get("meta") or {}
    display = meta.get("display") or {}
    width = int(display.get("width", 480))
    height = int(display.get("height", 480))
    shots = shot_plan(spec)
    project.shots_dir.mkdir(parents=True, exist_ok=True)
    index_shots: list[dict[str, Any]] = []

    # One browser session for all shots: the font is fetched once and reused,
    # and each shot gets a reload retry if the first paint raced the font.
    from .cdp import Browser

    with Browser(browser=browser) as page:
        for shot in shots:
            name = shot.get("name") or f"{shot.get('screen', 'screen')}_idle"
            out = project.shots_dir / f"{name}.png"
            url = _shot_url(project, shot)
            last: AIUIError | None = None
            info: dict[str, Any] | None = None
            for attempt in range(3):
                try:
                    page.set_viewport(width, height)
                    page.navigate(url, require_aiui_ready=True)
                    info = page.screenshot(out)
                    info["browser"] = str(page.exe)
                    info["attempts"] = attempt + 1
                    break
                except AIUIError as exc:
                    last = exc
                    if exc.code not in ("ENV_FONT", "ENV_JS", "ENV_CDP"):
                        raise
                    time.sleep(0.15)
            if info is None:
                assert last is not None
                raise last
            index_shots.append(
                {
                    "name": name,
                    "screen": shot.get("screen"),
                    "set": shot.get("set") or {},
                    "file": out.name,
                    "sha256": sha256_file(out),
                    "width": info["width"],
                    "height": info["height"],
                    "bytes": info["bytes"],
                }
            )

    index = {
        "spec_sha256": expected,
        "html_sha256": sha256_file(project.html_path),
        "width": width,
        "height": height,
        "shots": index_shots,
    }
    write_json(shots_index_path(project), index)
    data["gates"]["shots"] = True
    data["gates"]["spec_valid"] = not issues.has_errors()
    if data["stage"] in ("prototype", "review") and not data["gates"]["user_approved"]:
        data["stage"] = "review"
    wfmod.save(project, data)
    return {"ok": True, "shots": index_shots, "dir": str(project.shots_dir)}


def preview(
    project: Project,
    *,
    screen: str | None = None,
    values: dict[str, Any] | None = None,
    browser: str | None = None,
) -> dict[str, Any]:
    spec, issues = load_and_validate(project)
    if issues.has_errors():
        raise AIUIError("E_SPEC", "spec has errors", issues.errors[0].message, exit_code=1)
    if not project.html_path.is_file():
        raise AIUIError("E_NOT_BUILT", "prototype.html does not exist", "run `aiui design build` first")
    from urllib.parse import quote

    display = (spec.get("meta") or {}).get("display") or {}
    width = int(display.get("width", 480))
    height = int(display.get("height", 480))
    screen = screen or (spec.get("screens") or [{}])[0].get("id", "")
    pairs = ",".join(f"{quote(str(k))}:{quote(str(v))}" for k, v in (values or {}).items())
    url = project.html_path.resolve().as_uri() + f"?shot=1&screen={quote(screen)}"
    if pairs:
        url += "&set=" + pairs
    out = project.aiui_dir / "preview.png"
    info = screenshot(url, out, width=width, height=height, browser=browser)
    info.update({"screen": screen, "values": values or {}, "url": url})
    return info


def selftest(project: Project, *, browser: str | None = None) -> dict[str, Any]:
    if not project.html_path.is_file():
        raise AIUIError("E_NOT_BUILT", "prototype.html does not exist", "run `aiui design build` first")
    url = project.html_path.resolve().as_uri() + "?selftest=1"
    result = run_selftest(url, browser=browser)
    data = wfmod.load(project)
    ok = bool(result.get("ok"))
    data["gates"]["scenarios"] = ok
    wfmod.save(project, data)
    return result


def _check_live(project: Project) -> dict[str, Any]:
    """Recompute the live-mode gates (markup + audit + shots + receipt/approval)."""
    compiled = receipt_mod.compile_live(project)
    data = wfmod.load(project)
    model = compiled["ir"]
    markup_sha = compiled["markup_sha256"]
    traces = receipt_mod.collect_traces(project, markup_sha)
    waivers = receipt_mod.receipt_waivers(project)
    audit_issues: list[dict[str, Any]] = []
    if model is not None and not compiled["errors"]:
        audit_issues = receipt_mod.audit_model(
            model, source=compiled["rel"], traces=traces, waivers=waivers,
            raw_text=compiled["raw"],
        )
    audit_ok = not receipt_mod.audit_errors(audit_issues)
    blocking = 0
    if model is not None:
        wfmod.record_question_counts(data, model)
        blocking = int(data["open_questions"].get("blocking", 0))

    approval = _load_approval(project)
    approval_error: dict[str, Any] | None = None
    approved_ok = False
    if approval is not None:
        try:
            receipt_mod.verify_approval(project, approval)
            approved_ok = True
        except AIUIError as exc:
            approval_error = {"code": exc.code, "message": exc.message, "hint": exc.hint}
    inspection = receipt_mod.inspect_receipt(project, mode="verify" if approved_ok else "check")
    receipt_ok = bool(inspection["valid"])
    receipt_message = ""
    receipt_hint = ""
    if not receipt_ok:
        problems = inspection.get("problems") or []
        if problems:
            receipt_message = problems[0].get("message", "receipt is not valid")
            receipt_hint = problems[0].get("hint", "")
        else:
            receipt_message = "no valid live receipt"
            receipt_hint = "have the human approve in the console (`aiui live`)"

    screen_ids = [str(s.get("id")) for s in (model or {}).get("screens") or [] if isinstance(s, dict)]
    build_sha = receipt_mod.current_build_sha256(project)
    shots_problems = (
        receipt_mod.live_shots_problems(
            project,
            spec_sha256=markup_sha,
            ui_bin_sha256=compiled["ui_bin_sha256"] or "",
            build_sha256=build_sha,
            screen_ids=screen_ids,
        )
        if model is not None and not compiled["errors"]
        else ["markup does not compile; fix the markup diagnostics first"]
    )
    shots_ok = not shots_problems

    warnings: list[dict[str, Any]] = list(inspection.get("warnings") or [])
    data["hashes"]["spec"] = markup_sha
    data["hashes"]["markup"] = markup_sha
    data["hashes"]["ui_bin"] = compiled["ui_bin_sha256"]
    data["hashes"]["html"] = None
    data["hashes"]["build"] = build_sha
    data["gates"].update(
        {
            "brief": project.brief_path.is_file() and project.brief_path.stat().st_size > 0,
            "spec_valid": not compiled["errors"],
            "live": True,
            "audit": audit_ok,
            "receipt": receipt_ok,
            "shots": shots_ok,
            "scenarios": True,
            "user_approved": approved_ok,
        }
    )
    if approved_ok:
        if data["stage"] not in ("extracted", "generated", "verified", "accepted", "ported"):
            data["stage"] = "approved"
    elif compiled["errors"] or model is None:
        data["stage"] = "prototype"
    elif blocking:
        data["stage"] = "grill"
    else:
        data["stage"] = "live"
    wfmod.save(project, data)

    checks = [
        _check("brief", data["gates"]["brief"], "design/brief.md missing", "run the aiui-grill skill and write it"),
        _check("markup", not compiled["errors"], f"{len(compiled['errors'])} markup error(s)", "fix the diagnostics (see issues[] / `aiui design build`)"),
        _check("audit", audit_ok, f"{len(receipt_mod.audit_errors(audit_issues))} static completeness error(s)", "fix audit.issues (run `aiui lint`)"),
        _check("shots", shots_ok, "; ".join(shots_problems[:2]) or "live screenshots are missing or stale", "take reviewed screenshots for every screen in the console (`aiui live` -> screenshot) after the last design/build change"),
        _check("receipt", receipt_ok, receipt_message, receipt_hint),
        _check(
            "user_approved",
            approved_ok,
            (approval_error or {}).get("message")
            or ("approval has not been frozen from a console receipt" if receipt_ok
                else "approval has not been frozen; there is no valid console receipt yet"),
            (approval_error or {}).get("hint")
            or ("run `aiui design approve --receipt design/approved/receipt.json` to freeze the console receipt"
                if receipt_ok else
                "run `aiui live`, have the human approve in the console, then run `aiui design approve --receipt design/approved/receipt.json`"),
        ),
        _check("questions", not blocking, f"{blocking} blocking open question(s)", "resolve them with the aiui-grill skill"),
    ]
    return {
        "ok": all(c["pass"] for c in checks) and not compiled["errors"] and audit_ok and not blocking,
        "mode": "live",
        "stage": data["stage"],
        "checks": checks,
        "audit": {"ok": audit_ok, "issues": audit_issues},
        "issues": list(compiled["diagnostics"]) + list(audit_issues),
        "hashes": data["hashes"],
        "open_questions": data["open_questions"],
        "next_actions": data["next_actions"],
        "approval": approval,
        "approval_error": approval_error,
        "receipt": {
            "present": inspection["present"],
            "valid": inspection["valid"],
            "sha256": inspection["sha256"],
            "problems": inspection["problems"],
            "uncovered": inspection.get("uncovered", []),
        },
        "warnings": warnings,
    }


def _check_legacy(project: Project, *, render: bool = False, browser: str | None = None) -> dict[str, Any]:
    """Recompute the legacy HTML gates + the explicit GATE_LEGACY warning."""
    spec = project.load_spec()
    issues = validate(spec, project)
    spec_hash = sha256_value(spec)
    html_exists = project.html_path.is_file()
    html_hash = sha256_file(project.html_path) if html_exists else None
    data = wfmod.load(project)
    wfmod.record_question_counts(data, spec)

    if render:
        if html_exists and not issues.has_errors():
            shot_all(project, browser=browser)
        if (spec.get("scenarios") or []) and html_exists and not issues.has_errors():
            selftest(project, browser=browser)
        data = wfmod.load(project)

    # Deterministic build(spec): prototype.html is a build artifact; a
    # hand-written or stale HTML is rejected and shown as a failing check.
    deterministic_html: str | None = None
    if not issues.has_errors():
        try:
            deterministic_html = build(project, check_only=True).get("html_sha256")
        except AIUIError:
            deterministic_html = None
    html_build_ok = bool(
        deterministic_html and html_exists and html_hash == deterministic_html
    )
    approval = _load_approval(project)
    approved_ok = False
    approval_error: dict[str, Any] | None = None
    if approval is not None:
        try:
            info = receipt_mod.verify_approval(project, approval)
            approved_ok = info.get("mode") == "legacy"
        except AIUIError as exc:
            approval_error = {"code": exc.code, "message": exc.message, "hint": exc.hint}
    shots_ok = bool(html_hash) and html_build_ok and _shots_ok(project, spec_hash, html_hash)
    scenarios = bool(spec.get("scenarios"))
    scenarios_ok = data["gates"].get("scenarios", False) if scenarios else True
    blocking = data["open_questions"].get("blocking", 0)
    brief = project.brief_path.is_file() and project.brief_path.stat().st_size > 0

    traces = receipt_mod.collect_traces(project, spec_hash)
    waivers = receipt_mod.receipt_waivers(project)
    audit_issues = receipt_mod.audit_model(
        spec, source=project.rel(project.spec_path), traces=traces, waivers=waivers,
        raw_text=project.spec_path.read_text(encoding="utf-8") if project.spec_path.is_file() else "",
    )
    audit_ok = not receipt_mod.audit_errors(audit_issues)

    legacy_mode = approval is not None and receipt_mod.approval_mode(project, approval) == "legacy"
    warnings: list[dict[str, Any]] = []
    if legacy_mode:
        warnings.append(receipt_mod.legacy_warning())

    data["hashes"]["spec"] = spec_hash
    data["hashes"]["html"] = html_hash
    data["gates"].update(
        {
            "brief": brief,
            "spec_valid": not issues.has_errors(),
            "live": False,
            "audit": audit_ok,
            "receipt": False,
            "html_build": html_build_ok,
            "shots": shots_ok,
            "scenarios": scenarios_ok,
            "user_approved": approved_ok,
        }
    )
    if approved_ok:
        if data["stage"] not in ("extracted", "generated", "verified", "accepted", "ported"):
            data["stage"] = "approved"
    elif issues.has_errors():
        data["stage"] = "prototype"
    elif blocking:
        data["stage"] = "grill"
    elif shots_ok and html_build_ok:
        data["stage"] = "review"
    else:
        data["stage"] = "prototype"
    wfmod.save(project, data)

    approval_hint = (
        "run `aiui live`, have the human approve in the console, then "
        "`aiui design approve --receipt design/approved/receipt.json`; "
        "`--confirmation` alone is no longer sufficient"
    )
    checks = [
        _check("brief", brief, "design/brief.md missing", "run the aiui-grill skill and write it"),
        _check("spec_valid", not issues.has_errors(), f"{len(issues.errors)} spec error(s)", "see issues[]"),
        _check(
            "html_build",
            html_build_ok,
            "design/prototype.html is missing, hand-written or stale (not the deterministic build of the spec)",
            "run `aiui design build`; never hand-edit prototype.html",
        ),
        _check("shots", shots_ok, "reference shots are missing or stale", "run `aiui design shot --all` after `aiui design build`"),
        _check(
            "scenarios",
            scenarios_ok,
            "scenario self-test failed or has not run",
            "run `aiui design check --render` and read the failures",
        ),
        _check(
            "user_approved",
            approved_ok,
            (approval_error or {}).get("message") or "prototype has not been explicitly approved",
            (approval_error or {}).get("hint") if approval_error else approval_hint,
        ),
        _check("questions", not blocking, f"{blocking} blocking open question(s)", "resolve them with the aiui-grill skill"),
        _check("audit", audit_ok, f"{len(receipt_mod.audit_errors(audit_issues))} static completeness error(s)", "fix audit.issues (run `aiui lint`)"),
    ]
    from . import panel_ux

    panel_audit = panel_ux.audit(spec)
    return {
        "ok": all(c["pass"] for c in checks) and not issues.has_errors() and panel_audit["ok"] and not blocking,
        "mode": "legacy",
        "stage": data["stage"],
        "checks": checks,
        "panel": panel_audit,
        "audit": {"ok": audit_ok, "issues": audit_issues},
        "issues": issues.as_list() + list(audit_issues),
        "hashes": data["hashes"],
        "open_questions": data["open_questions"],
        "next_actions": data["next_actions"],
        "approval": approval,
        "approval_error": approval_error,
        "warnings": warnings,
    }


def check(project: Project, *, render: bool = False, browser: str | None = None) -> dict[str, Any]:
    """Recompute all gates and return a machine-readable report.

    Live projects (``design/*.ui.xml``) are checked on the live path: markup,
    static audit, live shots index (ui.bin/build hashes), receipt and frozen
    approval.  HTML-only projects keep the legacy path (deterministic
    prototype.html + shots index html hash) and carry a GATE_LEGACY warning.
    """
    if receipt_mod.is_live_mode(project):
        return _check_live(project)
    return _check_legacy(project, render=render, browser=browser)


def _check(name: str, ok: bool, message: str, hint: str) -> dict[str, Any]:
    return {"name": name, "pass": bool(ok), "message": "" if ok else message, "hint": "" if ok else hint}


def _blocking_questions(model: dict[str, Any]) -> int:
    blocking = 0
    for q in model.get("open_questions") or []:
        if not isinstance(q, dict):
            continue
        if q.get("severity", "normal") == "blocking" and q.get("status", "open") != "answered":
            blocking += 1
    return blocking


def _approve_live(
    project: Project,
    *,
    by: str,
    receipt_arg: str | Path,
    dry_run: bool,
) -> dict[str, Any]:
    """Freeze a human console receipt for a live (markup) project."""
    receipt_path = receipt_mod.resolve_receipt_path(project, receipt_arg)
    if not receipt_path.is_file():
        raise AIUIError(
            "GATE_RECEIPT",
            f"receipt not found: {receipt_path}",
            "pass the file the live console wrote (`design/approved/receipt.json`), or the path it was saved to",
            exit_code=1,
            details={"receipt": str(receipt_arg)},
        )
    raw = receipt_path.read_bytes()
    try:
        receipt = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AIUIError(
            "GATE_RECEIPT",
            f"receipt is not valid JSON: {exc}",
            "the receipt must be written by the live console; never hand-edit it",
            exit_code=1,
        ) from None
    receipt_sha = receipt_mod.receipt_sha256_file(receipt_path)
    problems = receipt_mod.gate_problems(project, receipt, receipt_sha256=receipt_sha, mode="approve")
    receipt_mod._raise_for_problems(problems, context="approve")

    # Static completeness audit + blocking questions (the receipt already
    # proves the human reviewed the screens/coverage/trace/build).
    compiled = receipt_mod.compile_live(project)
    if compiled["errors"] or compiled["ir"] is None:
        raise AIUIError(
            "GATE_RECEIPT",
            "the markup does not compile; cannot freeze the approval",
            "fix the markup diagnostics and repeat the live review",
            exit_code=1,
            details={"diagnostics": compiled["errors"]},
        )
    model = compiled["ir"]
    waivers = (receipt.get("coverage") or {}).get("waivers") or []
    traces = receipt_mod.collect_traces(project, compiled["markup_sha256"])
    trace_data, _trace_problems = receipt_mod._read_trace(receipt_mod._project(project), receipt)
    if isinstance(trace_data, dict):
        traces = traces + [trace_data]
    audit = receipt_mod.audit_model(
        model, source=compiled["rel"], traces=traces, waivers=waivers,
        raw_text=compiled["raw"],
    )
    audit_errors = receipt_mod.audit_errors(audit)
    blocking = _blocking_questions(model)
    failing: list[dict[str, Any]] = []
    brief = project.brief_path.is_file() and project.brief_path.stat().st_size > 0
    if not brief:
        failing.append({
            "name": "brief",
            "message": "design/brief.md is missing or empty",
            "hint": "run the aiui-grill skill, write design/brief.md, then approve",
        })
    if audit_errors:
        failing.append({
            "name": "audit",
            "message": "; ".join(issue["message"] for issue in audit_errors[:3]),
            "hint": "fix audit.issues (run `aiui lint`); a human waiver only excuses coverage, not structure/placeholders/rules_js",
        })
    if blocking:
        failing.append({"name": "questions", "message": f"{blocking} blocking open question(s)", "hint": "resolve them with the aiui-grill skill"})
    if failing:
        summary = "; ".join(f"{c['name']}: {c['message']}" for c in failing)
        raise AIUIError(
            "E_GATE",
            f"approval gate is not satisfied ({summary})",
            summary,
            exit_code=1,
            details={"checks": failing, "audit": audit, "issues": audit},
        )

    markup_sha = compiled["markup_sha256"]
    ui_bin_sha = compiled["ui_bin_sha256"]
    build_sha = (receipt.get("build_sha256") or "")
    coverage = receipt.get("coverage") if isinstance(receipt.get("coverage"), dict) else {}
    screens = [
        {"id": s.get("id"), "shot_sha256": s.get("shot_sha256"), "file": s.get("file")}
        for s in receipt.get("screens") or [] if isinstance(s, dict)
    ]
    shot_hashes = {str(s.get("id")): s.get("shot_sha256") for s in receipt.get("screens") or [] if isinstance(s, dict)}
    approved_at = wfmod.now_iso()
    approval = {
        "version": 2,
        "mode": "live",
        "component_version": version_string(),
        "receipt_sha256": receipt_sha,
        "receipt": receipt_mod.RECEIPT_REL,
        "spec_sha256": markup_sha,
        "markup": compiled["rel"],
        "markup_sha256": markup_sha,
        "ui_bin_sha256": ui_bin_sha,
        "build_sha256": build_sha,
        "coverage": {
            "interactive_widgets": coverage.get("interactive_widgets"),
            "exercised": coverage.get("exercised"),
            "commands": coverage.get("commands"),
            "events": coverage.get("events"),
            "scenarios": coverage.get("scenarios"),
            "waivers": [dict(w) for w in coverage.get("waivers") or [] if isinstance(w, dict)],
        },
        "screens": screens,
        "shots": shot_hashes,
        "phrase": receipt.get("phrase"),
        "reviewer": receipt.get("reviewer"),
        "channel": receipt.get("channel"),
        "session": {
            "id": (receipt.get("session") or {}).get("id"),
            "started_at": (receipt.get("session") or {}).get("started_at"),
            "approved_at": (receipt.get("session") or {}).get("approved_at"),
        },
        "approved_by": by.strip() or str(receipt.get("reviewer") or "human"),
        "confirmation": str(receipt.get("phrase") or ""),
        "created_at": approved_at,
        "warnings": [],
    }
    would_write = [
        receipt_mod.APPROVED_MARKUP_REL,
        receipt_mod.APPROVED_UI_BIN_REL,
        receipt_mod.RECEIPT_REL,
        receipt_mod.APPROVAL_REL,
        receipt_mod.LEDGER_REL,
    ]
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "mode": "live",
            "would_write": would_write,
            "approval": approval,
            "receipt": receipt_mod.RECEIPT_REL,
            "receipt_sha256": receipt_sha,
            "spec_sha256": markup_sha,
            "markup_sha256": markup_sha,
            "ui_bin_sha256": ui_bin_sha,
            "build_sha256": build_sha,
            "html_sha256": None,
            "shots": sorted(shot_hashes),
            "screens": screens,
            "coverage": approval["coverage"],
            "warnings": [],
        }

    project.approved_dir.mkdir(parents=True, exist_ok=True)
    # Freeze the exact markup bytes + deterministic ui.bin the receipt covers.
    receipt_mod._atomic_write(project.approved_dir / "app.ui.xml", compiled["markup"].read_bytes())
    receipt_mod._atomic_write(project.approved_dir / "ui.bin", compiled["blob"] or b"")
    target = project.approved_dir / "receipt.json"
    if receipt_path.resolve() != target.resolve():
        receipt_mod._atomic_write(target, raw)
    write_json(project.approval_path, approval)
    entry = receipt_mod.record_ledger(project, receipt, receipt_sha, approved_at=approved_at)

    data = wfmod.load(project)
    data["stage"] = "approved"
    data["gates"].update(
        {
            "live": True,
            "spec_valid": True,
            "audit": True,
            "receipt": True,
            "user_approved": True,
            "generated": False,
            "verified": False,
            "accepted": False,
        }
    )
    data["hashes"]["spec"] = markup_sha
    data["hashes"]["markup"] = markup_sha
    data["hashes"]["approved_markup"] = markup_sha
    data["hashes"]["ui_bin"] = ui_bin_sha
    data["hashes"]["approved_ui_bin"] = ui_bin_sha
    data["hashes"]["build"] = build_sha
    data["hashes"]["approved_receipt"] = receipt_sha
    data["hashes"]["approved_spec"] = None
    data["hashes"]["approved_html"] = None
    data["hashes"]["html"] = None
    data["approval"] = {
        "mode": "live",
        "receipt": receipt_mod.RECEIPT_REL,
        "receipt_sha256": receipt_sha,
        "markup_sha256": markup_sha,
        "ui_bin_sha256": ui_bin_sha,
        "build_sha256": build_sha,
        "approved_by": approval["approved_by"],
        "reviewer": approval["reviewer"],
        "phrase": approval["phrase"],
        "coverage": approval["coverage"],
        "created_at": approved_at,
        "file": project.rel(project.approval_path),
        "session_nonce": entry.get("nonce"),
    }
    wfmod.save(project, data)
    return {
        "ok": True,
        "mode": "live",
        "stage": "approved",
        "approval": str(project.approval_path),
        "receipt": receipt_mod.RECEIPT_REL,
        "receipt_sha256": receipt_sha,
        "spec_sha256": markup_sha,
        "markup_sha256": markup_sha,
        "ui_bin_sha256": ui_bin_sha,
        "build_sha256": build_sha,
        "html_sha256": None,
        "shots": sorted(shot_hashes),
        "screens": screens,
        "coverage": approval["coverage"],
        "approved_spec": receipt_mod.APPROVED_MARKUP_REL,
        "approved_ui_bin": receipt_mod.APPROVED_UI_BIN_REL,
        "warnings": [],
        "next": "aiui gen --check && aiui gen",
    }


def approve(
    project: Project,
    *,
    by: str = "",
    confirmation: str = "",
    receipt: str | Path | None = None,
    browser: str | None = None,
    render: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Freeze the approved design from a human console receipt.

    ``--receipt`` is mandatory.  ``--confirmation`` alone is **not** sufficient:
    the human's words must be in the receipt written by the live console, so an
    agent cannot approve on the user's behalf with a CLI flag.
    """
    if receipt is None:
        if str(confirmation or "").strip():
            raise AIUIError(
                "E_GATE",
                "--confirmation alone cannot approve: a live console receipt is required (GATE_RECEIPT)",
                "run `aiui live --project .`, have the human review and approve in the console with their own "
                "words, then run `aiui design approve --receipt design/approved/receipt.json`; "
                "agents/MCP have no approve path",
                exit_code=1,
                details={
                    "gate": "GATE_RECEIPT",
                    "receipt": "required",
                    "confirmation_alone": "not sufficient",
                },
            )
        if not str(by or "").strip():
            raise AIUIError("E_ARGS", "--by is required", "record who confirmed the prototype")
        raise AIUIError(
            "E_ARGS",
            "--confirmation is required",
            "quote the user's own approval words; never approve on their behalf",
        )
    if not receipt_mod.is_live_mode(project):
        raise AIUIError(
            "GATE_RECEIPT",
            "design approve --receipt requires a live markup design (design/*.ui.xml); "
            "this project is HTML-only",
            "live approval is markup-first: add design/app.ui.xml, run `aiui live`, have the human approve in "
            "the console, then pass the receipt. Legacy HTML approvals are frozen and only flagged as GATE_LEGACY.",
            exit_code=1,
            details={"mode": "legacy"},
        )
    return _approve_live(project, by=str(by or ""), receipt_arg=receipt, dry_run=dry_run)


def reopen(project: Project, *, reason: str) -> dict[str, Any]:
    data = wfmod.load(project)
    wfmod.invalidate(project, data, reason or "reopened by user")
    data = wfmod.load(project)
    if receipt_mod.is_live_mode(project):
        data["stage"] = "live"
    else:
        data["stage"] = "review" if data["gates"].get("shots") else "prototype"
        data["gates"]["scenarios"] = False
    wfmod.save(project, data)
    return {"ok": True, "stage": data["stage"], "next_actions": data["next_actions"]}


def load_approved_html_spec(project: Project) -> dict[str, Any]:
    """Read the spec embedded in the approved HTML (not the working copy)."""
    import re

    if not project.approved_html_path.is_file():
        raise AIUIError(
            "E_NOT_APPROVED",
            "approved prototype not found",
            "run `aiui design approve` first",
            exit_code=1,
        )
    doc = project.approved_html_path.read_text(encoding="utf-8")
    match = re.search(
        r'<script id="aiui-spec" type="application/json">(.*?)</script>',
        doc,
        re.S,
    )
    if not match:
        raise AIUIError(
            "E_APPROVED_CORRUPT",
            "approved HTML has no inline aiui-spec",
            "re-approve the prototype with `aiui design approve`",
        )
    try:
        spec = json.loads(match.group(1).replace("<\\/", "</"))
    except json.JSONDecodeError as exc:
        raise AIUIError("E_APPROVED_CORRUPT", f"approved spec is invalid JSON: {exc}", "re-approve")
    if spec.get("proto_version") != PROTO_VERSION:
        raise AIUIError(
            "E_VERSION",
            f"approved prototype is proto_version {spec.get('proto_version')}, expected {PROTO_VERSION}",
            "re-approve with the current component version",
        )
    return spec
