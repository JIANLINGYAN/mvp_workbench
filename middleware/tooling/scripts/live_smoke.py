#!/usr/bin/env python3
"""Headless live acceptance smoke (LIVE-API v1 + receipt gate).

One command that exercises the whole *live* path on a throwaway project built
from ``test_examples/ui-markup/app.ui.xml``:

    aiui live --sim real
      -> 6 scenarios
      -> click-to-inspect (GET /api/tree -> POST /api/inspect)
      -> structured edits (POST /api/spec/apply) + hot reload timing
      -> a rejected edit leaves the markup untouched (atomic write-back)
      -> real LVGL screenshots for every screen
      -> human trace recording
      -> console approval over HTTP (POST /api/approve; the human step)
      -> aiui design approve --receipt  (freeze the receipt, hashes, ledger)
      -> extract / lint / gen --check / design check (projections + gate)

It asserts the receipt/hash chain and the per-edit reload time.  It never
touches ``test_examples/demo-2s`` (frozen legacy HTML fixture) and never edits
generated artifacts by hand; every change goes through the CLI or the API.

Usage::

    python3 middleware/tooling/scripts/live_smoke.py [--keep] [--samples 3]

Requires the real simulator toolchain (gcc + cmake + SDL2 + LVGL 9.5.0; see
``middleware/tooling/scripts/bootstrap.sh``).  The script exits 2 when the
toolchain is missing.  Set ``AIUI_SMOKE_RELOAD_LIMIT_MS`` (default 100) to
relax/tighten the reload budget assertion if the host is loaded.

Prints one line per step and a final JSON summary.  Exit 0 = pass.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import select
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AIUI = ROOT / "middleware" / "bin" / "aiui"
FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"
TOOLS = ROOT / "tools"
SCENARIOS = ("temp_buttons", "slider", "sensor", "nav", "settings_controls", "clamp")
PHRASE = "I reviewed every screen on the live UI and approve"
BRIEF = "# Design brief\n\nLive smoke project generated from test_examples/ui-markup/app.ui.xml.\n"
RELOAD_LIMIT_MS = float(os.environ.get("AIUI_SMOKE_RELOAD_LIMIT_MS", "100") or 100)
START_TIMEOUT_S = 180.0


class SmokeFailure(RuntimeError):
    pass


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check(cond: bool, message: str, **context: object) -> None:
    if not cond:
        extra = f" — {json.dumps(context, ensure_ascii=False, default=str)}" if context else ""
        raise SmokeFailure(message + extra)


def _run(argv: list[str], *, cwd: Path | None = None, timeout: float = 300.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(AIUI), *argv],
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _cli_json(*argv: str, expect_rc: int = 0) -> dict:
    proc = _run(list(argv))
    text = proc.stdout.strip() or proc.stderr.strip()
    try:
        data = json.loads(text) if text else {}
    except json.JSONDecodeError:
        data = None
    if proc.returncode != expect_rc or data is None:
        raise SmokeFailure(
            f"aiui {' '.join(argv)}: rc={proc.returncode} (expected {expect_rc}); "
            f"stdout={proc.stdout.strip()[:1200]!r} stderr={proc.stderr.strip()[:800]!r}"
        )
    return data


def _http(url: str, method: str = "GET", payload: dict | None = None, timeout: float = 30.0) -> tuple[int, dict]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body)
    except urllib.error.HTTPError as exc:  # JSON error bodies carry the code
        body = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(body)
        except json.JSONDecodeError:
            return exc.code, {"ok": False, "error": {"code": "HTTP", "message": body[:300]}}


def _read_banner(proc: subprocess.Popen[str], timeout: float = START_TIMEOUT_S) -> dict:
    """Read the single JSON banner line ``aiui live --json`` prints, then keep serving."""
    assert proc.stdout is not None
    deadline = time.time() + timeout
    while time.time() < deadline:
        ready, _, _ = select.select([proc.stdout], [], [], 0.25)
        if ready:
            line = proc.stdout.readline()
            if not line:
                break
            line = line.strip()
            if line.startswith("{"):
                return json.loads(line)
        if proc.poll() is not None:
            break
    raise SmokeFailure(
        f"aiui live did not print its JSON banner within {timeout:.0f}s "
        f"(rc={proc.poll()}); see the live log above"
    )


def _wait_status(base: str, timeout: float = START_TIMEOUT_S) -> dict:
    deadline = time.time() + timeout
    last: object = None
    while time.time() < deadline:
        try:
            status, body = _http(base + "/api/status", timeout=5.0)
            if status == 200 and body.get("ok"):
                return body
        except (urllib.error.URLError, OSError) as exc:  # server still coming up
            last = exc
        time.sleep(0.2)
    raise SmokeFailure(f"live console did not become ready within {timeout:.0f}s ({last})")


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
            "live smoke needs the real simulator toolchain; missing: "
            + ", ".join(missing)
            + " — run middleware/tooling/scripts/bootstrap.sh (or fetch-lvgl)"
        )
    return None


def _find_widget(tree: dict, name: str) -> dict | None:
    for screen in tree.get("screens") or []:
        for widget in screen.get("widgets") or []:
            if widget.get("name") == name:
                return widget
    return None


def _inspect_button(base: str, widget: dict) -> dict:
    """Hit-test inside a button rect without landing on its label child."""
    x0, y0, w, h = [int(part) for part in widget["rect"]]
    candidates = [
        (x0 + 1, y0 + 1), (x0 + 2, y0 + 2), (x0 + w - 2, y0 + 2),
        (x0 + 2, y0 + h - 2), (x0 + w - 2, y0 + h - 2),
    ]
    last: dict | None = None
    for x, y in candidates:
        rc, hit = _http(base + "/api/inspect", "POST", {"x": x, "y": y})
        _check(rc == 200 and hit.get("ok"), "inspect failed", x=x, y=y, response=hit)
        last = hit
        if hit.get("id") == "btn_plus":
            return hit
    raise SmokeFailure(
        "inspect at the button rect never resolved to btn_plus "
        f"(last hit: {json.dumps({k: (last or {}).get(k) for k in ('id', 'type', 'rect')})})"
    )


def run_smoke(*, keep: bool = False, samples: int = 3) -> dict:
    problem = _toolchain_problem()
    if problem:
        raise SystemExit(problem)

    tmp = Path(tempfile.mkdtemp(prefix="aiui-live-smoke-"))
    root = tmp / "project"
    design = root / "design"
    design.mkdir(parents=True)
    shutil.copy2(FIXTURE, design / "app.ui.xml")
    (design / "brief.md").write_text(BRIEF, encoding="utf-8")
    log_path = tmp / "live.log"
    summary: dict[str, object] = {"project": str(root), "mode": "live", "sim": "real"}
    proc: subprocess.Popen[str] | None = None
    base = ""
    try:
        # -- 1. start the real live session --------------------------------
        env = dict(os.environ)
        lvgl = _find_lvgl()
        if lvgl is not None:
            env["AIUI_LVGL_DIR"] = str(lvgl)
        started = time.perf_counter()
        with log_path.open("w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [str(AIUI), "live", "--project", str(root), "--sim", "real", "--port", "0", "--json"],
                cwd=str(ROOT), stdout=subprocess.PIPE, stderr=log, text=True, env=env,
            )
            banner = _read_banner(proc)
        _check(bool(banner.get("ok")) and bool(banner.get("url")), "live banner malformed", banner=banner)
        base = str(banner["url"]).rstrip("/")
        status = _wait_status(base)
        summary["cold_start_ms"] = int((time.perf_counter() - started) * 1000)
        summary["session"] = (banner.get("session") or {}).get("id")
        print(f"[1/9] live started in {summary['cold_start_ms']} ms: {base}/ session={summary['session']}")
        _check(status.get("stage") == "live", "status.stage != live", stage=status.get("stage"))
        _check(bool((status.get("sim") or {}).get("running")), "real sim is not running", sim=status.get("sim"))
        status_hashes = {k: status.get(k) for k in ("spec_sha256", "ui_bin_sha256", "build_sha256")}
        _check(all(isinstance(v, str) and len(v) == 64 for v in status_hashes.values()),
               "status hashes missing", hashes=status_hashes)

        # -- 2. scenarios (must run before manual interaction) --------------
        scenario_results: dict[str, dict] = {}
        total_checks = 0
        for name in SCENARIOS:
            result = _cli_json("live", "scenario", "--url", base, "--name", name, "--json")
            _check(bool(result.get("pass")), f"scenario {name} failed", result=result)
            scenario_results[name] = {"checks": result.get("checks"), "pass": True}
            total_checks += int(result.get("checks") or 0)
        summary["scenarios"] = scenario_results
        summary["scenario_checks"] = total_checks
        print(f"[2/9] scenarios: {len(SCENARIOS)}/{len(SCENARIOS)} pass ({total_checks} checks)")

        # -- 3. inspect ------------------------------------------------------
        _cli_json("live", "send", "--url", base, "--kind", "cmd", "--name", "GO_HOME", "--json")
        rc, tree = _http(base + "/api/tree")
        _check(rc == 200 and tree.get("ok"), "GET /api/tree failed", response=tree)
        widget = _find_widget(tree, "btn_plus")
        _check(widget is not None, "btn_plus missing from /api/tree", tree=tree)
        hit = _inspect_button(base, widget)  # type: ignore[arg-type]
        _check(hit.get("id") == "btn_plus" and hit.get("type") == "button", "inspect id/type mismatch", hit=hit)
        source = hit.get("source") or {}
        _check(str(source.get("file", "")).endswith("app.ui.xml"), "inspect source.file mismatch", source=source)
        _check(int(source.get("line") or 0) > 0 and int(source.get("column") or 0) > 0,
               "inspect source line/column missing", source=source)
        _check(hit.get("events") == [{"on": "click", "cmd": "TEMP_UP"}], "inspect events mismatch",
               events=hit.get("events"))
        summary["inspect"] = {"id": hit["id"], "line": source["line"], "column": source["column"]}
        print(f"[3/9] inspect btn_plus -> source {source['file']}:{source['line']}:{source['column']}")

        # -- 4. structured edits + hot reload timing -------------------------
        markup = design / "app.ui.xml"
        ops_list = [
            [{"op": "set-attr", "node": "btn_plus", "name": "text", "value": "Add"}],
            [{"op": "set-token", "name": "accent", "kind": "color", "value": "#22cc88"}],
            [{"op": "set-attr", "node": "settings_title", "name": "text", "value": "Preferences"}],
        ]
        reload_ms: list[int] = []
        for index, ops in enumerate(ops_list[: max(1, samples)]):
            result = _cli_json("live", "apply", "--url", base, "--ops", json.dumps(ops), "--json")
            reload_info = result.get("reload") or {}
            _check(bool(result.get("ok")) and bool(reload_info.get("ok")), "apply failed", ops=ops, result=result)
            ms = int(reload_info.get("ms") or 0)
            _check(0 <= ms < RELOAD_LIMIT_MS, f"reload took {ms} ms (budget {RELOAD_LIMIT_MS:.0f} ms)", ops=ops)
            _check(result.get("spec_sha256") == _sha(markup), "apply spec_sha256 != markup file hash",
                   response=result.get("spec_sha256"), file=_sha(markup))
            reload_ms.append(ms)
        _check('text="Add"' in markup.read_text(encoding="utf-8"), "set-attr did not reach the markup")
        _check("#22cc88" in markup.read_text(encoding="utf-8"), "set-token did not reach the markup")
        summary["reload_ms"] = reload_ms
        summary["reload_median_ms"] = statistics.median(reload_ms)
        summary["reload_max_ms"] = max(reload_ms)
        print(f"[4/9] apply x{len(reload_ms)}: reload ms={reload_ms} "
              f"(median {statistics.median(reload_ms)}, budget {RELOAD_LIMIT_MS:.0f})")

        # -- 5. rejected edit is atomic: markup bytes unchanged ---------------
        before_bytes = markup.read_bytes()
        before_sha = _sha_bytes(before_bytes)
        proc_bad = _run([
            "live", "apply", "--url", base, "--json", "--ops",
            json.dumps([
                {"op": "set-attr", "node": "btn_plus", "name": "text", "value": "BROKEN"},
                {"op": "set-token", "name": "accent", "kind": "color", "value": "not-a-color"},
            ]),
        ])
        _check(proc_bad.returncode != 0, "bad edit was unexpectedly accepted", stdout=proc_bad.stdout[:400])
        bad = json.loads(proc_bad.stdout.strip())
        _check((bad.get("error") or {}).get("code") == "LIVE_COMPILE", "bad edit did not fail with LIVE_COMPILE",
               error=bad.get("error"))
        _check(markup.read_bytes() == before_bytes, "failed apply modified the markup (not atomic)")
        _check(_sha(markup) == before_sha, "failed apply changed the markup hash")
        summary["bad_edit"] = {"code": "LIVE_COMPILE", "markup_unchanged": True}
        print("[5/9] bad edit rejected with LIVE_COMPILE; markup unchanged (atomic)")

        # -- 6. real LVGL screenshots for every screen ------------------------
        shot_home = _cli_json("live", "shot", "--url", base, "--name", "home_idle", "--screen", "home", "--json")
        shot_settings = _cli_json(
            "live", "shot", "--url", base, "--name", "settings_idle", "--screen", "settings",
            "--set", "brightness:40,child_lock:false", "--json",
        )
        for shot in (shot_home, shot_settings):
            target = root / str(shot.get("file", ""))
            _check(target.is_file(), "shot file missing", shot=shot)
            _check(_sha(target) == shot.get("sha256"), "shot sha mismatch", shot=shot)
            _check((shot.get("width"), shot.get("height")) == (240, 240), "shot dimensions mismatch", shot=shot)
            _check(target.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "shot is not a PNG", shot=shot)
        summary["shots"] = [shot_home.get("file"), shot_settings.get("file")]
        print(f"[6/9] screenshots: {shot_home.get('file')}, {shot_settings.get('file')}")

        # -- 7. record a human trace + console approval over HTTP -------------
        #  The console approval is the human step; this script only *plays* it
        #  (no CLI/MCP approve entry exists). A real reviewer types the phrase.
        _cli_json("live", "scenario", "--url", base, "--record", "start", "--json")
        _cli_json("live", "send", "--url", base, "--kind", "cmd", "--name", "GO_HOME", "--json")
        _cli_json("live", "send", "--url", base, "--kind", "tap", "--name", "btn_minus", "--json")
        trace = _cli_json(
            "live", "scenario", "--url", base, "--record", "stop",
            "--save", "design/traces/live-smoke.json", "--json",
        )
        trace_path = root / str(trace.get("file", ""))
        _check(trace_path.is_file() and _sha(trace_path) == trace.get("sha256"), "trace hash mismatch", trace=trace)
        rc, coverage = _http(base + "/api/coverage")
        _check(rc == 200 and coverage.get("ok"), "GET /api/coverage failed", response=coverage)
        _check(coverage.get("exercised") == coverage.get("interactive_widgets"),
               "coverage incomplete before approval", coverage=coverage)
        rc, approved = _http(base + "/api/approve", "POST", {"phrase": PHRASE, "reviewer": "human"})
        _check(rc == 200 and approved.get("ok"), "console approval failed", response=approved)
        _check(approved.get("receipt") == "design/approved/receipt.json", "unexpected receipt path",
               response=approved)
        # one receipt per session nonce: a second approval must be rejected
        rc_replay, replay = _http(base + "/api/approve", "POST", {"phrase": "again", "reviewer": "human"})
        _check(rc_replay != 200 and (replay.get("error") or {}).get("code") == "LIVE_APPROVE",
               "second console approval was not rejected", response=replay)
        summary["console_approve"] = {"receipt": approved.get("receipt"), "sha256": approved.get("sha256")}
        print(f"[7/9] trace {trace.get('file')} ({trace.get('steps')} steps); console approval accepted "
              f"(replay rejected)")

        # -- 8. freeze via the receipt gate -----------------------------------
        receipt_path = root / "design" / "approved" / "receipt.json"
        _check(receipt_path.is_file(), "receipt file missing after console approval")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt_sha = _sha(receipt_path)
        _check(receipt_sha == approved.get("sha256"), "receipt sha != console response",
               file=receipt_sha, response=approved.get("sha256"))
        markup_sha = _sha(markup)
        live_bin = root / ".aiui" / "live" / "ui.bin"
        live_sim = root / ".aiui" / "live" / "build" / "aiui_live_sim"
        _check(live_bin.is_file() and live_sim.is_file(), "live sandbox artifacts missing")
        bin_sha, sim_sha = _sha(live_bin), _sha(live_sim)
        _check(receipt["schema"] == "aiui.live_receipt/1", "receipt schema mismatch", schema=receipt["schema"])
        _check(receipt["channel"] == "live-console", "receipt channel mismatch", channel=receipt["channel"])
        _check(receipt["phrase"] == PHRASE and receipt["reviewer"] == "human", "receipt phrase/reviewer mismatch")
        _check(receipt["spec_sha256"] == markup_sha, "receipt.spec_sha256 != sha256(design/app.ui.xml)",
               receipt=receipt["spec_sha256"], actual=markup_sha)
        _check(receipt["ui_bin_sha256"] == bin_sha, "receipt.ui_bin_sha256 != sha256(.aiui/live/ui.bin)",
               receipt=receipt["ui_bin_sha256"], actual=bin_sha)
        _check(receipt["build_sha256"] == sim_sha, "receipt.build_sha256 != sha256(.aiui/live/build/aiui_live_sim)",
               receipt=receipt["build_sha256"], actual=sim_sha)
        _check(receipt["trace"]["sha256"] == _sha(trace_path), "receipt trace hash != trace file")
        _check(receipt["build_sha256"] != _sha_bytes(b"build-pending"), "receipt carries the build-pending placeholder")
        for screen in receipt.get("screens") or []:
            _check(screen.get("reviewed") is True, "receipt screen not reviewed", screen=screen)

        frozen = _cli_json(
            "design", "approve", "--project", str(root),
            "--receipt", "design/approved/receipt.json", "--json",
        )
        _check(bool(frozen.get("ok")) and frozen.get("mode") == "live" and frozen.get("stage") == "approved",
               "design approve --receipt failed", response=frozen)
        _check(frozen.get("receipt_sha256") == receipt_sha, "frozen receipt hash mismatch")
        for name, expected_sha in (
            ("app.ui.xml", markup_sha), ("ui.bin", bin_sha), ("receipt.json", receipt_sha),
        ):
            target = root / "design" / "approved" / name
            _check(target.is_file() and _sha(target) == expected_sha,
                   f"frozen design/approved/{name} hash mismatch")
        approval_doc = json.loads((root / "design" / "approved" / "approval.json").read_text(encoding="utf-8"))
        _check(approval_doc.get("mode") == "live", "approval.json mode != live", mode=approval_doc.get("mode"))
        _check(approval_doc.get("receipt_sha256") == receipt_sha, "approval.json receipt_sha256 mismatch")
        _check(approval_doc.get("build_sha256") == sim_sha, "approval.json build_sha256 mismatch")
        _check(approval_doc.get("spec_sha256") == markup_sha, "approval.json spec_sha256 mismatch")
        ledger = json.loads((root / ".aiui" / "receipt_ledger.json").read_text(encoding="utf-8"))
        entries = ledger.get("receipts") or []
        _check(any(e.get("nonce") == receipt["session"]["nonce"] for e in entries),
               "receipt nonce missing from .aiui/receipt_ledger.json", ledger=ledger)
        summary["approval"] = {
            "receipt_sha256": receipt_sha, "spec_sha256": markup_sha,
            "ui_bin_sha256": bin_sha, "build_sha256": sim_sha,
            "ledger_entries": len(entries),
        }
        print(f"[8/9] design approve --receipt frozen hashes: markup={markup_sha[:12]} "
              f"ui.bin={bin_sha[:12]} build={sim_sha[:12]}")

        # -- 9. projections + gate --------------------------------------------
        extracted = _cli_json("extract", "--project", str(root), "--json")
        _check(bool(extracted.get("ok")) and extracted.get("mode") == "live", "extract failed", response=extracted)
        lint = _cli_json("lint", "--project", str(root), "--json")
        _check(bool(lint.get("ok")), "lint failed after freeze", lint=lint)
        gen_check = _cli_json("gen", "--project", str(root), "--check", "--json")
        _check(bool(gen_check.get("ok")) and gen_check.get("up_to_date") is True,
               "gen --check not up to date", response=gen_check)
        check = _cli_json("design", "check", "--project", str(root), "--json")
        _check(bool(check.get("ok")), "design check failed after freeze", check=check)
        status_after = _wait_status(base)
        for key, field in (("spec_sha256", "spec_sha256"), ("ui_bin_sha256", "ui_bin_sha256"),
                           ("build_sha256", "build_sha256")):
            _check(status_after.get(key) == receipt[field],
                   f"live session {key} != receipt.{field} after freeze",
                   session=status_after.get(key), receipt=receipt[field])
        summary["status_reload"] = {
            "count": (status_after.get("reload") or {}).get("count"),
            "last_ms": (status_after.get("reload") or {}).get("last_ms"),
        }
        summary["gate"] = {
            "extract": "ok", "lint": "ok", "gen_check_up_to_date": True, "design_check": "ok",
        }
        print(f"[9/9] extract/lint/gen --check/design check green; "
              f"status reload count={(summary['status_reload'] or {}).get('count')}")  # type: ignore[union-attr]

        summary["ok"] = True
        return summary
    finally:
        if proc is not None:
            if base:
                try:
                    _http(base + "/api/close", "POST", {}, timeout=5.0)
                except Exception:  # noqa: BLE001 - best effort shutdown
                    pass
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if keep:
            print(f"[keep] project left at {root}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", action="store_true", help="keep the temp project for inspection")
    parser.add_argument("--samples", type=int, default=3, help="number of edit/reload samples (default 3)")
    parser.add_argument("--json", action="store_true", help="print only the final JSON summary")
    args = parser.parse_args(argv)
    try:
        summary = run_smoke(keep=args.keep, samples=max(1, args.samples))
    except SmokeFailure as exc:
        print(f"LIVE SMOKE FAILED: {exc}", file=sys.stderr)
        return 1
    except SystemExit as exc:
        print(f"LIVE SMOKE SKIPPED: {exc}", file=sys.stderr)
        return 2
    print("LIVE SMOKE PASSED")
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
