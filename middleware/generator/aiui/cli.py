"""Command line interface.

Every command is designed for an agent first: JSON output (``--json``), stable
error codes, and a ``next``/``next_actions`` field.  The human output is a thin
summary on top of the same data.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

from . import version_string
from . import design as design_mod
from . import proto as proto_mod
from . import workflow as wfmod
from .errors import AIUIError, EXIT_CHECK_FAILED, EXIT_OK, EXIT_USAGE
from .paths import COMPONENT_ROOT, Project
from .serve import serve as serve_project
from .spec import validate

#: Default port for the live console.  ``--port 0`` asks the OS for a random one;
#: attach commands then need ``--url`` (or ``AIUI_LIVE_URL``) instead of the default.
LIVE_DEFAULT_PORT = 8787
LIVE_DEFAULT_URL = f"http://127.0.0.1:{LIVE_DEFAULT_PORT}"
#: Client-side timeout for live HTTP calls (matches the MCP shell-out budget).
LIVE_HTTP_TIMEOUT = 30.0


# --------------------------------------------------------------------- output
def _print(obj: Any, as_json: bool, human: Callable[[Any], None] | None = None) -> None:
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    elif human:
        human(obj)
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))


def _emit_error(exc: AIUIError, as_json: bool) -> None:
    if as_json:
        print(json.dumps(exc.as_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"  hint: {exc.hint}", file=sys.stderr)
        details = exc.details.get("issues") if exc.details else None
        if details:
            for issue in details[:12]:
                print(f"  {issue['severity']} {issue['code']} {issue['path']}: {issue['message']}", file=sys.stderr)
                if issue.get("hint"):
                    print(f"        → {issue['hint']}", file=sys.stderr)
            if len(details) > 12:
                print(f"  … {len(details) - 12} more issue(s); use --json for all", file=sys.stderr)


# ------------------------------------------------------------------- project
def _project(args: argparse.Namespace, *, create: bool = False) -> Project:
    raw = Path(args.project or ".").expanduser()
    if create:
        raw.mkdir(parents=True, exist_ok=True)
    return Project.at(raw)


# -------------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="aiui",
        description="Design-first LVGL MVP component toolchain",
    )
    p.add_argument("--version", action="version", version=version_string())
    p.add_argument("--debug", action="store_true", help="print a traceback on internal errors")
    sub = p.add_subparsers(dest="command", required=True)

    def add_json(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--json", action="store_true", help="machine-readable output")

    # version
    v = sub.add_parser("version", help="print component version")
    add_json(v)

    # doctor
    d = sub.add_parser("doctor", help="check environment and project health")
    d.add_argument("--project", default=".")
    add_json(d)

    # status
    st = sub.add_parser("status", help="workflow stage, gates and next actions")
    st.add_argument("--project", default=".")
    add_json(st)

    # component distribution
    inst = sub.add_parser("install", help="install the component into .aiui/component")
    inst.add_argument("--project", default=".")
    inst.add_argument("--force", action="store_true")
    inst.add_argument("--lvgl", default=None)
    add_json(inst)

    fetch = sub.add_parser("fetch-lvgl", help="download a pinned LVGL source tree into .aiui/vendor")
    fetch.add_argument("--project", default=".")
    fetch.add_argument("--version", default="9.5.0")
    add_json(fetch)

    init = sub.add_parser("init", help="scaffold a project (design + contract dirs)")
    init.add_argument("--project", default=".")
    init.add_argument("--name", required=True)
    init.add_argument("--width", type=int, default=480)
    init.add_argument("--height", type=int, default=480)
    init.add_argument("--input", default=None, choices=["touch", "encoder", "keys", "touch+encoder"],
                      help="explicitly answer the blocking q_input question; omit to leave it open")
    init.add_argument("--language", default="en")
    add_json(init)

    # human acceptance
    acc = sub.add_parser("acceptance", help="build/read the human acceptance package")
    asub = acc.add_subparsers(dest="acceptance_command", required=True)
    ap = asub.add_parser("package", help="build native review app + human report (requires verify green)")
    ap.add_argument("--project", default=".")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--force", action="store_true")
    add_json(ap)
    ast = asub.add_parser("status", help="read the human decision")
    ast.add_argument("--project", default=".")
    ast.add_argument("--package", default=None)
    add_json(ast)
    aac = asub.add_parser("accept", help="record human acceptance")
    aac.add_argument("--project", default=".")
    aac.add_argument("--package", default=None)
    aac.add_argument("--note", default="")
    add_json(aac)
    arj = asub.add_parser("reject", help="record human rejection")
    arj.add_argument("--project", default=".")
    arj.add_argument("--package", default=None)
    arj.add_argument("--note", default="")
    add_json(arj)

    # importers
    imp = sub.add_parser("import", help="convert foreign inputs into design evidence/spec drafts")
    isub = imp.add_subparsers(dest="import_command", required=True)
    ic = isub.add_parser("lvgl-c", help="scan IDE-generated LVGL C into a spec draft")
    ic.add_argument("--project", default=".")
    ic.add_argument("--src", required=True)
    ic.add_argument("--name", default=None)
    ic.add_argument("--width", type=int, default=480)
    ic.add_argument("--height", type=int, default=480)
    ic.add_argument("--apply", action="store_true", help="write design/prototype.spec.json if none exists")
    add_json(ic)
    ir = isub.add_parser("ref", help="ingest images/HTML as references + evidence")
    ir.add_argument("--project", default=".")
    ir.add_argument("inputs", nargs="+")
    ir.add_argument("--browser", default=None)
    add_json(ir)
    ifg = isub.add_parser("figma", help="Figma REST import (requires FIGMA_TOKEN)")
    ifg.add_argument("--project", default=".")
    ifg.add_argument("--file-key", required=True)
    ifg.add_argument("--name", default=None)
    ifg.add_argument("--width", type=int, default=480)
    ifg.add_argument("--height", type=int, default=480)
    ifg.add_argument("--apply", action="store_true")
    add_json(ifg)

    # design
    design = sub.add_parser("design", help="design stage: fixed-format HTML prototype")
    dsub = design.add_subparsers(dest="design_command", required=True)

    new = dsub.add_parser("new", help="create design/prototype.spec.json + brief")
    new.add_argument("--project", default=".")
    new.add_argument("--name", required=True)
    new.add_argument("--width", type=int, required=True)
    new.add_argument("--height", type=int, required=True)
    new.add_argument("--input", default=None, choices=["touch", "encoder", "keys", "touch+encoder"],
                     help="explicitly answer the blocking q_input question; omit to leave it open")
    new.add_argument("--language", default="en")
    new.add_argument("--force", action="store_true")
    add_json(new)

    ing = dsub.add_parser("ingest", help="inventory images/HTML/IDE exports/notes")
    ing.add_argument("--project", default=".")
    ing.add_argument("inputs", nargs="+")
    ing.add_argument("--browser", default=None)
    add_json(ing)

    bld = dsub.add_parser("build", help="validate and build prototype.html")
    bld.add_argument("--project", default=".")
    bld.add_argument("--check", dest="check_only", action="store_true", help="validate without writing")
    add_json(bld)

    srv = dsub.add_parser("serve", help="serve the prototype with live reload")
    srv.add_argument("--project", default=".")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=0)
    srv.add_argument("--no-open", action="store_true")

    shot = dsub.add_parser("shot", help="render exact-size reference screenshots")
    shot.add_argument("--project", default=".")
    shot.add_argument("--browser", default=None)
    add_json(shot)

    prev = dsub.add_parser("preview", help="render one screen/state preview")
    prev.add_argument("--project", default=".")
    prev.add_argument("--screen", default=None)
    prev.add_argument("--set", default=None, help="k:v,k:v overrides")
    prev.add_argument("--browser", default=None)
    add_json(prev)

    chk = dsub.add_parser("check", help="recompute all design gates")
    chk.add_argument("--project", default=".")
    chk.add_argument("--render", action="store_true", help="also render shots and run scenarios")
    chk.add_argument("--browser", default=None)
    add_json(chk)

    app = dsub.add_parser(
        "approve",
        help="freeze the approved design from a human live-console receipt (--receipt required)",
        description=(
            "Validate the receipt written by the live console (human approval phrase + reviewed "
            "screenshots + trace + coverage) and freeze design/approved/*. --confirmation alone "
            "is NOT sufficient; agents must never approve on the user's behalf."
        ),
    )
    app.add_argument("--project", default=".")
    app.add_argument("--by", default=None, help="who confirmed (optional; the receipt reviewer is authoritative)")
    app.add_argument("--confirmation", default=None,
                     help="(legacy) user's words; alone this fails — the human must approve in the console")
    app.add_argument("--receipt", default=None,
                     help="console-issued receipt file (default: design/approved/receipt.json)")
    app.add_argument("--browser", default=None)
    app.add_argument("--no-render", action="store_true")
    app.add_argument("--dry-run", action="store_true", help="validate the receipt/gates without writing or consuming the nonce")
    add_json(app)

    reop = dsub.add_parser("reopen", help="revoke approval after the design changed")
    reop.add_argument("--project", default=".")
    reop.add_argument("--reason", default="design changed")
    add_json(reop)

    # extraction / generation (P0-B)
    ext = sub.add_parser("extract", help="project the approved prototype into contract/IR/scenarios")
    ext.add_argument("--project", default=".")
    add_json(ext)

    gen = sub.add_parser("gen", help="generate code and artifacts from the approved prototype")
    gen.add_argument("--project", default=".")
    gen.add_argument("--check", action="store_true")
    gen.add_argument("--plan", action="store_true", help="show the incremental change plan without writing")
    gen.add_argument("--force", action="store_true")
    gen.add_argument("--adopt", action="append", default=[], metavar="PATH", help="treat a generated file as user-owned")
    gen.add_argument("--new", dest="new_mode", action="store_true", help="write .new instead of overwriting a modified generated file")
    gen.add_argument("--migrate", action="store_true", help="migrate an older generated layout (currently a safe update)")
    add_json(gen)

    # build / test / verify
    bld = sub.add_parser("build", help="build the generated simulator and tests")
    bld.add_argument("--project", default=".")
    bld.add_argument("--clean", action="store_true")
    bld.add_argument("--sanitize", action="store_true")
    add_json(bld)

    tst = sub.add_parser("test", help="run the generated C tests")
    tst.add_argument("--project", default=".")
    add_json(tst)

    ver = sub.add_parser("verify", help="build + test + pixel/structure/perf/leak gates")
    ver.add_argument("--project", default=".")
    ver.add_argument("--strict", action="store_true")
    ver.add_argument("--no-build", action="store_true")
    add_json(ver)

    perf = sub.add_parser("perf", help="run one frame and print simulator memory counters")
    perf.add_argument("--project", default=".")
    add_json(perf)

    size = sub.add_parser("size", help="host section sizes of the simulator")
    size.add_argument("--project", default=".")
    add_json(size)

    sim = sub.add_parser("sim", help="launch the SDL simulator")
    sim.add_argument("--project", default=".")
    sim.add_argument("--headless", action="store_true")
    sim.add_argument("--pipe", action="store_true")

    replay = sub.add_parser("replay", help="replay a recorded scenario JSON against the simulator")
    replay.add_argument("--project", default=".")
    replay.add_argument("file")
    add_json(replay)

    panel = sub.add_parser("panel", help="launch the developer Web panel (not the human acceptance app)")
    panel.add_argument("--project", default=".")
    panel.add_argument("--host", default="127.0.0.1")
    panel.add_argument("--port", type=int, default=0)
    panel.add_argument("--no-open", action="store_true")

    # live (LIVE-API v1: start a session, or attach to a running one over HTTP)
    live = sub.add_parser(
        "live",
        help="start a live session, or control a running one (LIVE-API v1)",
        description=(
            "With no subcommand: start the live console and keep serving. "
            "Subcommands attach to an already running session over HTTP and print "
            "the documented JSON with --json."
        ),
    )
    live.add_argument("--project", default=".")
    live.add_argument("--host", default="127.0.0.1")
    live.add_argument("--port", type=int, default=LIVE_DEFAULT_PORT,
                      help=f"console port (default {LIVE_DEFAULT_PORT}; 0 = random)")
    live.add_argument("--sim", choices=["auto", "stub", "real"], default="auto")
    live.add_argument("--markup", default=None, help="override design/app.ui.xml")
    live.add_argument("--allow-remote", action="store_true",
                      help="permit binding a non-loopback --host (explicit opt-in)")
    live.add_argument("--open", action="store_true", help="open the console in a browser")
    live.add_argument("--trace", action="append", default=[], metavar="PATH",
                      help="recorded design/traces/*.json counted toward coverage (repeatable)")
    live.add_argument("--receipt-timeout", type=int, default=30,
                      help="human approval window in minutes (default 30)")
    add_json(live)
    lsub = live.add_subparsers(dest="live_command")

    def add_live(name: str, help_text: str) -> argparse.ArgumentParser:
        sp = lsub.add_parser(name, help=help_text)
        sp.add_argument("--url", default=None,
                        help=f"console URL (default: $AIUI_LIVE_URL or {LIVE_DEFAULT_URL})")
        # SUPPRESS keeps a leading global-style --json from being reset to False.
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="machine-readable output")
        return sp

    add_live("status", "session status, hashes, reload and sim info (GET /api/status)")
    lsend = add_live("send", "send cmd/event/tap/set/state/screen (POST /api/send)")
    lsend.add_argument("--kind", choices=["cmd", "event", "tap", "set", "state", "screen"],
                       default="cmd")
    lsend.add_argument("--name", required=True)
    lsend.add_argument("--value", default="0", help="scalar value (JSON parsed; default 0)")
    lshot = add_live("shot", "save a real frame under design/shots (POST /api/screenshot)")
    lshot.add_argument("--name", required=True)
    lshot.add_argument("--screen", default=None)
    lshot.add_argument("--set", default=None, metavar="K:V,K:V", help="debug subject overrides")
    lscn = add_live("scenario", "run or record a scenario (POST /api/scenario/{run,record})")
    lscn.add_argument("--name", default=None, help="scenario name to run")
    lscn.add_argument("--steps", default=None,
                      help="inline JSON steps, a JSON file path, or @json-file")
    lscn.add_argument("--record", choices=["start", "stop"], default=None)
    lscn.add_argument("--save", default=None, help="trace path for --record stop")
    lins = add_live("inspect", "hit-test a control at (x, y) (POST /api/inspect)")
    lins.add_argument("--x", type=int, required=True)
    lins.add_argument("--y", type=int, required=True)
    lapp = add_live("apply", "structured markup edits (POST /api/spec/apply)")
    lapp.add_argument("--ops", default=None, help="inline JSON ops array")
    lapp.add_argument("--ops-file", default=None, help="JSON file with an ops array")

    # lint
    lint = sub.add_parser("lint", help="check generated-file hygiene and architecture rules")
    lint.add_argument("--project", default=".")
    add_json(lint)

    # mcp manifest
    mcp = sub.add_parser("mcp-manifest", help="print MCP tool definitions")
    add_json(mcp)

    return p


# ------------------------------------------------------------------- handlers
def cmd_version(args: argparse.Namespace) -> int:
    _print({"ok": True, "version": version_string()}, args.json, lambda o: print(o["version"]))
    return EXIT_OK


def cmd_doctor(args: argparse.Namespace) -> int:
    try:
        project = _project(args)
    except AIUIError:
        project = None
    report = design_mod.doctor(project)
    if args.json:
        _print(report, True)
    else:
        print(f"aiui {report['version']}")
        for check in report["checks"]:
            mark = "ok  " if check["ok"] else ("warn" if check["level"] == "warn" else "FAIL")
            print(f"  {mark} {check['name']}: {check['detail']}")
            if not check["ok"] and check.get("hint"):
                print(f"       → {check['hint']}")
    return EXIT_OK if report["ok"] else EXIT_CHECK_FAILED


def cmd_status(args: argparse.Namespace) -> int:
    project = _project(args)
    report = design_mod.status(project)
    if args.json:
        _print(report, True)
    else:
        print(f"stage: {report['stage']}")
        print("gates: " + ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in report["gates"].items()))
        if report["open_questions"].get("blocking"):
            print(f"blocking questions: {report['open_questions']['blocking']}")
        if report["stale"]:
            print("WARNING: spec changed since the last build/approval")
        print("next:")
        for action in report["next_actions"]:
            print(f"  - {action}")
    return EXIT_OK


def cmd_acceptance(args: argparse.Namespace) -> int:
    from . import acceptance

    project = _project(args, create=True)
    if args.acceptance_command == "package":
        out = Path(args.out).expanduser().resolve() if args.out else None
        report = acceptance.package(project, out=out, no_verify=args.no_verify, force=args.force)
    elif args.acceptance_command == "status":
        report = acceptance.status(project, args.package)
    elif args.acceptance_command == "accept":
        report = acceptance.decide(project, True, args.note, args.package)
    else:
        report = acceptance.decide(project, False, args.note, args.package)
    if args.json:
        _print(report, True)
    else:
        if args.acceptance_command == "package":
            print(f"package: {report['package']}")
            print(f"run:     {report['run']}")
            print(f"report:  {report['report']}")
        else:
            print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_import(args: argparse.Namespace) -> int:
    from . import importers

    project = _project(args, create=True)
    if args.import_command == "lvgl-c":
        report = importers.import_lvgl_c(
            project,
            Path(args.src).expanduser().resolve(),
            name=args.name,
            width=args.width,
            height=args.height,
            apply=args.apply,
        )
    elif args.import_command == "ref":
        from . import design as design_mod

        report = design_mod.ingest(project, args.inputs, browser=args.browser)
    else:
        import os

        token = os.environ.get("FIGMA_TOKEN")
        if not token:
            raise AIUIError(
                "E_FIGMA_TOKEN",
                "FIGMA_TOKEN is not set",
                "create a Figma personal access token and set FIGMA_TOKEN",
            )
        doc = importers.fetch_figma(args.file_key, token)
        spec = importers.figma_document_to_spec(
            doc,
            name=args.name or project.root.name,
            width=args.width,
            height=args.height,
        )
        from .jsonio import write_json, write_text
        from .spec import validate

        out_dir = project.design_dir / "imports" / "figma"
        out_dir.mkdir(parents=True, exist_ok=True)
        spec_path = out_dir / f"{importers._ident(spec['meta']['name'])}.spec.json"
        write_json(spec_path, spec)
        issues = validate(spec, project)
        report = {
            "ok": not issues.has_errors(),
            "source": "figma:" + args.file_key,
            "screens": [s["id"] for s in spec["screens"]],
            "spec": str(spec_path),
            "issues": issues.as_list(),
            "limitations": ["images need separate export", "interactions need the grill"],
        }
        if args.apply:
            if project.spec_path.exists():
                raise AIUIError("E_EXISTS", "prototype.spec.json already exists", "merge the draft manually")
            write_json(project.spec_path, spec)
            from . import design as design_mod

            write_text(project.brief_path, design_mod.brief_template(spec))
            report["applied"] = True
    if args.json:
        _print(report, True)
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_OK if report.get("ok", True) else EXIT_CHECK_FAILED


def cmd_install(args: argparse.Namespace) -> int:
    from . import dist

    project = _project(args, create=True)
    report = dist.install(project, force=args.force, lvgl=args.lvgl)
    if args.json:
        _print(report, True)
    else:
        print(f"installed component → {report['target']}")
        for step in report["next"]:
            print(f"  next: {step}")
    return EXIT_OK


def cmd_fetch_lvgl(args: argparse.Namespace) -> int:
    from . import dist

    project = _project(args, create=True)
    report = dist.fetch_lvgl(project, args.version)
    if args.json:
        _print(report, True)
    else:
        print(f"LVGL {report['version']} → {report['path']} ({'cached' if report['skipped'] else 'downloaded'})")
    return EXIT_OK


def cmd_init(args: argparse.Namespace) -> int:
    from . import design as design_mod

    project = _project(args, create=True)
    report = design_mod.create(
        project,
        name=args.name,
        width=args.width,
        height=args.height,
        input_mode=args.input,
        language=args.language,
        force=False,
    )
    if args.json:
        _print(report, True)
    else:
        print(f"initialized {project.root}")
        print(f"  {report['spec']}")
        print(f"  {report['brief']}")
    return EXIT_OK


def cmd_design_new(args: argparse.Namespace) -> int:
    project = _project(args, create=True)
    report = design_mod.create(
        project,
        name=args.name,
        width=args.width,
        height=args.height,
        input_mode=args.input,
        language=args.language,
        force=args.force,
    )
    if args.json:
        _print(report, True)
    else:
        print(f"created {report['spec']}")
        print(f"created {report['brief']}")
        print(f"display {args.width}×{args.height}, input {args.input}, stage {report['stage']}")
        for step in report["next"]:
            print(f"  next: {step}")
    return EXIT_OK


def cmd_design_ingest(args: argparse.Namespace) -> int:
    project = _project(args)
    report = design_mod.ingest(project, args.inputs, browser=args.browser)
    if args.json:
        _print(report, True)
    else:
        print(f"ingested {report['added']} new input(s)")
        for item in report["items"]:
            print(f"  - {item['kind']:8s} {item['path'] or ''}  [{item['confidence']}] {item['summary']}")
        if report["suggested_questions"]:
            print("suggested questions:")
            for q in report["suggested_questions"]:
                print(f"  - ({q['severity']}) {q['question']}")
        print(f"next: {report['next']}")
    return EXIT_OK


def cmd_design_build(args: argparse.Namespace) -> int:
    project = _project(args)
    result = proto_mod.build(project, check_only=args.check_only)
    if args.json:
        _print(result, True)
    else:
        print(f"spec  {result['spec_sha256'][:12]}  {result['spec']}")
        if result.get("mode") == "live":
            print(f"live  ui.bin {result['ui_bin_sha256'][:12]}  (deterministic build of the markup; no prototype.html)")
            if result["warnings"]:
                print(f"warnings: {result['warnings']} (run `aiui design check --json` for details)")
        elif args.check_only:
            print("check-only: OK (no file written)")
        else:
            print(f"html  {result['html_sha256'][:12]}  {result['html']}  ({result['bytes']} bytes)")
            if result["warnings"]:
                print(f"warnings: {result['warnings']} (run `aiui design check --json` for details)")
    return EXIT_OK


def cmd_design_serve(args: argparse.Namespace) -> int:
    project = _project(args)
    return serve_project(project, host=args.host, port=args.port, open_browser=not args.no_open)


def cmd_design_shot(args: argparse.Namespace) -> int:
    project = _project(args)
    result = proto_mod.shot_all(project, browser=args.browser)
    if args.json:
        _print(result, True)
    else:
        print(f"shots: {len(result['shots'])} → {result['dir']}")
        for shot in result["shots"]:
            print(f"  - {shot['name']:24s} {shot['file']}  {shot['sha256'][:12]}")
    return EXIT_OK


def cmd_design_preview(args: argparse.Namespace) -> int:
    project = _project(args)
    values: dict[str, Any] = {}
    if args.set:
        for pair in args.set.split(","):
            if ":" in pair:
                k, v = pair.split(":", 1)
                values[k.strip()] = v.strip()
    info = proto_mod.preview(project, screen=args.screen, values=values, browser=args.browser)
    if args.json:
        _print(info, True)
    else:
        print(f"preview: {info['path']}  ({info['width']}×{info['height']}, screen {info['screen']})")
    return EXIT_OK


def cmd_design_check(args: argparse.Namespace) -> int:
    project = _project(args)
    report = proto_mod.check(project, render=args.render, browser=args.browser)
    if args.json:
        _print(report, True)
    else:
        print(f"stage: {report['stage']}")
        for check in report["checks"]:
            print(f"  {'ok  ' if check['pass'] else 'FAIL'} {check['name']}: {check['message'] or 'ok'}")
        if report["issues"]:
            print(f"issues: {len(report['issues'])}")
            for issue in report["issues"][:10]:
                print(f"  {issue['severity']} {issue['code']} {issue['path']}: {issue['message']}")
        print("next:")
        for action in report["next_actions"]:
            print(f"  - {action}")
    return EXIT_OK if report["ok"] else EXIT_CHECK_FAILED


def cmd_design_approve(args: argparse.Namespace) -> int:
    project = _project(args)
    result = proto_mod.approve(
        project,
        by=args.by or "",
        confirmation=args.confirmation or "",
        receipt=args.receipt,
        browser=args.browser,
        render=not args.no_render,
        dry_run=args.dry_run,
    )
    if args.json:
        _print(result, True)
    else:
        if args.dry_run:
            print("dry-run: receipt and gates satisfied; approval would be written")
            print(f"  receipt {result['receipt_sha256'][:12]}  {result['receipt']}")
            print(f"  markup  {result['markup_sha256'][:12]}, ui.bin {result['ui_bin_sha256'][:12]}, build {result['build_sha256'][:12]}")
        else:
            print(f"approved: {result['approval']}")
            print(f"  receipt {result['receipt_sha256'][:12]}  {result['receipt']}")
            print(f"  markup  {result['markup_sha256'][:12]}, ui.bin {result['ui_bin_sha256'][:12]}, build {result['build_sha256'][:12]}, {len(result['shots'])} shot(s)")
            print(f"  next: {result['next']}")
    return EXIT_OK


def cmd_design_reopen(args: argparse.Namespace) -> int:
    project = _project(args)
    result = proto_mod.reopen(project, reason=args.reason)
    if args.json:
        _print(result, True)
    else:
        print(f"reopened: stage {result['stage']}")
    return EXIT_OK


def cmd_extract(args: argparse.Namespace) -> int:
    from . import extract as extract_mod

    project = _project(args)
    report = extract_mod.extract(project)
    if args.json:
        _print(report, True)
    else:
        print(f"extracted contract → {report['contract']}")
        print(f"extracted IR       → {report['ir']}")
        print(f"scenarios          → {report['scenarios']} file(s)")
    return EXIT_OK


def cmd_gen(args: argparse.Namespace) -> int:
    from . import gen as gen_mod

    project = _project(args)
    report = gen_mod.generate(
        project,
        check=args.check,
        force=args.force or args.migrate,
        plan=args.plan,
        adopt=args.adopt,
        new_mode=args.new_mode,
    )
    if args.json:
        _print(report, True)
    else:
        print(f"stage: {report.get('stage', 'extracted')}")
        for line in report.get("summary", []):
            print(f"  {line}")
        if report.get("limitations"):
            print("limitations:")
            for line in report["limitations"]:
                print(f"  - {line}")
        if report.get("next_actions"):
            print("next:")
            for action in report["next_actions"]:
                print(f"  - {action}")
    return EXIT_OK if report.get("ok", True) else EXIT_CHECK_FAILED


def cmd_build(args: argparse.Namespace) -> int:
    from . import build as build_mod

    project = _project(args)
    report = build_mod.build(project, clean=args.clean, sanitize=args.sanitize)
    if args.json:
        _print(report, True)
    else:
        print(f"sim  {report['sim']}")
        for test in report["tests"]:
            print(f"test {test}")
        print(f"compiler {report['compiler']}  lvgl {report['lvgl']}  {report['seconds']}s")
    return EXIT_OK


def cmd_test(args: argparse.Namespace) -> int:
    from . import build as build_mod

    project = _project(args)
    report = build_mod.run_tests(project)
    if args.json:
        _print(report, True)
    else:
        for result in report["results"]:
            print(f"  {'ok  ' if result['ok'] else 'FAIL'} {result['name']}")
            if not result["ok"]:
                print(result["output"])
    return EXIT_OK if report["ok"] else EXIT_CHECK_FAILED


def cmd_verify(args: argparse.Namespace) -> int:
    from . import verify as verify_mod

    project = _project(args)
    report = verify_mod.verify(project, rebuild=not args.no_build, strict=args.strict)
    if args.json:
        _print(report, True)
    else:
        print(f"verify: {'PASS' if report['ok'] else 'FAIL'}  {report['summary']}")
        print(f"report: {report['report_dir']}/report.html")
        for failure in report["failures"]:
            print(f"  FAIL {failure}")
        for screen in report["screens"]:
            pixel = screen.get("pixel") or {}
            structure = screen.get("structure") or {}
            print(
                f"  {screen['name']:20s} {'pass' if screen.get('pass') else 'fail'}"
                f"  diff={pixel.get('diff_ratio', 0) * 100:.2f}%"
                f"  f1={structure.get('f1', 0):.3f}"
            )
    return EXIT_OK if report["ok"] else EXIT_CHECK_FAILED


def cmd_perf(args: argparse.Namespace) -> int:
    from . import build as build_mod
    from middleware.tooling.devpanel.client import SimClient

    project = _project(args)
    build_info = build_mod.build(project) if not (project.root / "build" / "build.json").is_file() else None
    sim = (build_info or {}).get("sim") or str(project.root / "build" / "sim_sdl")
    if not Path(sim).is_file():
        raise AIUIError("E_NOT_BUILT", "simulator is missing", "run `aiui build`", exit_code=1)
    client = SimClient(sim, project.root)
    try:
        client.tick(100)
        perf = client.perf()
        state = client.state()
        tree = client.tree()
    finally:
        client.close()
    report = {"ok": True, "perf": perf, "state": state, "widgets": len(_flatten_widgets(tree))}
    if args.json:
        _print(report, True)
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_OK


def _flatten_widgets(tree: dict) -> list[dict]:
    out = []

    def walk(node: dict) -> None:
        if node.get("name"):
            out.append(node)
        for child in node.get("children") or []:
            walk(child)

    walk(tree)
    return out


def cmd_size(args: argparse.Namespace) -> int:
    from . import build as build_mod

    project = _project(args)
    report = build_mod.size(project)
    if args.json:
        _print(report, True)
    else:
        print(f"flash_proxy={report.get('flash_proxy')}  ram_static_proxy={report.get('ram_static_proxy')}  ({report.get('note')})")
    return EXIT_OK


def cmd_sim(args: argparse.Namespace) -> int:
    import os
    import subprocess

    project = _project(args)
    sim = project.root / "build" / "sim_sdl"
    if not sim.is_file():
        raise AIUIError("E_NOT_BUILT", "simulator is missing", "run `aiui build`", exit_code=1)
    env = dict(os.environ)
    if args.headless:
        env["SDL_VIDEODRIVER"] = "dummy"
    cmd = [str(sim)]
    if args.pipe:
        cmd.append("--pipe")
    return subprocess.call(cmd, cwd=str(project.root), env=env)


def cmd_replay(args: argparse.Namespace) -> int:
    from middleware.tooling.devpanel.client import SimClient

    project = _project(args)
    sim = project.root / "build" / "sim_sdl"
    if not sim.is_file():
        raise AIUIError("E_NOT_BUILT", "simulator is missing", "run `aiui build`", exit_code=1)
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    steps = data.get("steps") if isinstance(data, dict) else data
    if not isinstance(steps, list):
        raise AIUIError("E_ARGS", "scenario JSON must contain a steps array", "")
    client = SimClient(sim, project.root)
    try:
        client.tick(30)
        for step in steps:
            if "cmd" in step: client.cmd(step["cmd"], int(step.get("arg", 0)))
            elif "event" in step: client.event(step["event"], int(step.get("arg", 0)))
            elif "tap" in step: client.tap(step["tap"])
            elif "set" in step: client.set_widget(step["set"], int(step.get("value", 0)))
            elif "state" in step: client.set_state(step["state"], step.get("value", 0))
            elif "screen" in step: client.force_screen(step["screen"])
            client.tick(20)
        state = client.state()
    finally:
        client.close()
    report = {"ok": True, "steps": len(steps), "state": state}
    if args.json:
        _print(report, True)
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return EXIT_OK


def cmd_panel(args: argparse.Namespace) -> int:
    from middleware.tooling.devpanel.server import serve as serve_panel

    project = _project(args)
    print("developer panel only; human acceptance is `aiui acceptance package` + run.sh", flush=True)
    return serve_panel(project.root, args.host, args.port, not args.no_open)


# ---------------------------------------------------------------------- live
def _live_url(args: argparse.Namespace) -> str:
    """Resolve the console URL: --url, then $AIUI_LIVE_URL, then the default port."""
    raw = getattr(args, "url", None) or os.environ.get("AIUI_LIVE_URL") or LIVE_DEFAULT_URL
    url = str(raw).strip().rstrip("/")
    return url or LIVE_DEFAULT_URL


def _live_markup_path(project: Project, markup: str | None) -> Path | None:
    """Resolve the markup source for the real data-driven live session.

    ``--markup`` wins; otherwise the first ``design/app.ui.xml`` or
    ``design/*.ui.xml`` is used.  Legacy HTML projects have no markup and keep
    the stub/devpanel transport.
    """
    if markup:
        return Path(markup).expanduser().resolve()
    for pattern in ("app.ui.xml", "*.ui.xml"):
        candidates = sorted(project.design_dir.glob(pattern))
        if candidates:
            return candidates[0].resolve()
    return None


def _live_scalar(text: Any) -> Any:
    if not isinstance(text, str):
        return text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _live_error(status: int, body: Any) -> AIUIError:
    error = body.get("error") if isinstance(body, dict) else None
    error = error if isinstance(error, dict) else {}
    details = error.get("details")
    return AIUIError(
        str(error.get("code") or "LIVE_INTERNAL"),
        str(error.get("message") or f"live request failed (HTTP {status})"),
        str(error.get("hint") or ""),
        exit_code=EXIT_CHECK_FAILED,
        details=details if isinstance(details, dict) else {},
    )


def _live_http(args: argparse.Namespace, method: str, path: str, payload: Any = None) -> dict[str, Any]:
    """Call the live HTTP API; map transport failures to ``LIVE_NO_SESSION``."""
    import urllib.error
    import urllib.request

    url = _live_url(args)
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"} if data is not None else {}
    request = urllib.request.Request(url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=LIVE_HTTP_TIMEOUT) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise AIUIError("LIVE_INTERNAL", f"live server returned HTTP {exc.code}",
                            "check the server log", exit_code=EXIT_CHECK_FAILED) from None
        raise _live_error(exc.code, body) from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise AIUIError(
            "LIVE_NO_SESSION",
            f"no live session at {url} ({reason})",
            "start `aiui live --project <dir>` first, or pass --url / set AIUI_LIVE_URL",
            exit_code=EXIT_USAGE,
        ) from None
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AIUIError("LIVE_INTERNAL", f"non-JSON response from {url}{path}",
                        "check that the URL points at an aiui live console",
                        exit_code=EXIT_CHECK_FAILED) from None
    if isinstance(body, dict) and body.get("ok") is False:
        raise _live_error(200, body)
    return body


def _emit_live(args: argparse.Namespace, payload: Any, human: Callable[[Any], None] | None) -> int:
    _print(payload, args.json, human)
    return EXIT_OK


def _parse_live_set(raw: str | None) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    for pair in (raw or "").split(","):
        pair = pair.strip()
        if not pair:
            continue
        key, sep, value = pair.partition(":")
        if not sep or not key.strip():
            raise AIUIError("E_ARGS", f"bad --set pair {pair!r}", "use K:V,K:V, e.g. target_c:22")
        overrides[key.strip()] = _live_scalar(value.strip())
    return overrides


def _live_json_arg(raw: str, what: str) -> Any:
    text = raw
    if raw.startswith("@"):
        text = Path(raw[1:]).expanduser().read_text(encoding="utf-8")
    elif Path(raw).expanduser().is_file():
        text = Path(raw).expanduser().read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise AIUIError("E_ARGS", f"{what} is not valid JSON: {exc}", "") from None


def cmd_live_start(args: argparse.Namespace) -> int:
    if args.json:
        return _live_start_json(args)
    if str(COMPONENT_ROOT) not in sys.path:
        sys.path.insert(0, str(COMPONENT_ROOT))

    project = _project(args)
    markup = _live_markup_path(project, args.markup)
    if args.sim in ("real", "auto") and markup is not None:
        from . import live as live_mod

        return live_mod.serve(
            Path(project.root),
            markup_path=markup,
            host=args.host,
            port=args.port,
            allow_remote=args.allow_remote,
            receipt_timeout=args.receipt_timeout,
            trace_files=args.trace,
            open_browser=args.open,
        )

    from middleware.tooling.devpanel.server import serve_live

    return serve_live(
        Path(project.root),
        host=args.host,
        port=args.port,
        sim=args.sim,
        markup_path=markup,
        allow_remote=args.allow_remote,
        open_browser=args.open,
        receipt_timeout=args.receipt_timeout,
    )


def _live_start_json(args: argparse.Namespace) -> int:
    """JSON variant of ``aiui live``: one JSON banner line, then serve (blocks)."""
    from datetime import timedelta

    from . import live_api

    project = _project(args)
    markup = _live_markup_path(project, args.markup)
    live_api.SESSION_TTL = timedelta(minutes=max(1, int(args.receipt_timeout)))
    try:
        if args.sim in ("real", "auto") and markup is not None:
            from . import live as live_mod

            server = live_mod.start_server(
                Path(project.root),
                markup_path=markup,
                host=args.host,
                port=args.port,
                allow_remote=args.allow_remote,
                receipt_timeout=args.receipt_timeout,
                trace_files=args.trace,
            )
        else:
            server = live_api.start(
                Path(project.root),
                markup_path=markup,
                host=args.host,
                port=args.port,
                sim=args.sim,
                allow_remote=args.allow_remote,
            )
    except live_api.LiveError as exc:
        raise AIUIError(exc.code, exc.message, exc.hint, exit_code=EXIT_USAGE,
                        details=exc.details if isinstance(exc.details, dict) else {}) from None
    session = server.session
    # Single-line banner: a background `aiui live --json` job can be parsed from
    # the first line of its log while serving continues on the same stdout.
    print(json.dumps({
        "ok": True,
        "url": server.url + "/",
        "project": str(session.project),
        "markup": session.model.rel_path,
        "sim": type(session.transport).__name__,
        "session": {"id": session.session["id"], "started_at": session.session["started_at"]},
        "pid": os.getpid(),
    }, ensure_ascii=False, separators=(",", ":")), flush=True)
    if args.open:
        import webbrowser

        try:
            webbrowser.open(server.url + "/")
        except Exception:  # noqa: BLE001
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return EXIT_OK


def cmd_live_status(args: argparse.Namespace) -> int:
    status = _live_http(args, "GET", "/api/status")

    def human(o: dict[str, Any]) -> None:
        session = o.get("session") or {}
        reload_info = o.get("reload") or {}
        print(f"live:    {_live_url(args)}")
        print(f"session: {session.get('id')} (started {session.get('started_at')})")
        print(f"project: {o.get('project')}  stage: {o.get('stage')}")
        print(f"spec:    {o.get('spec_sha256')}  ui-bin: {o.get('ui_bin_sha256')}")
        print(f"reload:  ok={reload_info.get('ok')} last_ms={reload_info.get('last_ms')} "
              f"count={reload_info.get('count')}")
        print(f"sim:     {o.get('sim')}")

    return _emit_live(args, status, human)


def cmd_live_send(args: argparse.Namespace) -> int:
    payload = {"kind": args.kind, "name": args.name, "value": _live_scalar(args.value)}
    sent = _live_http(args, "POST", "/api/send", payload)

    def human(o: dict[str, Any]) -> None:
        print(f"sent {payload['kind']} {payload['name']} = {payload['value']!r}")
        print(json.dumps(o.get("state") or {}, ensure_ascii=False, indent=2))

    return _emit_live(args, sent, human)


def cmd_live_shot(args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {"name": args.name}
    if args.screen:
        payload["screen"] = args.screen
    overrides = _parse_live_set(args.set)
    if overrides:
        payload["set"] = overrides
    saved = _live_http(args, "POST", "/api/screenshot", payload)

    def human(o: dict[str, Any]) -> None:
        print(f"shot: {o.get('file')} ({o.get('width')}x{o.get('height')}) sha256={o.get('sha256')}")

    return _emit_live(args, saved, human)


def cmd_live_scenario(args: argparse.Namespace) -> int:
    if args.record:
        payload: dict[str, Any] = {"action": args.record}
        if args.save:
            payload["save"] = args.save
        body = _live_http(args, "POST", "/api/scenario/record", payload)

        def human(o: dict[str, Any]) -> None:
            print(f"recording {payload['action']}: {json.dumps(o, ensure_ascii=False)}")

        return _emit_live(args, body, human)
    payload = {}
    if args.name:
        payload["name"] = args.name
    if args.steps:
        steps = _live_json_arg(args.steps, "--steps")
        if isinstance(steps, dict):
            steps = steps.get("steps")
        if not isinstance(steps, list):
            raise AIUIError("E_ARGS", "--steps must be a JSON array of scenario steps", "")
        payload["steps"] = steps
    if not payload:
        raise AIUIError("E_ARGS", "scenario needs --name or --steps (or --record start|stop)",
                        "e.g. `aiui live scenario --name temp_buttons`")
    body = _live_http(args, "POST", "/api/scenario/run", payload)

    def human(o: dict[str, Any]) -> None:
        print(f"scenario {payload.get('name') or '(inline)'}: pass={o.get('pass')} "
              f"checks={o.get('checks')} failures={o.get('failures')}")

    return _emit_live(args, body, human)


def cmd_live_inspect(args: argparse.Namespace) -> int:
    info = _live_http(args, "POST", "/api/inspect", {"x": args.x, "y": args.y})

    def human(o: dict[str, Any]) -> None:
        source = o.get("source") or {}
        print(f"node {o.get('node')} id={o.get('id')} type={o.get('type')} "
              f"screen={o.get('screen')} rect={o.get('rect')}")
        print(f"source: {source.get('file')}:{source.get('line')}:{source.get('column')}")

    return _emit_live(args, info, human)


def cmd_live_apply(args: argparse.Namespace) -> int:
    raw = args.ops_file or args.ops
    if not raw:
        raise AIUIError("E_ARGS", "apply needs --ops or --ops-file", "pass the structured edit ops")
    data = _live_json_arg(raw, "ops")
    if isinstance(data, dict):
        data = data.get("ops")
    if not isinstance(data, list) or not data:
        raise AIUIError("E_ARGS", "ops must be a non-empty JSON array", "")
    result = _live_http(args, "POST", "/api/spec/apply", {"ops": data})

    def human(o: dict[str, Any]) -> None:
        reload_info = o.get("reload") or {}
        print(f"applied {len(data)} op(s): spec_sha256={o.get('spec_sha256')} "
              f"diagnostics={len(o.get('diagnostics') or [])} "
              f"reload=ok:{reload_info.get('ok')} {reload_info.get('ms')}ms")

    return _emit_live(args, result, human)


LIVE_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "status": cmd_live_status,
    "send": cmd_live_send,
    "shot": cmd_live_shot,
    "scenario": cmd_live_scenario,
    "inspect": cmd_live_inspect,
    "apply": cmd_live_apply,
}


def cmd_live(args: argparse.Namespace) -> int:
    command = getattr(args, "live_command", None)
    if command:
        return LIVE_HANDLERS[command](args)
    return cmd_live_start(args)


def cmd_lint(args: argparse.Namespace) -> int:
    from . import lint as lint_mod

    project = _project(args)
    report = lint_mod.run(project)
    if args.json:
        _print(report, True)
    else:
        print(f"lint: {'ok' if report['ok'] else 'FAIL'} ({report['errors']} error(s), {report['warnings']} warning(s))")
        for issue in report["issues"][:15]:
            print(f"  {issue['severity']} {issue['code']} {issue['path']}: {issue['message']}")
    return EXIT_OK if report["ok"] else EXIT_CHECK_FAILED


def cmd_mcp_manifest(args: argparse.Namespace) -> int:
    from . import mcp_manifest

    _print(mcp_manifest.manifest(), True)
    return EXIT_OK


# --------------------------------------------------------------------- main
HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "version": cmd_version,
    "install": cmd_install,
    "fetch-lvgl": cmd_fetch_lvgl,
    "init": cmd_init,
    "import": cmd_import,
    "acceptance": cmd_acceptance,
    "doctor": cmd_doctor,
    "status": cmd_status,
    "extract": cmd_extract,
    "gen": cmd_gen,
    "lint": cmd_lint,
    "build": cmd_build,
    "test": cmd_test,
    "verify": cmd_verify,
    "perf": cmd_perf,
    "size": cmd_size,
    "sim": cmd_sim,
    "panel": cmd_panel,
    "live": cmd_live,
    "replay": cmd_replay,
    "mcp-manifest": cmd_mcp_manifest,
}

DESIGN_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "new": cmd_design_new,
    "ingest": cmd_design_ingest,
    "build": cmd_design_build,
    "serve": cmd_design_serve,
    "shot": cmd_design_shot,
    "preview": cmd_design_preview,
    "check": cmd_design_check,
    "approve": cmd_design_approve,
    "reopen": cmd_design_reopen,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    debug = bool(getattr(args, "debug", False))
    try:
        if args.command == "design":
            handler = DESIGN_HANDLERS[args.design_command]
        else:
            handler = HANDLERS[args.command]
        return handler(args)
    except AIUIError as exc:
        _emit_error(exc, bool(getattr(args, "json", False)))
        return exc.exit_code
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - agent-facing boundary
        if debug:
            traceback.print_exc()
        else:
            _emit_error(
                AIUIError("E_INTERNAL", f"{type(exc).__name__}: {exc}", "re-run with --debug for a traceback", exit_code=1),
                bool(getattr(args, "json", False)),
            )
        return EXIT_CHECK_FAILED


if __name__ == "__main__":
    sys.exit(main())
