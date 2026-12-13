"""Project creation, input ingestion, doctor and status.

The design stage starts before any code exists.  ``ingest`` copies every input
into the project so a session can be resumed later, and records an evidence
manifest with honest confidence levels.  The agent (guided by aiui-grill) turns
that evidence into questions, answers and finally the prototype spec.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import sys
from pathlib import Path
from typing import Any

from . import PROTO_VERSION, PYTHON_MIN, version_string
from .browser import find_browser
from .errors import AIUIError, EnvironmentError
from .hashing import sha256_file, sha256_value
from .jsonio import read_json, write_json, write_text
from .paths import COMPONENT_ROOT, Project
from .spec import validate
from . import workflow as wfmod

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
HTML_EXT = {".html", ".htm"}
CODE_EXT = {".c", ".h"}
NOTE_EXT = {".md", ".txt", ".json", ".yaml", ".yml", ".pdf"}
EVIDENCE_VERSION = 1


def brief_template(spec: dict[str, Any]) -> str:
    meta = spec.get("meta") or {}
    display = meta.get("display") or {}
    return f"""# Design brief — {meta.get('name', 'project')}

> 本文件由 `aiui design new` 生成，由 Agent + 用户共同维护。
> 它是 grill 阶段的问答记录与假设台账；`approve` 只检查 spec 里的
> `open_questions`，但请把“为什么”写在这里，方便交接。

## 1. 目标

- 产品/页面一句话：
- 参考来源（图片 / 网页 / Figma / IDE 导出 / 既有工程）：
- 成功标准（用户视角）：

## 2. 显示与输入

| 项 | 值 | 来源 | 已确认 |
|---|---|---|---|
| 分辨率 | {display.get('width', '?')} × {display.get('height', '?')} | spec | ☐ |
| 色深 | {display.get('color_depth', '?')} | spec | ☐ |
| 输入方式 | {meta.get('input', 'touch')} | spec | ☐ |
| 语言 | {meta.get('language', 'en')} | spec | ☐ |
| 目标 LVGL | {meta.get('lvgl_target', '9.5.0')} | spec | ☐ |

## 3. 屏幕与导航

| 屏幕 | 目的 | 进入方式 | 退出方式 |
|---|---|---|---|
|  |  |  |  |

## 4. 交互 / 状态（grill 重点）

| 交互 | 触发 | 命令或事件 | 状态变化 | 视觉反馈 |
|---|---|---|---|---|
|  |  |  |  |  |

## 5. 假设台账

> `source` = user（用户明确说）/ evidence（输入可证）/ assumed（Agent 猜的）。
> `assumed` 且影响实现的条目，必须在 approve 前变成 user 或从 spec 移除。

| # | 条目 | 取值 | 来源 | 已确认 |
|---|---|---|---|---|
| 1 |  |  | assumed | ☐ |

## 6. 素材与字体

| 素材 | 类型 | 来源 / 许可 | 状态（有 / 缺失 / 生成） |
|---|---|---|---|
|  |  |  |  |

- 字体：
- 图标：
- 图片：
- 缺失素材裁决：用户提供 / 允许程序化生成 / 用文字替代

## 7. 性能与目标平台

- MCU / RAM / Flash：
- 帧率预算：
- 是否已有 LVGL 工程 / 版本：
- 设备接口（UART/TCP/其他）：

## 8. 明确不做

- 

## 9. 批准记录

- 用户原话：
- 批准时间：
- 批准产物哈希：
"""


def create(
    project: Project,
    *,
    name: str,
    width: int,
    height: int,
    input_mode: str | None = None,
    language: str = "en",
    force: bool = False,
) -> dict[str, Any]:
    project.ensure_layout()
    if project.spec_path.exists() and not force:
        raise AIUIError(
            "E_EXISTS",
            f"prototype spec already exists: {project.spec_path}",
            "pass --force to replace it (this drops its approval)",
        )
    if project.spec_path.exists() and force:
        wfmod.invalidate(project, wfmod.load(project), "--force design new")
    resolved_input = input_mode or "touch"
    spec = project.new_spec(
        name=name,
        width=width,
        height=height,
        input_mode=resolved_input,
        language=language,
        input_confirmed=input_mode is not None,
    )
    write_json(project.spec_path, spec)
    write_text(project.brief_path, brief_template(spec))
    evidence = {"version": EVIDENCE_VERSION, "items": [], "suggested_questions": []}
    write_json(project.evidence_path, evidence)
    data = wfmod.load(project)
    data["stage"] = "intake"
    data["hashes"]["spec"] = sha256_value(spec)
    data["gates"]["spec_valid"] = not validate(spec, project).has_errors()
    wfmod.save(project, data)
    return {
        "ok": True,
        "project": str(project.root),
        "spec": str(project.spec_path),
        "brief": str(project.brief_path),
        "stage": data["stage"],
        "display": {"width": width, "height": height},
        "next": ["aiui design ingest <inputs...>", "aiui design build"],
    }


def _safe_copy(project: Project, src: Path) -> Path:
    dest_dir = project.design_dir / "inputs"
    dest_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(str(src.resolve()).encode("utf-8")).hexdigest()[:8]
    dest = dest_dir / f"{digest}-{src.name}"
    if not dest.exists():
        shutil.copy2(src, dest)
    return dest


def _png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as fh:
            head = fh.read(24)
    except OSError:
        return None
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def _html_summary(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    import re

    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    counts = {
        "divs": len(re.findall(r"<div\b", text, re.I)),
        "buttons": len(re.findall(r"<button\b", text, re.I)),
        "inputs": len(re.findall(r"<input\b", text, re.I)),
        "scripts": len(re.findall(r"<script\b", text, re.I)),
    }
    fixed = 'id="aiui-spec"' in text
    return {
        "title": (title.group(1).strip()[:120] if title else ""),
        "elements": counts,
        "is_aiui_prototype": fixed,
        "has_js": counts["scripts"] > 0,
    }


def _ingest_one(project: Project, src: Path, *, browser: str | None = None) -> dict[str, Any]:
    suffix = src.suffix.lower()
    item: dict[str, Any] = {
        "id": hashlib.sha256(str(src.resolve()).encode("utf-8")).hexdigest()[:12],
        "source": str(src),
        "kind": "note",
        "confidence": "none",
        "summary": "",
        "extracted": {},
        "limitations": [],
        "questions": [],
    }
    if suffix in IMAGE_EXT:
        dest = _safe_copy(project, src)
        size = _png_size(dest) if suffix == ".png" else None
        item.update(
            {
                "kind": "image",
                "path": project.rel(dest),
                "bytes": dest.stat().st_size,
                "summary": "reference image" + (f", {size[0]}×{size[1]}" if size else ""),
                "confidence": "pixel",
                "extracted": {"dimensions": list(size) if size else None},
                "limitations": ["layout/interaction are not extractable; the agent reads the image"],
                "questions": ["这张图是目标效果，还是只是风格参考？"],
            }
        )
    elif suffix in HTML_EXT:
        dest = _safe_copy(project, src)
        summary = _html_summary(dest)
        item.update(
            {
                "kind": "html",
                "path": project.rel(dest),
                "bytes": dest.stat().st_size,
                "summary": (summary["title"] or "HTML reference"),
                "confidence": "pixel",
                "extracted": summary,
                "limitations": [
                    "foreign HTML has no fixed spec; only the rendered pixels are a reliable reference",
                    "scripts/state may need several query states to capture",
                ],
                "questions": ["这个网页的哪些状态需要作为原型屏幕？"],
            }
        )
        # Render a reference screenshot at the spec display size.
        try:
            from .browser import screenshot

            spec = project.load_spec()
            disp = (spec.get("meta") or {}).get("display") or {}
            width = int(disp.get("width", 480))
            height = int(disp.get("height", 480))
            out = project.design_dir / "inputs" / f"{dest.stem}-render.png"
            screenshot(
                dest.resolve().as_uri(),
                out,
                width=width,
                height=height,
                browser=browser,
                require_aiui_ready=False,
            )
            item["rendered"] = project.rel(out)
        except Exception as exc:  # noqa: BLE001 - ingest must not fail on a missing browser
            item["limitations"].append(f"could not render a reference image: {exc}")
    elif suffix in CODE_EXT:
        dest = _safe_copy(project, src)
        text = dest.read_text(encoding="utf-8", errors="replace")
        import re

        screens = sorted(set(re.findall(r"\bui_([A-Za-z0-9_]+)_screen_init\b", text)))
        widgets = len(re.findall(r"\blv_(?:label|button|slider|arc|bar|switch|dropdown|image)_create\b", text))
        item.update(
            {
                "kind": "lvgl-c",
                "path": project.rel(dest),
                "bytes": dest.stat().st_size,
                "summary": f"LVGL C source, {widgets} widget constructors",
                "confidence": "layout",
                "extracted": {"screen_init_symbols": screens[:40], "widget_constructors": widgets},
                "limitations": [
                    "interface-only import in P0; runtime introspection lands in P1",
                    "events/callbacks cannot be recovered from source reliably",
                ],
                "questions": ["这些屏幕中哪些要纳入 MVP？点击/滑动分别对应什么命令？"],
            }
        )
    elif suffix in NOTE_EXT:
        dest = _safe_copy(project, src)
        text = dest.read_text(encoding="utf-8", errors="replace")[:4000]
        item.update(
            {
                "kind": "note",
                "path": project.rel(dest),
                "bytes": dest.stat().st_size,
                "summary": "notes / interaction description",
                "confidence": "text",
                "extracted": {"excerpt": text[:600]},
                "questions": [],
            }
        )
    else:
        dest = _safe_copy(project, src)
        item.update(
            {
                "kind": "file",
                "path": project.rel(dest),
                "bytes": dest.stat().st_size,
                "summary": f"unclassified file ({suffix or 'no suffix'})",
                "limitations": ["no adapter for this file type yet"],
            }
        )
    return item


def ingest(project: Project, inputs: list[str], *, browser: str | None = None) -> dict[str, Any]:
    if not inputs:
        raise AIUIError("E_ARGS", "no inputs given", "pass one or more files/directories")
    project.ensure_layout()
    evidence: dict[str, Any] = {"version": EVIDENCE_VERSION, "items": [], "suggested_questions": []}
    if project.evidence_path.is_file():
        try:
            evidence = read_json(project.evidence_path, what="evidence")
        except AIUIError:
            pass
    existing = {item.get("source") for item in evidence.get("items", [])}

    added: list[dict[str, Any]] = []
    for raw in inputs:
        src = Path(raw).expanduser()
        if not src.exists():
            raise AIUIError("E_NOT_FOUND", f"input not found: {src}", "pass an existing file or directory")
        paths = [src]
        if src.is_dir():
            paths = [p for p in sorted(src.rglob("*")) if p.is_file()]
            if not paths:
                raise AIUIError("E_ARGS", f"directory is empty: {src}", "")
        for path in paths:
            key = str(path.resolve())
            if key in existing:
                continue
            item = _ingest_one(project, path.resolve(), browser=browser)
            evidence["items"].append(item)
            existing.add(key)
            added.append(item)

    evidence["suggested_questions"] = _suggest_questions(evidence)
    write_json(project.evidence_path, evidence)
    data = wfmod.load(project)
    if data["stage"] == "intake":
        data["stage"] = "grill"
    wfmod.save(project, data)
    return {
        "ok": True,
        "added": len(added),
        "items": [
            {
                "id": item["id"],
                "kind": item["kind"],
                "path": item.get("path"),
                "confidence": item["confidence"],
                "summary": item["summary"],
                "limitations": item.get("limitations", []),
            }
            for item in added
        ],
        "suggested_questions": evidence["suggested_questions"],
        "next": "run the aiui-grill skill; record answers in design/brief.md and spec.open_questions",
    }


def _suggest_questions(evidence: dict[str, Any]) -> list[dict[str, str]]:
    kinds = {item.get("kind") for item in evidence.get("items", [])}
    questions: list[dict[str, str]] = []
    if "image" in kinds or "html" in kinds:
        questions.append(
            {
                "id": "q_display",
                "severity": "blocking",
                "question": "目标屏幕的分辨率、色深与输入方式（触摸/编码器/按键）是什么？",
                "why": "决定布局坐标与控件映射",
            }
        )
        questions.append(
            {
                "id": "q_interactions",
                "severity": "blocking",
                "question": "每个可点击/可拖动控件触发什么命令或事件？状态如何变化？",
                "why": "决定 contract 与 presenter 规则",
            }
        )
    questions.append(
        {
            "id": "q_font",
            "severity": "normal",
            "question": "字体有指定文件吗？需要中文/多语言吗？没有的话是否接受内置字体？",
            "why": "决定原型与 LVGL 的字体一致性",
        }
    )
    if "lvgl-c" in kinds:
        questions.append(
            {
                "id": "q_import_scope",
                "severity": "blocking",
                "question": "既有代码哪些屏幕要迁入 MVP？原代码是否保持不动（wrap 模式）？",
                "why": "决定导入/重建策略",
            }
        )
    questions.append(
        {
            "id": "q_assets",
            "severity": "normal",
            "question": "缺失的图标/图片：你提供，还是允许用程序化占位/内置图标生成？",
            "why": "避免 Agent 私自生成素材",
        }
    )
    return questions


def doctor(project: Project | None = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, hint: str = "", level: str = "error") -> None:
        checks.append({"name": name, "ok": ok, "level": level, "detail": detail, "hint": hint})

    add("python", sys.version_info >= PYTHON_MIN, sys.version.split()[0], f"need Python >= {PYTHON_MIN[0]}.{PYTHON_MIN[1]}")
    try:
        browser = find_browser()
        add("browser", True, str(browser), "used for design shots and scenario self-tests")
    except EnvironmentError as exc:
        add("browser", False, exc.message, exc.hint)
    add("component", True, version_string(), "")

    if project is not None:
        add("project.spec", project.spec_path.is_file(), str(project.spec_path), "run `aiui design new`")
        if project.spec_path.is_file():
            spec = project.load_spec()
            issues = validate(spec, project)
            add(
                "project.spec_valid",
                not issues.has_errors(),
                f"{len(issues.errors)} error(s), {len(issues.warnings)} warning(s)",
                "run `aiui design check`",
            )
            add("project.brief", project.brief_path.is_file(), str(project.brief_path), "grill stage output", "warn")
        add("project.workflow", project.workflow_path.is_file(), str(project.workflow_path), "created by design new", "warn")
        data = wfmod.load(project)
        add("project.stage", data["stage"] in wfmod.STAGES, data["stage"], "")

    # Host toolchain: the portable tools wrappers or a system install.
    try:
        from . import build as build_mod

        add("build.cmake", True, build_mod.cmake(), "", "warn")
        add("build.cc", True, build_mod.compiler(), "", "warn")
        try:
            add("build.lvgl", True, str(build_mod.lvgl_dir(project or Project.at(Path(".")))), "", "warn")
        except Exception as exc:  # noqa: BLE001
            add("build.lvgl", False, str(exc), "run `aiui fetch-lvgl` or bootstrap.sh", "warn")
        add("build.sdl2", True, str(build_mod.sdl2_dir() or "system SDL2"), "", "warn")
    except Exception as exc:  # noqa: BLE001
        add("build.toolchain", False, str(exc), "run middleware/tooling/scripts/bootstrap.sh", "warn")
    for tool in ("node", "pnpm"):
        found = shutil.which(tool)
        add(f"tool.{tool}", bool(found), found or "not found", "optional: font conversion / asset tooling", "warn")
    font_tool = (COMPONENT_ROOT / "tools" / "npm" / "node_modules" / ".bin" / "lv_font_conv")
    add("tool.lv_font_conv", font_tool.is_file() or bool(shutil.which("lv_font_conv")), str(font_tool) if font_tool.is_file() else "not found", "optional; builtin fonts fall back", "warn")
    ok = all(c["ok"] for c in checks if c["level"] == "error")
    return {"ok": ok, "checks": checks, "version": version_string()}


def status(project: Project) -> dict[str, Any]:
    data = wfmod.load(project)
    spec_exists = project.spec_path.is_file()
    current_spec = sha256_value(project.load_spec()) if spec_exists else None
    current_html = sha256_file(project.html_path) if project.html_path.is_file() else None
    stale = bool(
        data["hashes"].get("spec")
        and current_spec
        and data["hashes"]["spec"] != current_spec
    )
    return {
        "ok": True,
        "project": str(project.root),
        "stage": data["stage"],
        "gates": data["gates"],
        "open_questions": data["open_questions"],
        "hashes": {
            "spec_work": current_spec,
            "html_work": current_html,
            "approved_spec": data["hashes"].get("approved_spec"),
            "approved_html": data["hashes"].get("approved_html"),
        },
        "stale": stale,
        "approval": data.get("approval"),
        "next_actions": data["next_actions"],
        "spec": str(project.spec_path) if spec_exists else None,
        "html": str(project.html_path) if project.html_path.is_file() else None,
    }
