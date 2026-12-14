"""Human receipt gate, build consistency and static completeness audit tests.

Everything runs on temporary projects (never on ``test_examples/demo-2s``).
The live console is E's real ``live_api.LiveSession`` backed by the in-process
stub transport plus D's real ``hash_provider`` (markup -> ui.bin hash + the
sandbox simulator binary hash); a tiny fake simulator binary lives in
``.aiui/live/build/aiui_live_sim`` so the build-hash chain is exercised without
compiling the C simulator.

What this pins (workstream I):

  * ``design approve --confirmation ...`` alone is rejected (E_GATE /
    GATE_RECEIPT); only a console-issued receipt can freeze an approval;
  * MCP has no approve tool (only ``aiui_design_request_approval``);
  * a valid receipt freezes ``design/approved/{app.ui.xml, ui.bin, receipt.json}``
    + ``approval.json`` (receipt/build/coverage hashes) and ``gen``/``extract``/
    ``lint`` work in live mode without any legacy prototype.html;
  * stale receipts, build mismatches, tampered approved artifacts, forged or
    replayed receipts, missing coverage and agent-confirmed waivers fail with
    explicit GATE_RECEIPT / GATE_ARTIFACT_FORGED codes;
  * waived coverage is accepted by the human receipt + audit (warning only);
  * the static completeness audit (coverage, unbound subject, producer/consumer,
    placeholder text, rules_js) is an error in lint/check/approve;
  * legacy HTML approvals keep the old hash checks but also enforce the
    deterministic build(spec) and shots-index html hash, and carry an explicit
    GATE_LEGACY warning.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for candidate in (ROOT / "middleware" / "generator", ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from aiui import cli  # noqa: E402
from aiui import design as design_mod  # noqa: E402
from aiui import extract as extract_mod  # noqa: E402
from aiui import gen as gen_mod  # noqa: E402
from aiui import lint as lint_mod  # noqa: E402
from aiui import live  # noqa: E402
from aiui import live_api  # noqa: E402
from aiui import mcp_manifest  # noqa: E402
from aiui import proto as proto_mod  # noqa: E402
from aiui import receipt as receipt_mod  # noqa: E402
from aiui import ui_bin, ui_markup, version_string  # noqa: E402
from aiui import workflow as wfmod  # noqa: E402
from aiui.errors import AIUIError  # noqa: E402
from aiui.paths import Project  # noqa: E402

MARKUP_FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"
AIUI = ROOT / "middleware" / "bin" / "aiui"
TOOLCHAIN = os.environ.get("AIUI_TEST_TOOLCHAIN") == "1"
HAVE_TOOLCHAIN = (
    TOOLCHAIN
    and (ROOT / "tools" / "opt" / "lvgl-9.5.0" / "lvgl.h").is_file()
    and (ROOT / "tools" / "bin" / "gcc").is_file()
    and (ROOT / "tools" / "bin" / "cmake").is_file()
)
SCENARIOS = ("temp_buttons", "slider", "sensor", "nav", "settings_controls", "clamp")
SIM_BYTES_V1 = b"gate-test-sim-v1"
PHRASE = "I reviewed every screen on the live UI and approve"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    return _sha(path.read_bytes())


def _now() -> str:
    return receipt_mod.now_iso()


class GateBase(unittest.TestCase):
    """Temp-project + in-process CLI helpers."""

    # -- CLI -------------------------------------------------------------
    def run_cli(self, *argv: str) -> tuple[int, dict | None, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = cli.main(list(argv))
        out = stdout.getvalue()
        data: dict | None = None
        if out.strip():
            try:
                data = json.loads(out)
            except json.JSONDecodeError:
                data = None
        return rc, data, out + stderr.getvalue()

    def cli_json(self, *argv: str, expect_rc: int = 0) -> dict:
        rc, data, raw = self.run_cli(*argv)
        self.assertEqual(rc, expect_rc, raw)
        self.assertIsNotNone(data, f"no JSON output: {raw!r}")
        return data  # type: ignore[return-value]

    def cli_error(self, *argv: str, code: str | None = None) -> dict:
        rc, data, raw = self.run_cli(*argv)
        self.assertNotEqual(rc, 0, raw)
        self.assertIsNotNone(data, f"no JSON error output: {raw!r}")
        assert data is not None
        self.assertFalse(data.get("ok"), data)
        error = data["error"]
        self.assertTrue(error.get("message"), data)
        if code is not None:
            self.assertEqual(error["code"], code, data)
        return data

    # -- projects --------------------------------------------------------
    def make_live_project(self, markup_text: str | None = None) -> Path:
        tmp = Path(tempfile.mkdtemp(prefix="aiui-gate-live-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        root = tmp / "project"
        (root / "design").mkdir(parents=True)
        text = MARKUP_FIXTURE.read_text(encoding="utf-8") if markup_text is None else markup_text
        (root / "design" / "app.ui.xml").write_text(text, encoding="utf-8")
        (root / "design" / "brief.md").write_text("# Design brief\n\nGate test project.\n", encoding="utf-8")
        sim = root / ".aiui" / "live" / "build" / live.SIM_TARGET
        sim.parent.mkdir(parents=True)
        sim.write_bytes(SIM_BYTES_V1)
        return root

    def make_legacy_project(self, *, mutate_spec=None) -> Path:
        """A synthesized pre-receipt HTML approval on a temp project.

        No new legacy approval can be created through the CLI (approve always
        requires a receipt); this mirrors what an old project looks like on
        disk.  Nothing here copies or touches the demo fixture.
        """
        tmp = Path(tempfile.mkdtemp(prefix="aiui-gate-legacy-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        root = tmp / "project"
        root.mkdir()
        project = Project.at(root)
        design_mod.create(project, name="Legacy", width=240, height=240, input_mode="touch")
        spec = project.load_spec()
        if mutate_spec is not None:
            mutate_spec(spec)
            project.spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        built = proto_mod.build(project)
        spec_hash = built["spec_sha256"]
        html_hash = built["html_sha256"]

        shot_bytes = b"\x89PNG\r\n\x1a\nlegacy-fake-shot-bytes"
        shots_dir = root / "design" / "shots"
        shots_dir.mkdir(parents=True, exist_ok=True)
        (shots_dir / "main_idle.png").write_bytes(shot_bytes)
        shot_sha = _sha(shot_bytes)
        index = {
            "spec_sha256": spec_hash,
            "html_sha256": html_hash,
            "width": 240,
            "height": 240,
            "shots": [
                {"name": "main_idle", "screen": "main", "set": {}, "file": "main_idle.png",
                 "sha256": shot_sha, "width": 240, "height": 240, "bytes": len(shot_bytes)},
            ],
        }
        (shots_dir / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
        approved = root / "design" / "approved"
        approved.mkdir(parents=True, exist_ok=True)
        shutil.copy2(project.spec_path, approved / "prototype.spec.json")
        shutil.copy2(project.html_path, approved / "prototype.html")
        approval = {
            "version": 1,
            "component_version": version_string(),
            "spec_sha256": spec_hash,
            "html_sha256": html_hash,
            "shots": {"main_idle": shot_sha},
            "approved_by": "legacy user",
            "confirmation": "legacy sign-off before receipts existed",
            "created_at": wfmod.now_iso(),
            "warnings": [],
        }
        (approved / "approval.json").write_text(json.dumps(approval, indent=2) + "\n", encoding="utf-8")
        data = wfmod.load(project)
        data["stage"] = "approved"
        data["gates"].update({"brief": True, "spec_valid": True, "shots": True, "scenarios": True, "user_approved": True})
        data["hashes"].update({"spec": spec_hash, "html": html_hash, "approved_spec": spec_hash, "approved_html": html_hash})
        wfmod.save(project, data)
        return root

    # -- live console (E's session + D's hash provider) -------------------
    def open_session(self, root: Path) -> live_api.LiveSession:
        session = live_api.LiveSession(root, hash_provider=live.hash_provider(root))
        self.addCleanup(session.close)
        return session

    def console_approve(
        self,
        session: live_api.LiveSession,
        *,
        scenarios: bool = True,
        screenshots: bool = True,
        trace: bool = True,
        phrase: str = PHRASE,
        waivers: list[dict] | None = None,
        trace_file: str = "design/traces/gate.json",
        tap: str = "btn_plus",
    ) -> dict:
        if scenarios:
            for name in SCENARIOS:
                result = session.scenario_run(name)
                self.assertTrue(result["pass"], result)
        if screenshots:
            for name, screen in (("home_idle", "home"), ("settings_idle", "settings")):
                session.screenshot(name, screen, reviewed=True)
        if trace:
            session.scenario_record("start")
            session.send("tap", tap)
            session.scenario_record("stop", trace_file)
        body: dict = {"phrase": phrase, "reviewer": "human"}
        if waivers is not None:
            body["waivers"] = waivers
        return session.approve(body)

    def console_waivers(self, session: live_api.LiveSession) -> list[dict]:
        coverage = session.coverage()
        return [
            {"kind": item["kind"], "id": item["id"],
             "reason": "human reviewed this item visually in the console"}
            for item in coverage["items"] if not item["exercised"]
        ]

    # -- shorthand commands ----------------------------------------------
    def check(self, root: Path, expect_rc: int = 0) -> dict:
        return self.cli_json("design", "check", "--project", str(root), "--json", expect_rc=expect_rc)

    def approve(self, root: Path, *, receipt: str = "design/approved/receipt.json", extra: tuple[str, ...] = (), expect_rc: int = 0) -> dict:
        return self.cli_json(
            "design", "approve", "--project", str(root), "--receipt", receipt, *extra, "--json",
            expect_rc=expect_rc,
        )

    def approve_error(self, root: Path, *, receipt: str = "design/approved/receipt.json", extra: tuple[str, ...] = (), code: str | None = None) -> dict:
        return self.cli_error(
            "design", "approve", "--project", str(root), "--receipt", receipt, *extra, "--json", code=code,
        )

    def lint(self, root: Path, expect_rc: int = 0) -> dict:
        return self.cli_json("lint", "--project", str(root), "--json", expect_rc=expect_rc)

    def gen(self, root: Path, *extra: str, expect_rc: int = 0) -> dict:
        return self.cli_json("gen", "--project", str(root), *extra, "--json", expect_rc=expect_rc)

    def extract(self, root: Path, *, expect_rc: int = 0) -> dict:
        return self.cli_json("extract", "--project", str(root), "--json", expect_rc=expect_rc)

    @staticmethod
    def codes(issues: list[dict]) -> set[str]:
        return {str(i.get("code")) for i in issues}

    @staticmethod
    def checks(report: dict) -> dict[str, dict]:
        return {c["name"]: c for c in report["checks"]}


class TestApproveRequiresReceipt(GateBase):
    def test_confirmation_alone_is_rejected_and_writes_nothing(self) -> None:
        root = self.make_live_project()
        data = self.cli_error(
            "design", "approve", "--project", str(root), "--by", "agent",
            "--confirmation", "the user said yes, trust me", "--json", code="E_GATE",
        )
        error = data["error"]
        self.assertIn("receipt", error["message"].lower())
        self.assertEqual(error["details"]["gate"], "GATE_RECEIPT")
        self.assertIn("--receipt", error["hint"])
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())
        self.assertFalse((root / "design" / "approved" / "receipt.json").exists())

        # The programmatic API rejects it too (no agent-side shortcut).
        with self.assertRaises(AIUIError) as ctx:
            proto_mod.approve(Project.at(root), by="agent", confirmation="user said yes")
        self.assertEqual(ctx.exception.code, "E_GATE")
        self.assertEqual(ctx.exception.details.get("gate"), "GATE_RECEIPT")
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())

    def test_confirmation_without_by_still_requires_receipt(self) -> None:
        root = self.make_live_project()
        data = self.cli_error(
            "design", "approve", "--project", str(root),
            "--confirmation", "user approved", "--json", code="E_GATE",
        )
        self.assertIn("receipt", data["error"]["message"].lower())

    def test_missing_receipt_file_is_explicit(self) -> None:
        root = self.make_live_project()
        data = self.approve_error(root, receipt="design/approved/receipt.json", code="GATE_RECEIPT")
        self.assertIn("receipt not found", data["error"]["message"])
        self.assertIn("console", data["error"]["hint"].lower())

    def test_no_markup_project_cannot_use_receipt_approval(self) -> None:
        root = self.make_legacy_project()
        data = self.approve_error(root, receipt="design/approved/receipt.json", code="GATE_RECEIPT")
        self.assertIn("markup", data["error"]["message"].lower())

    def test_mcp_has_no_approve_tool(self) -> None:
        names = {tool["name"] for tool in mcp_manifest.manifest()["tools"]}
        self.assertNotIn("aiui_design_approve", names)
        self.assertIn("aiui_design_request_approval", names)
        # The only approval help an agent gets is the console URL tool.
        approval_help = sorted(n for n in names if "approv" in n)
        self.assertEqual(approval_help, ["aiui_design_request_approval"])


class TestLiveReceiptGate(GateBase):
    def test_check_before_and_after_console_approval(self) -> None:
        root = self.make_live_project()
        session = self.open_session(root)

        before = self.check(root, expect_rc=1)
        self.assertEqual(before["mode"], "live")
        self.assertEqual(before["stage"], "live")
        checks = self.checks(before)
        self.assertFalse(checks["receipt"]["pass"])
        self.assertFalse(checks["user_approved"]["pass"])
        self.assertTrue(checks["markup"]["pass"])
        self.assertTrue(checks["audit"]["pass"])
        # next_actions are live-first: start aiui live, human approves, then freeze.
        actions = "\n".join(before["next_actions"])
        self.assertIn("aiui live", actions)
        self.assertIn("design approve --receipt", actions)
        self.assertNotIn("--confirmation", actions)

        console = self.console_approve(session)
        self.assertTrue(console["ok"])
        receipt_path = root / console["receipt"]
        self.assertEqual(console["receipt"], "design/approved/receipt.json")
        self.assertEqual(_sha_file(receipt_path), console["sha256"])

        after_console = self.check(root, expect_rc=1)
        checks = self.checks(after_console)
        self.assertTrue(checks["receipt"]["pass"], checks["receipt"])
        self.assertFalse(checks["user_approved"]["pass"])
        self.assertIn("design approve --receipt", "\n".join(after_console["next_actions"]))
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())

    def test_approve_freezes_live_artifacts_and_live_gen_works(self) -> None:
        root = self.make_live_project()
        session = self.open_session(root)
        console = self.console_approve(session)
        receipt_bytes = (root / console["receipt"]).read_bytes()

        # --dry-run validates without writing or consuming the session nonce.
        dry = self.approve(root, extra=("--dry-run",))
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["receipt_sha256"], _sha(receipt_bytes))
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())
        self.assertFalse((root / "design" / "approved" / "app.ui.xml").exists())
        self.assertFalse((root / "design" / "approved" / "ui.bin").exists())
        self.assertFalse((root / ".aiui" / "receipt_ledger.json").exists())
        self.assertEqual(set(dry["would_write"]) >= {
            "design/approved/app.ui.xml", "design/approved/ui.bin",
            "design/approved/receipt.json", "design/approved/approval.json",
            ".aiui/receipt_ledger.json",
        }, True)

        approved = self.approve(root)
        self.assertEqual(approved["mode"], "live")
        self.assertEqual(approved["stage"], "approved")
        self.assertEqual(approved["receipt_sha256"], _sha(receipt_bytes))
        self.assertIsNone(approved["html_sha256"])

        # Frozen artifacts exactly match the receipt + deterministic build.
        markup_bytes = (root / "design" / "app.ui.xml").read_bytes()
        compiled_ir, diags = ui_markup.compile_markup(
            markup_bytes.decode("utf-8"), source_name="design/app.ui.xml",
        )
        self.assertFalse([d for d in diags if d.severity == "error"])
        deterministic_blob = ui_bin.serialize(compiled_ir)
        self.assertEqual(approved["markup_sha256"], _sha(markup_bytes))
        self.assertEqual(approved["ui_bin_sha256"], _sha(deterministic_blob))
        self.assertEqual(approved["build_sha256"], _sha(SIM_BYTES_V1))
        self.assertEqual((root / "design" / "approved" / "app.ui.xml").read_bytes(), markup_bytes)
        self.assertEqual((root / "design" / "approved" / "ui.bin").read_bytes(), deterministic_blob)
        self.assertEqual((root / "design" / "approved" / "receipt.json").read_bytes(), receipt_bytes)

        approval = json.loads((root / "design" / "approved" / "approval.json").read_text(encoding="utf-8"))
        self.assertEqual(approval["mode"], "live")
        self.assertEqual(approval["receipt_sha256"], _sha(receipt_bytes))
        self.assertEqual(approval["markup_sha256"], approved["markup_sha256"])
        self.assertEqual(approval["ui_bin_sha256"], approved["ui_bin_sha256"])
        self.assertEqual(approval["build_sha256"], _sha(SIM_BYTES_V1))
        self.assertEqual(approval["coverage"]["interactive_widgets"], 7)
        self.assertEqual(approval["coverage"]["exercised"], 7)
        self.assertEqual(approval["coverage"]["commands"], 4)
        self.assertEqual(approval["coverage"]["events"], 4)
        self.assertEqual(approval["coverage"]["scenarios"], 6)
        entry = json.loads((root / ".aiui" / "receipt_ledger.json").read_text(encoding="utf-8"))["receipts"][0]
        self.assertEqual(entry["nonce"], json.loads(receipt_bytes)["session"]["nonce"])
        self.assertEqual(entry["receipt_sha256"], _sha(receipt_bytes))

        # Gate report is fully green with no legacy prototype.html anywhere.
        report = self.check(root)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["stage"], "approved")
        self.assertTrue(all(c["pass"] for c in report["checks"]))
        self.assertEqual(report["warnings"], [])

        # Live gen: package contract/IR/ui.bin; no HTML required; next is explicit.
        generated = self.gen(root)
        self.assertTrue(generated["ok"])
        self.assertEqual(generated["mode"], "live")
        self.assertEqual(generated["stage"], "extracted")
        self.assertIn("firmware codegen pending", generated["next"])
        self.assertEqual((root / "ui" / "ui.bin").read_bytes(), deterministic_blob)
        self.assertTrue((root / "contract" / "contract.json").is_file())
        self.assertTrue((root / "ui" / "ui.ir.json").is_file())
        self.assertFalse((root / "design" / "prototype.html").exists())
        self.assertFalse((root / "design" / "approved" / "prototype.html").exists())

        checked = self.gen(root, "--check")
        self.assertTrue(checked["ok"], checked)
        self.assertTrue(checked["up_to_date"])
        self.assertEqual(checked["mode"], "live")

        linted = self.lint(root)
        self.assertTrue(linted["ok"], linted)
        self.assertEqual(linted["mode"], "live")
        self.assertEqual(linted["errors"], 0)

        extracted = self.extract(root)
        self.assertTrue(extracted["ok"])
        self.assertEqual(extracted["mode"], "live")
        self.assertIn("firmware codegen pending", extracted["next"])

        self.assertTrue(self.check(root)["ok"])

    def test_live_approval_requires_brief(self) -> None:
        root = self.make_live_project()
        (root / "design" / "brief.md").unlink()
        session = self.open_session(root)
        self.console_approve(session)
        data = self.approve_error(root, code="E_GATE")
        self.assertIn("brief", data["error"]["message"].lower())
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())

    def test_receipt_expiry_and_frozen_durability(self) -> None:
        now = datetime.now().astimezone().replace(microsecond=0)

        def rewrite(root: Path, *, started, approved, stopped) -> dict:
            receipt_path = root / "design" / "approved" / "receipt.json"
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            trace_path = root / receipt["trace"]["file"]
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
            receipt["session"]["started_at"] = started.isoformat()
            receipt["session"]["approved_at"] = approved.isoformat()
            receipt["created_at"] = approved.isoformat()
            trace["started_at"] = started.isoformat()
            trace["stopped_at"] = stopped.isoformat()
            trace_path.write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
            receipt["trace"]["sha256"] = _sha_file(trace_path)
            receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
            return receipt

        # 1. Session ran longer than the receipt timeout (100 min > 30 min).
        root = self.make_live_project()
        session = self.open_session(root)
        self.console_approve(session)
        rewrite(root, started=now - timedelta(hours=2), approved=now - timedelta(minutes=20),
                stopped=now - timedelta(minutes=25))
        data = self.approve_error(root, code="GATE_RECEIPT")
        self.assertIn("expired", data["error"]["message"].lower())
        self.assertIn("session", data["error"]["message"].lower())
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())

        # 2. Receipt approved too long ago (1 min session, approved 2h ago).
        root2 = self.make_live_project()
        session2 = self.open_session(root2)
        self.console_approve(session2)
        base = now - timedelta(hours=2)
        rewrite(root2, started=base, approved=base + timedelta(minutes=1),
                stopped=base + timedelta(seconds=30))
        data = self.approve_error(root2, code="GATE_RECEIPT")
        self.assertIn("stale", data["error"]["message"].lower())
        self.assertFalse((root2 / "design" / "approved" / "approval.json").exists())

        # 3. Once frozen, the approval is durable: only freshness-at-freeze is
        #    time-limited; `verify` accepts the old receipt, `check` asks for a
        #    new receipt if it was never frozen.
        root3 = self.make_live_project()
        session3 = self.open_session(root3)
        self.console_approve(session3)
        self.approve(root3)
        project = Project.at(root3)
        receipt_path = root3 / "design" / "approved" / "receipt.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        digest = _sha_file(receipt_path)
        later = now + timedelta(hours=3)
        self.assertEqual(
            receipt_mod.gate_problems(project, receipt, receipt_sha256=digest, mode="verify", now=later),
            [],
        )
        problems = receipt_mod.gate_problems(project, receipt, receipt_sha256=digest, mode="approve", now=later)
        self.assertTrue(any("stale" in p["message"].lower() for p in problems), problems)
        # The frozen project still passes check/extract after the timeout.
        self.assertTrue(self.check(root3)["ok"])
        self.assertTrue(self.extract(root3)["ok"])

    def test_receipt_from_other_path_is_copied_into_approved(self) -> None:
        root = self.make_live_project()
        session = self.open_session(root)
        self.console_approve(session)
        source = root / "design" / "traces" / "handoff-receipt.json"
        raw = (root / "design" / "approved" / "receipt.json").read_bytes()
        source.write_bytes(raw)
        (root / "design" / "approved" / "receipt.json").unlink()
        data = self.approve(root, receipt="design/traces/handoff-receipt.json")
        self.assertEqual(data["receipt_sha256"], _sha(raw))
        self.assertEqual((root / "design" / "approved" / "receipt.json").read_bytes(), raw)
        self.assertTrue(self.check(root)["ok"])

    def test_replayed_receipt_is_rejected(self) -> None:
        root = self.make_live_project()
        session = self.open_session(root)
        self.console_approve(session)
        self.approve(root)

        # Same receipt again: the nonce is single-use (it is in the ledger).
        data = self.approve_error(root, code="GATE_RECEIPT")
        self.assertIn("nonce", data["error"]["message"].lower())
        self.assertIn("single-use", data["error"]["message"].lower())

        # Reopen revokes the approval; replaying the saved receipt is still refused.
        saved = (root / "design" / "approved" / "receipt.json").read_bytes()
        reopened = self.cli_json("design", "reopen", "--project", str(root), "--reason", "test replay", "--json")
        self.assertEqual(reopened["stage"], "live")
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())
        self.assertFalse((root / "design" / "approved" / "receipt.json").exists())
        replay_path = root / "design" / "traces" / "replayed.json"
        replay_path.write_bytes(saved)
        data = self.approve_error(root, receipt="design/traces/replayed.json", code="GATE_RECEIPT")
        self.assertIn("nonce", data["error"]["message"].lower())
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())

    def test_stale_receipt_is_rejected(self) -> None:
        root = self.make_live_project()
        session = self.open_session(root)
        self.console_approve(session)
        self.approve(root)
        saved = (root / "design" / "approved" / "receipt.json").read_bytes()

        # Working design changed after approval: the gate says GATE_STALE.
        markup = root / "design" / "app.ui.xml"
        markup.write_text(markup.read_text(encoding="utf-8").replace('text="Settings"', 'text="Settings!"'), encoding="utf-8")
        report = self.check(root, expect_rc=1)
        checks = self.checks(report)
        self.assertFalse(checks["user_approved"]["pass"])
        self.assertEqual(report["approval_error"]["code"], "GATE_STALE")
        for cmd in (("gen", "--project", str(root), "--json"), ("extract", "--project", str(root), "--json")):
            data = self.cli_error(*cmd, code="GATE_STALE")
            self.assertIn("changed after approval", data["error"]["message"])
            self.assertIn("--receipt", data["error"]["hint"])
        linted = self.lint(root, expect_rc=1)
        self.assertIn("GATE_STALE", self.codes(linted["issues"]))

        # Fresh project: console approved, then the markup changes BEFORE freeze.
        root2 = self.make_live_project()
        session2 = self.open_session(root2)
        self.console_approve(session2)
        markup2 = root2 / "design" / "app.ui.xml"
        markup2.write_text(markup2.read_text(encoding="utf-8").replace('text="Settings"', 'text="Settings!"'), encoding="utf-8")
        data = self.approve_error(root2, code="GATE_RECEIPT")
        error = data["error"]
        self.assertIn("stale", error["message"].lower())
        codes = {p["code"] for p in error["details"]["problems"]}
        self.assertIn("GATE_RECEIPT", codes)
        self.assertFalse((root2 / "design" / "approved" / "approval.json").exists())
        self.assertFalse((root2 / ".aiui" / "receipt_ledger.json").exists())

    def test_build_mismatch_is_rejected(self) -> None:
        root = self.make_live_project()
        session = self.open_session(root)
        self.console_approve(session)
        sim = root / ".aiui" / "live" / "build" / live.SIM_TARGET

        sim.write_bytes(b"tampered-sim-v2")
        data = self.approve_error(root, code="GATE_ARTIFACT_FORGED")
        self.assertIn("build", data["error"]["message"].lower())
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())

        sim.write_bytes(SIM_BYTES_V1)
        self.approve(root)
        self.assertTrue(self.check(root)["ok"])

        # The reviewed build changed after approval: gate/check/lint/gen all refuse.
        sim.write_bytes(b"tampered-sim-v3")
        report = self.check(root, expect_rc=1)
        self.assertEqual(report["approval_error"]["code"], "GATE_ARTIFACT_FORGED")
        self.assertFalse(self.checks(report)["user_approved"]["pass"])
        linted = self.lint(root, expect_rc=1)
        self.assertIn("GATE_ARTIFACT_FORGED", self.codes(linted["issues"]))
        self.cli_error("gen", "--project", str(root), "--check", "--json", code="GATE_ARTIFACT_FORGED")
        self.cli_error("extract", "--project", str(root), "--json", code="GATE_ARTIFACT_FORGED")

        sim.write_bytes(SIM_BYTES_V1)
        self.assertTrue(self.check(root)["ok"])

    def test_tampered_receipt_and_approved_artifacts_are_rejected(self) -> None:
        root = self.make_live_project()
        session = self.open_session(root)
        self.console_approve(session)
        self.approve(root)
        receipt_path = root / "design" / "approved" / "receipt.json"
        good_receipt = receipt_path.read_bytes()

        # 1. Tamper the receipt's build hash: it no longer matches the build.
        bad = json.loads(good_receipt)
        bad["build_sha256"] = _sha(b"not-the-sim")
        receipt_path.write_text(json.dumps(bad, indent=2) + "\n", encoding="utf-8")
        report = self.check(root, expect_rc=1)
        self.assertEqual(report["approval_error"]["code"], "GATE_RECEIPT")
        self.assertIn("receipt_sha256", report["approval_error"]["message"])
        self.cli_error("gen", "--project", str(root), "--check", "--json", code="GATE_RECEIPT")
        receipt_path.write_bytes(good_receipt)

        # 2. Hand-forged approved ui.bin: not the deterministic build of the markup.
        ui_bin_path = root / "design" / "approved" / "ui.bin"
        good_bin = ui_bin_path.read_bytes()
        ui_bin_path.write_bytes(b"hand-written-ui-bin")
        report = self.check(root, expect_rc=1)
        self.assertEqual(report["approval_error"]["code"], "GATE_ARTIFACT_FORGED")
        self.assertIn("ui.bin", report["approval_error"]["message"])
        gen_err = self.cli_error("gen", "--project", str(root), "--check", "--json", code="GATE_ARTIFACT_FORGED")
        self.assertIn("ui.bin", gen_err["error"]["message"])
        linted = self.lint(root, expect_rc=1)
        self.assertIn("GATE_ARTIFACT_FORGED", self.codes(linted["issues"]))
        ui_bin_path.write_bytes(good_bin)

        # 3. Hand-forged approved markup: not the markup the receipt covers.
        markup_path = root / "design" / "approved" / "app.ui.xml"
        good_markup = markup_path.read_bytes()
        markup_path.write_bytes(good_markup + b"\n<!-- forged -->\n")
        report = self.check(root, expect_rc=1)
        self.assertEqual(report["approval_error"]["code"], "GATE_ARTIFACT_FORGED")
        self.assertIn("app.ui.xml", report["approval_error"]["message"])
        markup_path.write_bytes(good_markup)

        # 4. approval.json edited to claim another build hash: rejected.
        approval_path = root / "design" / "approved" / "approval.json"
        good_approval = approval_path.read_text(encoding="utf-8")
        approval = json.loads(good_approval)
        approval["build_sha256"] = _sha(b"forged-build")
        approval_path.write_text(json.dumps(approval, indent=2) + "\n", encoding="utf-8")
        report = self.check(root, expect_rc=1)
        self.assertFalse(self.checks(report)["user_approved"]["pass"])
        self.assertIn(report["approval_error"]["code"], ("GATE_ARTIFACT_FORGED", "GATE_RECEIPT"))
        approval_path.write_text(good_approval, encoding="utf-8")
        self.assertTrue(self.check(root)["ok"])

    def test_forged_and_fabricated_receipts_are_rejected(self) -> None:
        root = self.make_live_project()
        session = self.open_session(root)
        self.console_approve(session)
        project = Project.at(root)
        compiled = receipt_mod.compile_live(project)
        valid = json.loads((root / "design" / "approved" / "receipt.json").read_text(encoding="utf-8"))
        now = _now()
        fake_dir = Path(tempfile.mkdtemp(prefix="aiui-gate-fake-"))
        self.addCleanup(shutil.rmtree, fake_dir, True)

        # A. Fabricated from scratch: right hashes, invented evidence, fresh nonce.
        fabricated = {
            "schema": receipt_mod.RECEIPT_SCHEMA,
            "spec_sha256": compiled["markup_sha256"],
            "ui_bin_sha256": compiled["ui_bin_sha256"],
            "build_sha256": _sha(SIM_BYTES_V1),
            "markup_version": 1,
            "lvgl_version": "9.5.0",
            "screens": [
                {"id": "home", "shot_sha256": "0" * 64, "reviewed": True, "file": "design/shots/home_idle.png"},
                {"id": "settings", "shot_sha256": "1" * 64, "reviewed": True, "file": "design/shots/settings_idle.png"},
            ],
            "coverage": {"interactive_widgets": 7, "exercised": 7, "commands": 4, "events": 4,
                         "scenarios": 6, "waivers": []},
            "trace": {"file": "design/traces/gate.json", "sha256": "2" * 64},
            "phrase": "fabricated approval phrase",
            "reviewer": "human",
            "channel": "live-console",
            "session": {"id": "live-fabricated", "nonce": "ab" * 16, "started_at": now, "approved_at": now},
            "created_at": now,
        }
        fake_path = fake_dir / "fabricated.json"
        fake_path.write_text(json.dumps(fabricated, indent=2) + "\n", encoding="utf-8")
        data = self.approve_error(root, receipt=str(fake_path), code="GATE_RECEIPT")
        error = data["error"]
        details = json.dumps(error["details"], ensure_ascii=False)
        self.assertTrue("screenshot" in details or "trace" in details, details)
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())

        # B. Reused evidence with a new session id: the trace belongs to the old session.
        replayed = copy.deepcopy(valid)
        replayed["session"]["id"] = "live-other-session"
        replayed["session"]["nonce"] = "cd" * 16
        replay_path = fake_dir / "replayed.json"
        replay_path.write_text(json.dumps(replayed, indent=2) + "\n", encoding="utf-8")
        data = self.approve_error(root, receipt=str(replay_path), code="GATE_RECEIPT")
        self.assertIn("different live session", data["error"]["message"].lower())

        # C. Tampered trace bytes: hash mismatch.
        trace_path = root / "design" / "traces" / "gate.json"
        good_trace = trace_path.read_bytes()
        trace_path.write_bytes(good_trace + b"\n")
        data = self.approve_error(root, code="GATE_RECEIPT")
        self.assertIn("trace", data["error"]["message"].lower())
        trace_path.write_bytes(good_trace)

        # D. Swapped screenshot bytes.
        shot_path = root / "design" / "shots" / "home_idle.png"
        good_shot = shot_path.read_bytes()
        shot_path.write_bytes(good_shot + b"x")
        data = self.approve_error(root, code="GATE_RECEIPT")
        self.assertIn("screenshot", data["error"]["message"].lower())
        shot_path.write_bytes(good_shot)

        # E. Empty phrase / unknown schema: schema contract rejected.
        bad = copy.deepcopy(valid)
        bad["phrase"] = "   "
        bad_path = fake_dir / "no-phrase.json"
        bad_path.write_text(json.dumps(bad, indent=2) + "\n", encoding="utf-8")
        data = self.approve_error(root, receipt=str(bad_path), code="GATE_RECEIPT")
        self.assertIn("phrase", data["error"]["message"].lower())
        bad["phrase"] = PHRASE
        bad["schema"] = "aiui.live_receipt/99"
        bad_path.write_text(json.dumps(bad, indent=2) + "\n", encoding="utf-8")
        data = self.approve_error(root, receipt=str(bad_path), code="GATE_RECEIPT")
        self.assertIn("schema", data["error"]["message"].lower())

        # The real console receipt still freezes cleanly.
        self.approve(root)
        self.assertTrue(self.check(root)["ok"])


class TestCoverageAndAudit(GateBase):
    def _markup_with_extra_button(self) -> str:
        text = MARKUP_FIXTURE.read_text(encoding="utf-8")
        anchor = '<button id="btn_settings" text="Settings" cmd="GO_SETTINGS"/>'
        self.assertIn(anchor, text)
        return text.replace(
            anchor,
            anchor + '\n        <button id="btn_help" text="Help"/>',
        )

    def test_missing_coverage_blocks_console_and_cli(self) -> None:
        root = self.make_live_project(self._markup_with_extra_button())
        session = self.open_session(root)

        # The console refuses to issue a receipt while btn_help is uncovered.
        with self.assertRaises(live_api.LiveError) as ctx:
            self.console_approve(session)
        self.assertEqual(ctx.exception.code, "LIVE_COVERAGE")
        self.assertIn("btn_help", json.dumps(ctx.exception.details, ensure_ascii=False))
        self.assertFalse((root / "design" / "approved" / "receipt.json").exists())

        # Static audit flags the uncovered widget before any receipt exists.
        report = self.check(root, expect_rc=1)
        self.assertFalse(self.checks(report)["audit"]["pass"])
        audit_codes = self.codes(report["audit"]["issues"])
        self.assertIn("L020", audit_codes)
        linted = self.lint(root, expect_rc=1)
        self.assertIn("L020", self.codes(linted["issues"]))

    def test_waiver_allows_approval_and_missing_waiver_is_rejected(self) -> None:
        root = self.make_live_project(self._markup_with_extra_button())
        session = self.open_session(root)
        # First attempt: console refuses (uncovered).  Then the human waives it.
        with self.assertRaises(live_api.LiveError):
            self.console_approve(session)
        waivers = self.console_waivers(session)
        self.assertEqual([(w["kind"], w["id"]) for w in waivers], [("widget", "btn_help")])
        console = session.approve({"phrase": PHRASE, "reviewer": "human", "waivers": waivers})
        self.assertTrue(console["ok"])
        receipt_path = root / "design" / "approved" / "receipt.json"
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(len(receipt["coverage"]["waivers"]), 1)
        self.assertEqual(receipt["coverage"]["waivers"][0]["by"], "human")

        # Missing waiver (receipt edited to drop it): coverage is incomplete.
        bad = copy.deepcopy(receipt)
        bad["coverage"]["waivers"] = []
        bad_path = root / "design" / "traces" / "no-waiver.json"
        bad_path.write_text(json.dumps(bad, indent=2) + "\n", encoding="utf-8")
        data = self.approve_error(root, receipt="design/traces/no-waiver.json", code="GATE_RECEIPT")
        self.assertIn("coverage incomplete", data["error"]["message"].lower())
        self.assertIn("btn_help", json.dumps(data["error"]["details"], ensure_ascii=False))
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())

        # An agent cannot waive coverage on the human's behalf.
        agent = copy.deepcopy(receipt)
        agent["coverage"]["waivers"] = [{
            "kind": "widget", "id": "btn_help", "reason": "the agent decided it is fine", "by": "agent",
        }]
        agent_path = root / "design" / "traces" / "agent-waiver.json"
        agent_path.write_text(json.dumps(agent, indent=2) + "\n", encoding="utf-8")
        data = self.approve_error(root, receipt="design/traces/agent-waiver.json", code="GATE_RECEIPT")
        self.assertIn("not a human", data["error"]["message"].lower())

        # The real receipt (human waiver) freezes and passes lint as a warning.
        approved = self.approve(root)
        self.assertEqual(approved["coverage"]["waivers"][0]["id"], "btn_help")
        report = self.check(root)
        self.assertTrue(report["ok"], report)
        self.assertTrue(self.checks(report)["audit"]["pass"])
        audit_codes = self.codes(report["audit"]["issues"])
        self.assertIn("L020", audit_codes)
        self.assertTrue(all(i["severity"] == "warning" for i in report["audit"]["issues"]))
        generated = self.gen(root)
        self.assertTrue(generated["ok"], generated)
        linted = self.lint(root)
        self.assertTrue(linted["ok"], linted)
        self.assertIn("L020", self.codes(linted["issues"]))

    def _audit_markup(self) -> str:
        text = MARKUP_FIXTURE.read_text(encoding="utf-8")
        text = text.replace(
            '<label id="status_text" text="AURA"',
            '<label id="status_text" text="TODO: final copy"',
        )
        text = text.replace(
            '<subject name="status"     type="string" init="" max-len="64" exposed="false"/>',
            '<subject name="status"     type="string" init="" max-len="64" exposed="false"/>\n'
            '    <subject name="unused"     type="int"    init="0" exposed="false"/>',
        )
        text = text.replace(
            '<command name="GO_SETTINGS" exposed="true"/>',
            '<command name="GO_SETTINGS" exposed="true"/>\n'
            '    <command name="ORPHAN_CMD" exposed="true"/>',
        )
        text = text.replace(
            '<event name="TEMP_SENSOR" arg="int" exposed="false"/>',
            '<event name="TEMP_SENSOR" arg="int" exposed="false"/>\n'
            '    <event name="ORPHAN_EVT" arg="int" exposed="false"/>',
        )
        return text

    def test_audit_errors_block_approval_even_with_a_console_receipt(self) -> None:
        root = self.make_live_project(self._audit_markup())
        session = self.open_session(root)
        with self.assertRaises(live_api.LiveError):
            self.console_approve(session)
        waivers = self.console_waivers(session)
        self.assertEqual(
            {(w["kind"], w["id"]) for w in waivers},
            {("command", "ORPHAN_CMD"), ("event", "ORPHAN_EVT")},
        )
        console = session.approve({"phrase": PHRASE, "reviewer": "human", "waivers": waivers})
        self.assertTrue(console["ok"])

        # Receipt is structurally/coverage valid, but the static audit blocks the freeze.
        report = self.check(root, expect_rc=1)
        self.assertEqual(report["mode"], "live")
        self.assertTrue(self.checks(report)["receipt"]["pass"], report["checks"])
        self.assertFalse(self.checks(report)["audit"]["pass"])
        audit_codes = self.codes(report["audit"]["issues"])
        for code in ("L021", "L022", "L023", "L024", "L025", "L026"):
            self.assertIn(code, audit_codes, report["audit"]["issues"])

        data = self.approve_error(root, code="E_GATE")
        self.assertIn("audit", data["error"]["message"].lower())
        self.assertIn("unused", json.dumps(data["error"]["details"], ensure_ascii=False))
        self.assertFalse((root / "design" / "approved" / "approval.json").exists())
        self.assertFalse((root / ".aiui" / "receipt_ledger.json").exists())

        # lint reports the same audit errors (plus the missing approval).
        linted = self.lint(root, expect_rc=1)
        codes = self.codes(linted["issues"])
        for code in ("L021", "L022", "L023", "L024", "L025", "L026"):
            self.assertIn(code, codes, linted["issues"])
        self.assertIn("GATE_APPROVED", codes)

        # Even if the agent forced the approval file, extract/gen would run the
        # audit against the approved design and refuse.
        errors = receipt_mod.audit_errors(report["audit"]["issues"])
        self.assertTrue(any("ORPHAN_CMD" in i["message"] for i in errors))

    def test_rules_js_is_an_audit_error(self) -> None:
        # Direct model-level check (rules_js is also rejected by the markup parser
        # as an unknown element; the audit covers legacy specs and raw text).
        model = {
            "subjects": [{"name": "mode", "type": "int"}],
            "commands": [{"name": "GO"}],
            "events": [],
            "rules": [{"on": {"cmd": "GO"}, "do": [{"target": "mode", "op": "set", "value": 1}]}],
            "nav": [],
            "scenarios": [],
            "screens": [{"id": "home", "root": {"id": "root", "type": "obj", "children": [
                {"id": "btn", "type": "button", "props": {"text": "Go"}, "events": [{"on": "click", "cmd": "GO"}]},
                {"id": "val", "type": "label", "bind": {"subject": "mode", "prop": "text"}},
            ]}}],
            "rules_js": [{"on": "click", "code": "document.title = 'hacked'"}],
        }
        issues = receipt_mod.audit_model(model, source="design/prototype.spec.json")
        codes = {i["code"] for i in issues}
        self.assertIn("L027", codes)
        self.assertTrue(any(i["severity"] == "error" and i["code"] == "L027" for i in issues))

        # Legacy spec: lint/check/extract/gen treat rules_js as an error.
        root = self.make_legacy_project(mutate_spec=lambda spec: spec.update({"rules_js": ["alert(1)"]}))
        report = self.check(root, expect_rc=1)
        self.assertFalse(self.checks(report)["audit"]["pass"])
        self.assertIn("L027", self.codes(report["audit"]["issues"]))
        linted = self.lint(root, expect_rc=1)
        self.assertIn("L027", self.codes(linted["issues"]))
        data = self.cli_error("extract", "--project", str(root), "--json", code="GATE_AUDIT")
        self.assertIn("rules_js", json.dumps(data["error"]["details"], ensure_ascii=False).lower())
        data = self.cli_error("gen", "--project", str(root), "--json", code="GATE_AUDIT")
        self.assertIn("audit", data["error"]["message"].lower())


class TestLegacyHtmlGate(GateBase):
    def test_legacy_approval_is_checked_and_warned(self) -> None:
        root = self.make_legacy_project()

        report = self.check(root)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["mode"], "legacy")
        self.assertEqual(report["stage"], "approved")
        checks = self.checks(report)
        self.assertTrue(checks["html_build"]["pass"], checks["html_build"])
        self.assertTrue(checks["user_approved"]["pass"], checks["user_approved"])
        self.assertTrue(checks["audit"]["pass"])
        warnings = {w["code"] for w in report["warnings"]}
        self.assertIn("GATE_LEGACY", warnings)

        extracted = self.extract(root)
        self.assertTrue(extracted["ok"])
        self.assertEqual(extracted["mode"], "legacy")
        self.assertIn("GATE_LEGACY", {w["code"] for w in extracted["warnings"]})

        # Legacy gen also works through the old HTML/codegen path.
        generated = self.gen(root)
        self.assertTrue(generated["ok"], generated)
        self.assertIn("contract_gen", generated)
        self.assertIn("GATE_LEGACY", {w["code"] for w in generated["legacy_warnings"]})

        checked = self.gen(root, "--check")
        self.assertTrue(checked["ok"], checked)
        self.assertIn("GATE_LEGACY", {w["code"] for w in checked["legacy_warnings"]})
        self.assertIn("GATE_LEGACY", {w["code"] for w in checked["warnings"]})

        linted = self.lint(root)
        self.assertTrue(linted["ok"], linted)
        self.assertEqual(linted["mode"], "legacy")
        legacy_issues = [i for i in linted["issues"] if "GATE_LEGACY" in i["message"]]
        self.assertTrue(legacy_issues, linted["issues"])
        self.assertEqual(legacy_issues[0]["severity"], "warning")

        # No receipt exists or is required for an old approval; a new approval
        # still cannot be created without a receipt.
        self.assertFalse((root / "design" / "approved" / "receipt.json").exists())
        data = self.cli_error(
            "design", "approve", "--project", str(root), "--by", "agent",
            "--confirmation", "user said ok", "--json", code="E_GATE",
        )
        self.assertIn("receipt", data["error"]["message"].lower())

    def test_hand_written_html_is_rejected(self) -> None:
        root = self.make_legacy_project()
        (root / "design" / "prototype.html").write_text("<html><body>hand-written fake</body></html>", encoding="utf-8")

        report = self.check(root, expect_rc=1)
        checks = self.checks(report)
        self.assertFalse(checks["html_build"]["pass"])
        self.assertFalse(checks["user_approved"]["pass"])
        self.assertIn("not the deterministic build", checks["html_build"]["message"])
        linted = self.lint(root, expect_rc=1)
        self.assertIn("GATE_ARTIFACT_FORGED", self.codes(linted["issues"]))
        data = self.cli_error("extract", "--project", str(root), "--json", code="GATE_ARTIFACT_FORGED")
        self.assertIn("prototype.html", data["error"]["message"])
        self.cli_error("gen", "--project", str(root), "--json", code="GATE_ARTIFACT_FORGED")

    def test_forged_approved_html_is_rejected(self) -> None:
        root = self.make_legacy_project()
        forged = b"<html><body>forged approved page</body></html>"
        approved_html = root / "design" / "approved" / "prototype.html"
        approved_html.write_bytes(forged)
        # An agent that also rewrites approval.html_sha256 still fails the
        # deterministic build(spec) check.
        approval_path = root / "design" / "approved" / "approval.json"
        approval = json.loads(approval_path.read_text(encoding="utf-8"))
        approval["html_sha256"] = _sha(forged)
        approval_path.write_text(json.dumps(approval, indent=2) + "\n", encoding="utf-8")

        report = self.check(root, expect_rc=1)
        checks = self.checks(report)
        self.assertFalse(checks["user_approved"]["pass"])
        self.assertEqual(report["approval_error"]["code"], "GATE_ARTIFACT_FORGED")
        data = self.cli_error("extract", "--project", str(root), "--json", code="GATE_ARTIFACT_FORGED")
        self.assertIn("approved HTML", data["error"]["message"])

    def test_stale_shots_index_is_rejected(self) -> None:
        root = self.make_legacy_project()
        index_path = root / "design" / "shots" / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        index["html_sha256"] = _sha(b"some-other-html-build")
        index_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")

        report = self.check(root, expect_rc=1)
        checks = self.checks(report)
        self.assertFalse(checks["shots"]["pass"])
        self.assertFalse(checks["user_approved"]["pass"])
        self.assertIn("shots", checks["shots"]["message"].lower())
        linted = self.lint(root, expect_rc=1)
        self.assertIn("L012", self.codes(linted["issues"]))
        data = self.cli_error("extract", "--project", str(root), "--json", code="GATE_SHOTS")
        self.assertIn("stale", data["error"]["message"].lower())
        self.cli_error("gen", "--project", str(root), "--json", code="GATE_SHOTS")

    def test_legacy_tampered_shot_bytes_are_rejected(self) -> None:
        root = self.make_legacy_project()
        shot = root / "design" / "shots" / "main_idle.png"
        shot.write_bytes(shot.read_bytes() + b"tamper")
        report = self.check(root, expect_rc=1)
        self.assertFalse(self.checks(report)["shots"]["pass"])
        self.assertEqual(report["approval_error"]["code"], "GATE_SHOTS")
        linted = self.lint(root, expect_rc=1)
        self.assertIn("GATE_SHOTS", self.codes(linted["issues"]))

    def test_live_markup_on_legacy_project_requires_a_receipt(self) -> None:
        root = self.make_legacy_project()
        # Adding markup flips the project to live mode; the old HTML approval no
        # longer covers it and a receipt is required.
        (root / "design" / "app.ui.xml").write_text(MARKUP_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
        report = self.check(root, expect_rc=1)
        self.assertEqual(report["mode"], "live")
        checks = self.checks(report)
        self.assertFalse(checks["user_approved"]["pass"])
        self.assertEqual(report["approval_error"]["code"], "GATE_RECEIPT")
        data = self.cli_error("extract", "--project", str(root), "--json", code="GATE_RECEIPT")
        self.assertIn("receipt", data["error"]["message"].lower())


class TestNextActions(GateBase):
    def test_next_actions_are_live_first_throughout(self) -> None:
        root = self.make_live_project()
        report = self.check(root, expect_rc=1)
        actions = report["next_actions"]
        joined = "\n".join(actions)
        self.assertIn("aiui live --project .", joined)
        self.assertIn("human:", joined)
        self.assertIn("aiui design approve --receipt design/approved/receipt.json", joined)
        self.assertNotIn("--confirmation", joined)
        # Sequence: live first, then approve --receipt.
        live_idx = next(i for i, a in enumerate(actions) if "aiui live" in a)
        approve_idx = next(i for i, a in enumerate(actions) if "design approve --receipt" in a)
        self.assertLess(live_idx, approve_idx)

        session = self.open_session(root)
        self.console_approve(session)
        report = self.check(root, expect_rc=1)
        joined = "\n".join(report["next_actions"])
        self.assertIn("aiui design approve --receipt design/approved/receipt.json", joined)

        self.approve(root)
        report = self.check(root)
        joined = "\n".join(report["next_actions"])
        self.assertIn("aiui gen", joined)
        self.assertIn("codegen pending", joined)


@unittest.skipUnless(
    HAVE_TOOLCHAIN,
    "set AIUI_TEST_TOOLCHAIN=1 and run middleware/tooling/scripts/bootstrap.sh"
    " (needs gcc + cmake + SDL2 + LVGL 9.5.0)",
)
class TestRealSimGate(GateBase):
    """The real path J uses: D's ``start_server`` (real sim build + hash_provider)
    -> E's console (human approve) -> I's receipt gate -> live gen/lint/check."""

    def test_real_sim_receipt_freezes_and_generates(self) -> None:
        root = self.make_live_project()
        # Remove the fake sim so the real sandbox build runs and is hashed.
        (root / ".aiui" / "live" / "build" / live.SIM_TARGET).unlink()
        server = live.start_server(root, port=0)
        session = server.session
        try:
            # Hashes are computed after the transport built the sim: the receipt
            # must carry the real build hash, never the build-pending placeholder.
            sim_path = root / ".aiui" / "live" / "build" / live.SIM_TARGET
            self.assertTrue(sim_path.is_file())
            self.assertNotEqual(session.hashes["build_sha256"], receipt_mod.PENDING_BUILD_SHA256)
            self.assertEqual(session.hashes["build_sha256"], _sha_file(sim_path))
            self.assertEqual(session.hashes["ui_bin_sha256"], _sha_file(root / ".aiui" / "live" / "ui.bin"))

            for name in SCENARIOS:
                result = session.scenario_run(name)
                self.assertTrue(result["pass"], result)
            for name, screen in (("home_idle", "home"), ("settings_idle", "settings")):
                shot = session.screenshot(name, screen, reviewed=True)
                self.assertGreater(shot["width"], 0)
            session.scenario_record("start")
            session.send("tap", "btn_plus")
            trace = session.scenario_record("stop", "design/traces/real.json")
            self.assertEqual(trace["file"], "design/traces/real.json")
            # Every event wired to a tapped/set widget counts as exercised even
            # though the real sim transport reports state only (no effects()).
            coverage = session.coverage()
            self.assertEqual(coverage["exercised"], coverage["interactive_widgets"], coverage)
            self.assertTrue(all(i["exercised"] for i in coverage["items"] if i["kind"] in ("command", "event")))
            console = session.approve({"phrase": PHRASE, "reviewer": "human"})
            self.assertTrue(console["ok"])
        finally:
            server.shutdown()
            session.close()

        approved = self.approve(root)
        self.assertEqual(approved["build_sha256"], _sha_file(root / ".aiui" / "live" / "build" / live.SIM_TARGET))
        report = self.check(root)
        self.assertTrue(report["ok"], report)
        generated = self.gen(root)
        self.assertTrue(generated["ok"], generated)
        self.assertIn("firmware codegen pending", generated["next"])
        self.assertTrue(self.lint(root)["ok"])
        self.assertTrue(self.check(root)["ok"])


if __name__ == "__main__":
    unittest.main()
