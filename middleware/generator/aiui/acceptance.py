"""Human acceptance package: a native review app + a human report.

The AI/dev toolchain stays in ``aiui``.  The human only runs ``run.sh`` (or
``run.cmd``) and reads ``report.html``; no Python or browser is required.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import stat
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from . import build as build_mod
from . import verify as verify_mod
from . import workflow as wfmod
from .errors import AIUIError
from .hashing import sha256_file
from .jsonio import read_json, write_json, write_text
from .paths import COMPONENT_ROOT, Project


def _latest_report(project: Project) -> Path | None:
    reports = sorted((project.aiui_dir / "reports").glob("verify-*/report.json"))
    return reports[-1] if reports else None


def _image_data(path: str | Path | None) -> str:
    if not path:
        return ""
    p = Path(path)
    if not p.is_file():
        return ""
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")


def _font_script() -> str:
    entries = []
    for family, name in (
        ("ReportLatin", "NotoSansLatin-Regular.woff"),
        ("ReportCJK", "NotoSansSC-subset.woff2"),
    ):
        path = COMPONENT_ROOT / "middleware" / "generator" / "aiui" / "assets" / name
        if path.is_file():
            entries.append((family, base64.b64encode(path.read_bytes()).decode("ascii")))
    if not entries:
        return ""
    payload = json.dumps([{"family": f, "data": d} for f, d in entries])
    return """<script>
(function(){
  var fonts = %s;
  function add(font){
    var bin = atob(font.data), bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    var face = new FontFace(font.family, bytes.buffer);
    return face.load().then(function(loaded){ document.fonts.add(loaded); });
  }
  Promise.all(fonts.map(add)).then(function(){ document.documentElement.style.setProperty('--report-font-ready','1'); })
    .catch(function(){});
})();
</script>""" % payload


def _human_report(project: Project, report: dict[str, Any], panel: dict[str, Any], out: Path) -> str:
    ok = bool(report.get("ok"))
    font_script = _font_script()
    title = (panel.get("project") or project.root.name)
    screens = report.get("screens") or []
    rows = []
    for screen in screens:
        pixel = screen.get("pixel") or {}
        structure = screen.get("structure") or {}
        rows.append(
            "<section><h2>{name} <span class='{cls}'>{verdict}</span></h2>"
            "<p class='meta'>像素差异 {diff:.2f}% · 结构 F1 {f1:.3f}</p>"
            "<div class='shots'>"
            "<figure><img src='{ref}'><figcaption>原型参考</figcaption></figure>"
            "<figure><img src='{cur}'><figcaption>SDL 当前</figcaption></figure>"
            "<figure><img src='{heat}'><figcaption>热力图</figcaption></figure>"
            "</div></section>".format(
                name=screen.get("name"),
                cls="pass" if screen.get("pass") else "fail",
                verdict="通过" if screen.get("pass") else "需检查",
                diff=float(pixel.get("diff_ratio", 0)) * 100,
                f1=float(structure.get("f1", 0)),
                ref=_image_data(screen.get("reference")),
                cur=_image_data(screen.get("current")),
                heat=_image_data(screen.get("heatmap")),
            )
        )
    checklist = panel.get("checklist") or []
    steps = []
    seen = set()
    for step in checklist:
        if not step.get("step") or step.get("step") == step.get("scenario"):
            continue
        key = step.get("step")
        if key in seen:
            continue
        seen.add(key)
        steps.append(
            "<li><strong>{step}</strong>{expect}</li>".format(
                step=step.get("step", ""),
                expect=(f" → 预期：{step['expect']}" if step.get("expect") else ""),
            )
        )
    input_desc = panel.get("input", "touch")
    touch = panel.get("touch") or {}
    gestures = [k for k in ("tap", "long_press", "swipe", "multi_touch") if touch.get(k)]
    input_desc = f"{input_desc} ({', '.join(gestures)})" if gestures else input_desc
    known = [
        "字体抗锯齿/字距与浏览器不同，1–3% 像素差异属正常范围；以热力图和结构 F1 为准。",
        "这是 SDL 仿真器验收，不是目标板真机验收；真机还需做触摸/性能/存储验证。",
        "鼠标模拟单指触摸；长按/滑动/多点触控未在 MVP 实现。",
    ]
    html = f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><title>{title} 验收报告</title>
<style>
body {{ font-family: "ReportLatin", "ReportCJK", "Noto Sans", sans-serif; margin: 0; color:#25211c; background:#f5f1e8; }}
main {{ max-width: 1180px; margin: 0 auto; padding: 32px 24px 64px; }}
h1 {{ font-size: 30px; margin: 0 0 6px; }}
h2 {{ font-size: 20px; margin: 28px 0 8px; }}
.meta {{ color:#8d8579; font-size: 13px; }}
.verdict {{ font-size: 13px; padding: 4px 9px; border-radius: 999px; margin-left: 8px; }}
.pass {{ background:#dff0e4; color:#1f6b3a; }}
.fail {{ background:#f6d9d2; color:#8a2d1a; }}
.banner {{ padding: 14px 18px; border-radius: 12px; background: {'#dff0e4' if ok else '#f6d9d2'}; margin: 18px 0; }}
.shots {{ display:flex; gap:14px; flex-wrap:wrap; }}
figure {{ margin:0; width:300px; }}
figure img {{ width:300px; border-radius:10px; border:1px solid #ddd; background:#000; }}
figcaption {{ font-size:12px; color:#8d8579; margin-top:4px; }}
ul {{ line-height:1.9; }}
code, pre {{ background:#ebe5da; border-radius:8px; padding:2px 6px; font-family:"ReportLatin","ReportCJK",monospace; }}
pre {{ padding:12px; overflow:auto; }}
.small {{ font-size:12px; color:#8d8579; }}
</style>
<main>
<h1>{title} · 人类验收报告</h1>
<p class="meta">输入：{input_desc} · 范围：SDL 仿真器 · 生成：{report.get('created_at', '')}</p>
<div class="banner">{'✅ 验证门禁全部通过，可以开始人工验收。' if ok else '❌ 验证未通过，请先修复报告中的失败项。'}</div>
<p>这份报告对应一个可运行的 <code>review</code> 程序。打开 <code>run.sh</code>（Windows 为 <code>run.cmd</code>）后，左侧是设备，右侧是 IO 面板；点设备上的控件或在面板里发命令，面板会显示最近操作和状态。</p>
<h2>建议这样试</h2>
<ul>{''.join(steps[:12]) or '<li>按面板中的控件逐项操作。</li>'}</ul>
<h2>已知差异</h2>
<ul>{''.join(f'<li>{x}</li>' for x in known)}</ul>
{''.join(rows)}
<h2>验收记录</h2>
<p>在 review 程序底部点击 <strong>Accept</strong> 或 <strong>Reject</strong>，会写入 <code>acceptance.json</code>。AI 侧可用 <code>aiui acceptance status --project .</code> 读取。</p>
<p class="small">报告哈希 / 构建信息见 <code>package.json</code> 与 <code>report.json</code>。HTML 目录不属于本报告。</p>
</main>
{font_script}
</html>"""
    path = out / "report.html"
    write_text(path, html)
    return str(path)


def _readme(project: Project, panel: dict[str, Any]) -> str:
    return f"""aiui 人类验收包 — {panel.get('project') or project.root.name}

1. 打开 report.html 看结论和每屏对比。
2. 运行：
   Linux/macOS:  ./run.sh
   Windows:      run.cmd
3. 左侧是设备，右侧是 IO 面板。鼠标点击 = 单指触摸。
4. 按 report.html 的“建议这样试”操作，确认交互符合预期。
5. 点击 Accept 或 Reject，生成 acceptance.json。
6. 把 acceptance.json / 截图/备注交回 AI 或项目负责人。

注意：
- 这是 SDL 仿真器验收，不是目标板真机验收。
- 鼠标模拟单指触摸；长按/滑动/多点未在 MVP 实现。
- 如程序打不开，先看本目录 report.html；运行库问题见 lib/ 与 run.sh。
"""


def _copy_runtime_libs(binary: Path, libdir: Path) -> list[str]:
    copied: list[str] = []
    libdir.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(["ldd", str(binary)], capture_output=True, text=True, timeout=10)
    except Exception:  # noqa: BLE001
        return copied
    for line in proc.stdout.splitlines():
        if "=>" not in line:
            continue
        name = line.split("=>")[0].strip()
        src = line.split("=>")[1].strip().split(" (")[0]
        if not name.startswith("libSDL2") or not src or not Path(src).is_file():
            continue
        target = libdir / name
        try:
            shutil.copy2(src, target)
            copied.append(name)
        except OSError:
            pass
    return copied


def package(
    project: Project,
    *,
    out: Path | None = None,
    rebuild: bool = True,
    no_verify: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    report = None
    if not no_verify:
        report = verify_mod.verify(project, rebuild=rebuild)
    else:
        path = _latest_report(project)
        if path:
            report = read_json(path, what="verify report")
    if not report:
        raise AIUIError("E_NOT_VERIFIED", "no verify report found", "run `aiui verify` first")
    if not report.get("ok"):
        raise AIUIError("E_NOT_VERIFIED", "verify is not green; refusing to package", "fix failures[] first")
    if not (project.root / "build" / "sim_review").is_file():
        build_mod.build(project)
    binary = project.root / "build" / "sim_review"
    if not binary.is_file():
        raise AIUIError("E_BUILD", "sim_review was not built", "check the build log; the review target needs SDL2")

    panel = read_json(project.root / "panel" / "panel.json", what="panel")
    target = out or (project.root / "acceptance" / project.root.name)
    if target.exists():
        if not force:
            raise AIUIError("E_EXISTS", f"acceptance package already exists: {target}", "pass --force to replace it")
        shutil.rmtree(target)
    target.mkdir(parents=True)
    libdir = target / "lib"
    review_name = "review.exe" if os.name == "nt" else "review"
    review = target / review_name
    shutil.copy2(binary, review)
    review.chmod(review.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    libs = _copy_runtime_libs(binary, libdir)

    refs = target / "references"
    refs.mkdir()
    for png in sorted((project.root / "reference").glob("*.png")):
        shutil.copy2(png, refs / png.name)

    human = _human_report(project, report, panel, target)
    write_json(target / "report.json", report)
    write_text(target / "README.txt", _readme(project, panel))
    write_json(target / "acceptance.json", {"decision": None, "at": None, "by": "human", "note": ""})
    run = target / ("run.cmd" if os.name == "nt" else "run.sh")
    if os.name == "nt":
        write_text(run, "@echo off\\r\\nset PATH=%~dp0lib;%PATH%\\r\\nreview.exe\\r\\n")
    else:
        write_text(
            run,
            "#!/usr/bin/env bash\nset -e\ncd \"$(dirname \"$0\")\"\n"
            "export LD_LIBRARY_PATH=\"$PWD/lib:${LD_LIBRARY_PATH:-}\"\n"
            "exec ./review\n",
        )
        run.chmod(0o755)
    manifest = {
        "version": 1,
        "project": panel.get("project") or project.root.name,
        "created_at": wfmod.now_iso(),
        "scope": "simulator",
        "binary": {"file": review_name, "sha256": sha256_file(review)},
        "report": {"file": "report.html", "sha256": sha256_file(target / "report.html")},
        "verify": {"ok": report.get("ok"), "created_at": report.get("created_at")},
        "input": panel.get("input"),
        "libs": libs,
    }
    write_json(target / "package.json", manifest)
    data = wfmod.load(project)
    data["acceptance"] = {"package": project.rel(target), "scope": "simulator", "decision": None}
    wfmod.save(project, data)
    return {
        "ok": True,
        "package": str(target),
        "run": str(run),
        "report": human,
        "binary": str(review),
        "libs": libs,
        "next": [f"run {run}", "open report.html", "click Accept/Reject in review"],
    }


def _find_package(project: Project, package_dir: str | None = None) -> Path | None:
    if package_dir:
        path = Path(package_dir)
        return path if (path / "acceptance.json").is_file() else None
    packages = sorted((project.root / "acceptance").glob("*/acceptance.json"))
    return packages[-1] if packages else None


def status(project: Project, package_dir: str | None = None) -> dict[str, Any]:
    pkg = _find_package(project, package_dir)
    if not pkg:
        return {"ok": True, "decision": None, "package": None}
    data = read_json(pkg, what="acceptance decision")
    decision = data.get("decision")
    wf = wfmod.load(project)
    if decision == "accept" and not wf["gates"].get("accepted"):
        wf["stage"] = "accepted"
        wf["gates"]["accepted"] = True
        wf["acceptance"] = {"package": project.rel(pkg.parent), "scope": "simulator", "decision": "accept", "at": data.get("at"), "note": data.get("note", "")}
        wfmod.save(project, wf)
    elif decision == "reject" and wf["gates"].get("accepted"):
        wf["stage"] = "verified"
        wf["gates"]["accepted"] = False
        wf["acceptance"] = {"package": project.rel(pkg.parent), "scope": "simulator", "decision": "reject", "at": data.get("at"), "note": data.get("note", "")}
        wfmod.save(project, wf)
    return {"ok": True, "package": str(pkg.parent), "decision": decision, "at": data.get("at"), "note": data.get("note")}


def decide(project: Project, accept: bool, note: str = "", package_dir: str | None = None) -> dict[str, Any]:
    pkg = _find_package(project, package_dir)
    if not pkg:
        raise AIUIError("E_NOT_FOUND", "no acceptance package", "run `aiui acceptance package` first")
    decision = {
        "decision": "accept" if accept else "reject",
        "at": wfmod.now_iso(),
        "by": "human",
        "note": note,
    }
    write_json(pkg, decision)
    data = wfmod.load(project)
    data["acceptance"] = {
        "package": project.rel(pkg.parent),
        "scope": "simulator",
        "decision": decision["decision"],
        "at": decision["at"],
        "note": note,
    }
    if accept:
        data["stage"] = "accepted"
        data["gates"]["accepted"] = True
    else:
        if data["stage"] == "accepted":
            data["stage"] = "verified"
        data["gates"]["accepted"] = False
    wfmod.save(project, data)
    return {"ok": True, "package": str(pkg.parent), **decision}
