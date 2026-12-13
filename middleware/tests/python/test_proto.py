"""Unit and integration tests for the design-first workflow (stdlib unittest)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import design as design_mod  # noqa: E402
from aiui import extract as extract_mod  # noqa: E402
from aiui import gen as gen_mod  # noqa: E402
from aiui import proto as proto_mod  # noqa: E402
from aiui import importers  # noqa: E402
from aiui.errors import AIUIError  # noqa: E402
from aiui.paths import Project  # noqa: E402
from aiui.spec import validate  # noqa: E402

FIXTURE = ROOT / "test_examples" / "demo-2s"


class TempProject:
    def __init__(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="aiui-test-")
        self.root = Path(self.tmp) / "project"
        self.root.mkdir()
        self.project = Project.at(self.root)

    def create(self, *, width: int = 240, height: int = 320) -> Project:
        design_mod.create(self.project, name="Test", width=width, height=height, input_mode="touch")
        return self.project

    def close(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


def copy_fixture() -> TempProject:
    tmp = TempProject.__new__(TempProject)
    tmp.tmp = tempfile.mkdtemp(prefix="aiui-fixture-")
    tmp.root = Path(tmp.tmp) / "demo-2s"
    shutil.copytree(FIXTURE, tmp.root)
    tmp.project = Project.at(tmp.root)
    return tmp


class TestSpecValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.tp = TempProject()
        self.project = self.tp.create()

    def tearDown(self) -> None:
        self.tp.close()

    def test_default_spec_is_valid(self) -> None:
        spec = self.project.load_spec()
        issues = validate(spec, self.project)
        self.assertFalse(issues.has_errors(), [i.as_dict() for i in issues.errors])

    def test_unknown_subject_and_style_are_rejected(self) -> None:
        spec = self.project.load_spec()
        spec["screens"][0]["root"]["children"] = [
            {
                "id": "bad_label",
                "type": "label",
                "layout": {"type": "abs", "pos": [10, 10], "size": [100, 30]},
                "style": {"text_color": "nope", "radius": "missing"},
                "props": {"text": "hello"},
                "bind": {"subject": "MISSING", "prop": "text"},
            }
        ]
        issues = validate(spec, self.project)
        codes = {i.code for i in issues.errors}
        self.assertIn("SP012", codes)
        self.assertIn("SP011", codes)

    def test_unmappable_widget_is_rejected(self) -> None:
        spec = self.project.load_spec()
        spec["screens"][0]["root"]["children"] = [
            {"id": "web", "type": "webview", "layout": {"type": "abs", "pos": [0, 0], "size": [10, 10]}}
        ]
        issues = validate(spec, self.project)
        self.assertTrue(any(i.code == "SP009" for i in issues.errors))

    def test_blocking_question_is_a_warning_not_an_error(self) -> None:
        spec = self.project.load_spec()
        spec["open_questions"] = [
            {"id": "q", "severity": "blocking", "status": "open", "question": "?"}
        ]
        issues = validate(spec, self.project)
        self.assertFalse(issues.has_errors())
        self.assertTrue(any(i.code == "GATE001" for i in issues.warnings))


class TestBuildAndGate(unittest.TestCase):
    def setUp(self) -> None:
        self.tp = TempProject()
        self.project = self.tp.create()

    def tearDown(self) -> None:
        self.tp.close()

    def test_build_writes_self_contained_html(self) -> None:
        result = proto_mod.build(self.project)
        self.assertTrue(Path(result["html"]).is_file())
        doc = Path(result["html"]).read_text(encoding="utf-8")
        self.assertIn('id="aiui-spec"', doc)
        self.assertIn("AIUI_FONT_DATA", doc)
        self.assertGreater(len(doc), 1000)
        self.assertEqual(len(result["spec_sha256"]), 64)

    def test_check_only_does_not_write(self) -> None:
        result = proto_mod.build(self.project, check_only=True)
        self.assertFalse(self.project.html_path.exists())
        self.assertTrue(result["check_only"])

    def test_approve_requires_shots_and_confirmation(self) -> None:
        proto_mod.build(self.project)
        with self.assertRaises(AIUIError) as ctx:
            proto_mod.approve(self.project, by="tester", confirmation="", render=False)
        self.assertEqual(ctx.exception.code, "E_ARGS")
        with self.assertRaises(AIUIError) as ctx:
            proto_mod.approve(self.project, by="tester", confirmation="ok", render=False)
        self.assertEqual(ctx.exception.code, "E_GATE")
        self.assertFalse(self.project.approval_path.exists())

    def test_changing_spec_invalidates_approval(self) -> None:
        tp = copy_fixture()
        try:
            project = tp.project
            self.assertTrue(project.approval_path.is_file())
            spec = project.load_spec()
            spec["subjects"][0]["init"] = 22
            project.spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            proto_mod.build(project)
            self.assertFalse(project.approval_path.is_file())
            data = json.loads(project.workflow_path.read_text(encoding="utf-8"))
            self.assertFalse(data["gates"]["user_approved"])
            with self.assertRaises(AIUIError) as ctx:
                gen_mod.generate(project, check=False)
            self.assertIn(ctx.exception.code, ("GATE_APPROVED", "GATE_STALE"))
        finally:
            tp.close()

    def test_cli_status_json(self) -> None:
        proc = subprocess.run(
            [str(ROOT / "middleware" / "bin" / "aiui"), "status", "--project", str(self.project.root), "--json"],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["stage"], "intake")


class TestExtraction(unittest.TestCase):
    def test_extract_is_deterministic(self) -> None:
        tp = copy_fixture()
        try:
            project = tp.project
            first = extract_mod.extract(project)
            contract = json.loads(project.contract_path.read_text(encoding="utf-8"))
            ir = json.loads(project.ir_path.read_text(encoding="utf-8"))
            self.assertEqual(contract["screen_count"], 2)
            self.assertEqual(contract["screens"], ["home", "settings"])
            self.assertEqual(ir["ir_version"], 1)
            self.assertEqual(ir["screens"][0]["id"], "home")
            self.assertEqual(first["scenarios"], 6)
            self.assertEqual(first["references"], 3)
            hashes = {
                "contract": extract_mod.projection_hashes(project)["contract"],
                "ir": extract_mod.projection_hashes(project)["ir"],
            }
            second = extract_mod.extract(project)
            self.assertEqual(first["contract_sha256"], second["contract_sha256"])
            self.assertEqual(first["ir_sha256"], second["ir_sha256"])
            self.assertEqual(hashes["contract"], second["contract_sha256"])
            scenario = (project.root / "tests" / "scenarios" / "gen" / "nav.jsonl").read_text(encoding="utf-8")
            self.assertIn('"dir":"cmd"', scenario)
            self.assertIn('"screen":"settings"', scenario)
        finally:
            tp.close()

    def test_hand_edited_projection_is_detected(self) -> None:
        tp = copy_fixture()
        try:
            project = tp.project
            extract_mod.extract(project)
            ir = json.loads(project.ir_path.read_text(encoding="utf-8"))
            ir["name"] = "tampered"
            project.ir_path.write_text(json.dumps(ir, indent=2), encoding="utf-8")
            result = gen_mod.generate(project, check=True)
            self.assertFalse(result["ok"])
            self.assertIn("ir", result["stale"])
        finally:
            tp.close()

    def test_generated_contract_has_reserved_entries(self) -> None:
        tp = copy_fixture()
        try:
            project = tp.project
            gen_mod.generate(project, force=True)
            header = (project.root / "contract" / "gen" / "aiui" / "contract_gen.h").read_text(encoding="utf-8")
            self.assertIn("AIUI_SUBJ_SCREEN", header)
            self.assertIn("AIUI_EV_SCREEN_READY", header)
            self.assertIn("AIUI_SCREEN_COUNT 2", header)
        finally:
            tp.close()


class TestImporter(unittest.TestCase):
    def test_lvgl_c_source_level_import(self) -> None:
        tp = TempProject()
        try:
            src = ROOT / "middleware" / "tests" / "python" / "fixtures" / "lvgl-c"
            report = importers.import_lvgl_c(tp.project, src, name="Imported", apply=True)
            self.assertTrue(report["ok"], report.get("issues"))
            self.assertEqual(report["screens"], ["screen1", "screen2"])
            self.assertGreaterEqual(report["nodes"], 5)
            spec = tp.project.load_spec()
            self.assertEqual(len(spec["screens"]), 2)
            self.assertEqual(spec["screens"][0]["root"]["layout"]["size"], [480, 480])
            issues = validate(spec, tp.project)
            self.assertFalse(issues.has_errors(), [i.as_dict() for i in issues.errors])
        finally:
            tp.close()


    def test_figma_document_conversion(self) -> None:
        tp = TempProject()
        try:
            doc = {
                "document": {
                    "children": [
                        {
                            "type": "FRAME",
                            "name": "Home",
                            "absoluteBoundingBox": {"x": 10, "y": 20, "width": 240, "height": 320},
                            "fills": [{"type": "SOLID", "color": {"r": 0.96, "g": 0.93, "b": 0.89}}],
                            "children": [
                                {
                                    "type": "TEXT",
                                    "name": "Title",
                                    "characters": "Hello",
                                    "absoluteBoundingBox": {"x": 30, "y": 50, "width": 120, "height": 30},
                                    "style": {"fontSize": 24},
                                    "fills": [{"type": "SOLID", "color": {"r": 0.1, "g": 0.1, "b": 0.1}}],
                                }
                            ],
                        }
                    ]
                }
            }
            spec = importers.figma_document_to_spec(doc, name="Fig", width=240, height=320)
            self.assertEqual(spec["screens"][0]["id"], "home")
            self.assertEqual(spec["screens"][0]["root"]["children"][0]["type"], "label")
            issues = validate(spec, tp.project)
            self.assertFalse(issues.has_errors(), [i.as_dict() for i in issues.errors])
        finally:
            tp.close()


class TestInputAndPanel(unittest.TestCase):
    def test_input_question_blocks_until_answered(self) -> None:
        tp = TempProject()
        try:
            # explicit input answers q_input
            design_mod.create(tp.project, name="Explicit", width=240, height=320, input_mode="touch")
            spec = tp.project.load_spec()
            q = [x for x in spec.get("open_questions", []) if x.get("id") == "q_input"]
            self.assertEqual(q[0]["status"], "answered")
            self.assertEqual(spec["meta"]["touch"]["tap"], True)
        finally:
            tp.close()

    def test_panel_ux_audit(self) -> None:
        from aiui import panel_ux

        tp = TempProject()
        try:
            design_mod.create(tp.project, name="Panel", width=240, height=320, input_mode="touch")
            spec = tp.project.load_spec()
            report = panel_ux.audit(spec)
            self.assertTrue(report["ok"], report)
        finally:
            tp.close()


class TestBrowserRendering(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("AIUI_TEST_BROWSER"), "set AIUI_TEST_BROWSER=1 to run browser tests")
    def test_fixture_renders_and_scenarios_pass(self) -> None:
        tp = copy_fixture()
        try:
            result = proto_mod.check(tp.project, render=True)
            names = {c["name"]: c["pass"] for c in result["checks"]}
            self.assertTrue(names["shots"])
            self.assertTrue(names["scenarios"])
            self.assertTrue(names["spec_valid"])
        finally:
            tp.close()


if __name__ == "__main__":
    unittest.main()
