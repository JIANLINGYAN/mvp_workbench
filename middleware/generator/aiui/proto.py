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


def build(project: Project, *, check_only: bool = False) -> dict[str, Any]:
    """Validate + build design/prototype.html.  Never raises on validation."""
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
    data["gates"]["shots"] = _shots_ok(project, spec_hash)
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
    approval = _load_approval(project)
    if not approval:
        return False
    return (
        approval.get("spec_sha256") == spec_hash
        and approval.get("html_sha256") == html_hash
        and project.approved_spec_path.is_file()
        and project.approved_html_path.is_file()
    )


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


def _shots_ok(project: Project, spec_hash: str) -> bool:
    index = load_shots_index(project)
    if not index or index.get("spec_sha256") != spec_hash:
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


def check(project: Project, *, render: bool = False, browser: str | None = None) -> dict[str, Any]:
    """Recompute all gates and return a machine-readable report."""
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

    approval = _load_approval(project)
    approved_ok = bool(
        approval
        and html_hash
        and approval.get("spec_sha256") == spec_hash
        and approval.get("html_sha256") == html_hash
        and project.approved_spec_path.is_file()
        and project.approved_html_path.is_file()
    )
    shots_ok = bool(html_hash) and _shots_ok(project, spec_hash)
    scenarios = bool(spec.get("scenarios"))
    scenarios_ok = data["gates"].get("scenarios", False) if scenarios else True
    blocking = data["open_questions"].get("blocking", 0)
    brief = project.brief_path.is_file() and project.brief_path.stat().st_size > 0

    data["hashes"]["spec"] = spec_hash
    data["hashes"]["html"] = html_hash
    data["gates"].update(
        {
            "brief": brief,
            "spec_valid": not issues.has_errors(),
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
    elif shots_ok:
        data["stage"] = "review"
    else:
        data["stage"] = "prototype"
    wfmod.save(project, data)

    checks = [
        _check("brief", brief, "design/brief.md missing", "run the aiui-grill skill and write it"),
        _check("spec_valid", not issues.has_errors(), f"{len(issues.errors)} spec error(s)", "see issues[]"),
        _check("shots", shots_ok, "reference shots are missing or stale", "run `aiui design shot --all`"),
        _check(
            "scenarios",
            scenarios_ok,
            "scenario self-test failed or has not run",
            "run `aiui design check --render` and read the failures",
        ),
        _check("user_approved", approved_ok, "prototype has not been explicitly approved", "run `aiui design approve` after the user says yes"),
        _check("questions", not blocking, f"{blocking} blocking open question(s)", "resolve them with the aiui-grill skill"),
    ]
    from . import panel_ux

    panel_audit = panel_ux.audit(spec)
    return {
        "ok": all(c["pass"] for c in checks) and not issues.has_errors() and panel_audit["ok"] and not blocking,
        "stage": data["stage"],
        "checks": checks,
        "panel": panel_audit,
        "issues": issues.as_list(),
        "hashes": data["hashes"],
        "open_questions": data["open_questions"],
        "next_actions": data["next_actions"],
        "approval": approval,
    }


def _check(name: str, ok: bool, message: str, hint: str) -> dict[str, Any]:
    return {"name": name, "pass": bool(ok), "message": "" if ok else message, "hint": "" if ok else hint}


def approve(
    project: Project,
    *,
    by: str,
    confirmation: str,
    browser: str | None = None,
    render: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    if not by.strip():
        raise AIUIError("E_ARGS", "--by is required", "record who confirmed the prototype")
    if not confirmation.strip():
        raise AIUIError(
            "E_ARGS",
            "--confirmation is required",
            "quote the user's own approval words; never approve on their behalf",
        )

    report = check(project, render=render, browser=browser)
    # ``user_approved`` is the outcome of this command, not a precondition.
    failing = [c for c in report["checks"] if not c["pass"] and c["name"] != "user_approved"]
    if report.get("panel") and not report["panel"].get("ok"):
        failing.append({"name": "panel", "message": "panel UX has errors"})
    if failing:
        raise AIUIError(
            "E_GATE",
            "approval gate is not satisfied",
            "; ".join(f"{c['name']}: {c['message']}" for c in failing),
            exit_code=1,
            details={"checks": report["checks"], "issues": report["issues"]},
        )

    spec = project.load_spec()
    spec_hash = sha256_value(spec)
    html_hash = sha256_file(project.html_path)
    index = load_shots_index(project) or {"shots": []}
    shot_hashes = {s["name"]: s.get("sha256") for s in index.get("shots") or []}

    approval = {
        "version": 1,
        "component_version": version_string(),
        "spec_sha256": spec_hash,
        "html_sha256": html_hash,
        "shots": shot_hashes,
        "approved_by": by.strip(),
        "confirmation": confirmation.strip(),
        "created_at": wfmod.now_iso(),
        "warnings": [i.as_dict() for i in validate(spec, project).warnings],
    }
    if dry_run:
        return {"ok": True, "dry_run": True, "would_write": str(project.approval_path), "approval": approval}

    project.approved_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(project.spec_path, project.approved_spec_path)
    shutil.copy2(project.html_path, project.approved_html_path)
    write_json(project.approval_path, approval)

    data = wfmod.load(project)
    data["stage"] = "approved"
    data["gates"]["user_approved"] = True
    data["gates"]["generated"] = False
    data["gates"]["verified"] = False
    data["gates"]["accepted"] = False
    data["hashes"]["approved_spec"] = spec_hash
    data["hashes"]["approved_html"] = html_hash
    data["approval"] = {
        "spec_sha256": spec_hash,
        "html_sha256": html_hash,
        "approved_by": approval["approved_by"],
        "created_at": approval["created_at"],
        "file": project.rel(project.approval_path),
    }
    wfmod.save(project, data)
    return {
        "ok": True,
        "stage": "approved",
        "approval": str(project.approval_path),
        "spec_sha256": spec_hash,
        "html_sha256": html_hash,
        "shots": sorted(shot_hashes),
        "next": "aiui gen",
    }


def reopen(project: Project, *, reason: str) -> dict[str, Any]:
    data = wfmod.load(project)
    wfmod.invalidate(project, data, reason or "reopened by user")
    data = wfmod.load(project)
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
