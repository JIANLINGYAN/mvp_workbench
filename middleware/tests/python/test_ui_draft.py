"""Tests for the evidence -> AIUI-UI-MARKUP draft builder (:mod:`aiui.ui_draft`).

Coverage:

* every fixture under ``test_examples/ui-markup/drafts/`` produces markup that
  workstream A's ``compile_markup`` accepts (or reports the expected ``UIxxx``
  diagnostics for), matching the committed ``expected.json``;
* the draft is deterministic (two runs -> identical bytes) and embeds no
  absolute paths / timestamps;
* unsupported, missing or malformed evidence yields ``DRAFTxxx`` diagnostics
  and a compiling skeleton instead of an exception;
* the C path really reuses the existing source-level importer (its spec
  artifact is written, screen ids survive, events receive placeholder rules);
* the existing importer behaviour (``import_lvgl_c``) is unchanged.
"""

from __future__ import annotations

import json
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DRAFTS = ROOT / "test_examples" / "ui-markup" / "drafts"
LVGL_C_FIXTURE = ROOT / "middleware" / "tests" / "python" / "fixtures" / "lvgl-c"
CASES = ("image-note", "lvgl-c", "html", "unknown")

if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import importers  # noqa: E402
from aiui import ui_draft  # noqa: E402
from aiui import ui_markup  # noqa: E402
from aiui.errors import AIUIError  # noqa: E402
from aiui.paths import Project  # noqa: E402
from aiui.spec import validate  # noqa: E402


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _write_tiny_png(path: Path, width: int = 64, height: int = 64) -> None:
    """Write a tiny valid RGB PNG without Pillow (tests only)."""
    raw = (b"\x00" + b"\x00\x00\x00" * width) * height

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


class DraftCase:
    """A temporary project copied from one fixture case."""

    def __init__(self, case: str) -> None:
        self.case = case
        self.tmp = Path(tempfile.mkdtemp(prefix=f"aiui-draft-{case}-"))
        shutil.copytree(DRAFTS / case / "project", self.tmp, dirs_exist_ok=True)
        if case == "image-note":
            _write_tiny_png(self.tmp / "design" / "inputs" / "reference.png")
        self.project = Project.at(self.tmp)
        self.expected = json.loads((DRAFTS / case / "expected.json").read_text(encoding="utf-8"))

    def close(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


def _codes(diagnostics: ui_markup.Diagnostics) -> list[str]:
    return sorted({item.code for item in diagnostics.errors})


def _warning_codes(diagnostics: ui_markup.Diagnostics) -> list[str]:
    return sorted({item.code for item in diagnostics.warnings})


def _issues(draft: ui_draft.Draft) -> list[str]:
    return sorted({issue.code for issue in draft.issues})


def _unknown_item_evidence(path: Path, kind: str = "file") -> None:
    evidence = {
        "version": 1,
        "items": [
            {
                "id": "x-1",
                "source": "/tmp/x",
                "kind": kind,
                "path": "design/inputs/missing.bin",
                "bytes": 1,
                "summary": "test",
                "confidence": "none",
                "extracted": {},
                "limitations": [],
                "questions": [],
            }
        ],
        "suggested_questions": [],
    }
    path.write_text(json.dumps(evidence), encoding="utf-8")


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------


class TestDraftFixtures(unittest.TestCase):
    def setUp(self) -> None:
        self.cases: list[DraftCase] = []
        self.drafts: dict[str, ui_draft.Draft] = {}
        for case in CASES:
            fixture = DraftCase(case)
            self.cases.append(fixture)
            self.drafts[case] = ui_draft.draft_from_evidence(fixture.project)

    def tearDown(self) -> None:
        for fixture in self.cases:
            fixture.close()

    def _fixture(self, case: str) -> DraftCase:
        return next(fixture for fixture in self.cases if fixture.case == case)

    def test_fixtures_match_expected_validity_and_diagnostics(self) -> None:
        for fixture in self.cases:
            with self.subTest(case=fixture.case):
                draft = self.drafts[fixture.case]
                expected = fixture.expected
                self.assertEqual(draft.ok(), expected["valid"], [i.as_dict() for i in draft.diagnostics.errors])
                self.assertEqual(_codes(draft.diagnostics), sorted(set(expected["error_codes"])))
                self.assertEqual(_warning_codes(draft.diagnostics), sorted(set(expected["warning_codes"])))
                self.assertEqual(_issues(draft), sorted(set(expected["issue_codes"])))
                self.assertEqual(draft.screens, expected["screens"])
                self.assertEqual(draft.sources, expected["sources"])
                for needle in expected["must_contain"]:
                    self.assertIn(needle, draft.markup)

    def test_fixtures_compile_through_frontend(self) -> None:
        for fixture in self.cases:
            with self.subTest(case=fixture.case):
                draft = self.drafts[fixture.case]
                ir, diagnostics = ui_markup.compile_markup(
                    draft.markup,
                    project=fixture.project,
                    source_name="design/draft.ui.xml",
                )
                self.assertIsNotNone(ir)
                self.assertFalse(diagnostics.has_errors(), [i.as_dict() for i in diagnostics.errors])
                self.assertFalse(validate(ir, fixture.project).has_errors())
                # The Draft captured the very same frontend verdict.
                self.assertEqual(
                    [i.as_dict() for i in draft.diagnostics.items],
                    [i.as_dict() for i in diagnostics.items],
                )

    def test_fixtures_are_deterministic(self) -> None:
        for fixture in self.cases:
            with self.subTest(case=fixture.case):
                again = ui_draft.draft_from_evidence(fixture.project)
                self.assertEqual(self.drafts[fixture.case].markup, again.markup)
                self.assertEqual(
                    json.dumps(self.drafts[fixture.case].as_dict(), ensure_ascii=False),
                    json.dumps(again.as_dict(), ensure_ascii=False),
                )
                self.assertNotIn(str(fixture.tmp), again.markup)

    def test_lvgl_c_case_reuses_the_existing_importer(self) -> None:
        fixture = self._fixture("lvgl-c")
        draft = self.drafts["lvgl-c"]
        self.assertEqual(draft.screens, ["screen1", "screen2"])
        spec_path = fixture.tmp / "design" / "imports" / "lvgl-c" / "imported.spec.json"
        self.assertTrue(spec_path.is_file(), "importer artifact missing: draft should reuse import_lvgl_c")
        imported = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual([screen["id"] for screen in imported["screens"]], ["screen1", "screen2"])
        # events/binds/rules are placeholder drafts, but they must be complete.
        self.assertIn('<event name="EVT_SLIDER1" arg="int"/>', draft.markup)
        self.assertIn('<rule on="event:EVT_SLIDER1">', draft.markup)
        self.assertIn('bind="state_switch1" prop="checked" event="EVT_SWITCH1"', draft.markup)
        self.assertIn('cmd="CMD_BUTTON1"', draft.markup)

    def test_image_note_case_is_a_placeholder_with_questions(self) -> None:
        fixture = self._fixture("image-note")
        draft = self.drafts["image-note"]
        self.assertEqual(draft.screens, ["home"])
        self.assertIn("Aura thermostat", draft.markup)
        self.assertIn("TODO: ", draft.markup)
        self.assertIn("<questions>", draft.markup)
        self.assertTrue(draft.ir["open_questions"])
        self.assertEqual(draft.ir["screens"][0]["id"], "home")

    def test_html_case_seeds_from_visible_text(self) -> None:
        draft = self.drafts["html"]
        self.assertEqual(draft.screens, ["demo_panel"])
        for text in ("Demo panel", "Start", "Stop", "Settings"):
            self.assertIn(text, draft.markup)

    def test_unknown_case_reports_diagnostic_and_still_compiles(self) -> None:
        draft = self.drafts["unknown"]
        self.assertTrue(draft.ok())
        self.assertIn("DRAFT004", _issues(draft))
        self.assertTrue(draft.screens)
        self.assertTrue(any("unsupported input kind" in issue.message for issue in draft.issues))

    def test_draft_result_object_surface(self) -> None:
        draft = self.drafts["html"]
        self.assertEqual(str(draft), draft.markup)
        self.assertEqual(draft.text, draft.markup)
        data = draft.as_dict()
        for key in ("ok", "name", "display", "sources", "screens", "issues", "diagnostics", "markup"):
            self.assertIn(key, data)
        self.assertTrue(data["ok"])
        self.assertFalse(draft.diagnostics.has_errors())

    def test_save_writes_design_draft_ui_xml(self) -> None:
        fixture = self._fixture("html")
        draft = self.drafts["html"]
        path = draft.save(fixture.project)
        self.assertEqual(path, fixture.tmp / "design" / "draft.ui.xml")
        self.assertEqual(path.read_text(encoding="utf-8"), draft.markup)
        self.assertFalse(ui_markup.validate_markup(path, project=fixture.project).has_errors())


# ---------------------------------------------------------------------------
# diagnostics-not-exceptions
# ---------------------------------------------------------------------------


class TestDraftDiagnostics(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="aiui-draft-diag-"))
        self.project = Project.at(self.tmp)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_missing_evidence_is_a_diagnostic(self) -> None:
        draft = ui_draft.draft_from_evidence(self.project)
        self.assertIn("DRAFT001", _issues(draft))
        self.assertTrue(draft.ok())
        self.assertTrue(draft.screens)

    def test_malformed_evidence_is_a_diagnostic(self) -> None:
        (self.tmp / "design").mkdir(parents=True, exist_ok=True)
        (self.tmp / "design" / "evidence.json").write_text("{ not json", encoding="utf-8")
        draft = ui_draft.draft_from_evidence(self.project)
        self.assertIn("DRAFT002", _issues(draft))
        self.assertTrue(draft.ok())
        self.assertTrue(draft.screens)

    def test_evidence_without_items_is_a_diagnostic(self) -> None:
        (self.tmp / "design").mkdir(parents=True, exist_ok=True)
        (self.tmp / "design" / "evidence.json").write_text(
            json.dumps({"version": 1, "items": [], "suggested_questions": []}), encoding="utf-8"
        )
        draft = ui_draft.draft_from_evidence(self.project)
        self.assertIn("DRAFT003", _issues(draft))
        self.assertTrue(draft.ok())

    def test_missing_source_file_is_a_diagnostic(self) -> None:
        (self.tmp / "design").mkdir(parents=True, exist_ok=True)
        _unknown_item_evidence(self.tmp / "design" / "evidence.json", kind="lvgl-c")
        draft = ui_draft.draft_from_evidence(self.project)
        self.assertIn("DRAFT005", _issues(draft))
        self.assertTrue(draft.ok())
        self.assertTrue(draft.screens, "a fallback screen keeps the live loop usable")

    def test_importer_failure_degrades_to_placeholder(self) -> None:
        export = self.tmp / "design" / "inputs" / "export"
        export.mkdir(parents=True, exist_ok=True)
        (export / "not_c.txt").write_text("nothing to import", encoding="utf-8")
        _unknown_item_evidence(self.tmp / "design" / "evidence.json", kind="lvgl-c")
        (self.tmp / "design" / "evidence.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "items": [
                        {
                            "id": "c-1",
                            "source": "/tmp/export",
                            "kind": "lvgl-c",
                            "path": "design/inputs/export",
                            "bytes": 16,
                            "summary": "empty export",
                            "confidence": "none",
                            "extracted": {},
                            "limitations": [],
                            "questions": [],
                        }
                    ],
                    "suggested_questions": [],
                }
            ),
            encoding="utf-8",
        )
        draft = ui_draft.draft_from_evidence(self.project)
        self.assertIn("DRAFT006", _issues(draft))
        self.assertTrue(draft.ok(), [i.as_dict() for i in draft.diagnostics.errors])
        self.assertTrue(draft.screens)

    def test_importers_reexport_never_raises_on_unknown_input(self) -> None:
        fixture = DraftCase("unknown")
        try:
            draft = importers.draft_from_evidence(fixture.project)
            self.assertIsInstance(draft, ui_draft.Draft)
            self.assertIn("DRAFT004", _issues(draft))
            self.assertTrue(draft.ok())
        finally:
            fixture.close()

    def test_weird_evidence_shapes_do_not_raise(self) -> None:
        (self.tmp / "design").mkdir(parents=True, exist_ok=True)
        (self.tmp / "design" / "evidence.json").write_text(
            json.dumps({"version": 1, "items": ["nope", 42, {"kind": None}, {"kind": "file"}]}),
            encoding="utf-8",
        )
        draft = ui_draft.draft_from_evidence(self.project)
        self.assertTrue(draft.ok())
        self.assertIn("DRAFT004", _issues(draft))
        self.assertTrue(draft.screens)


# ---------------------------------------------------------------------------
# regression: the existing importer still behaves as before
# ---------------------------------------------------------------------------


class TestExistingImporterUnchanged(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="aiui-import-reg-"))
        self.project = Project.at(self.tmp)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_lvgl_c_import_still_produces_two_screens(self) -> None:
        report = importers.import_lvgl_c(self.project, LVGL_C_FIXTURE, name="Imported", apply=True)
        self.assertTrue(report["ok"], report.get("issues"))
        self.assertEqual(report["screens"], ["screen1", "screen2"])
        spec = self.project.load_spec()
        self.assertFalse(validate(spec, self.project).has_errors())
        self.assertEqual(spec["screens"][0]["root"]["layout"]["size"], [480, 480])

    def test_importer_report_shape_is_unchanged(self) -> None:
        report = importers.import_lvgl_c(self.project, LVGL_C_FIXTURE)
        for key in ("ok", "source", "files", "screens", "nodes", "spec", "issues", "limitations"):
            self.assertIn(key, report)
        self.assertEqual(report["screens"], ["screen1", "screen2"])

    def test_importer_errors_stay_structured(self) -> None:
        empty = self.tmp / "empty"
        empty.mkdir()
        with self.assertRaises(AIUIError) as ctx:
            importers.import_lvgl_c(self.project, empty)
        self.assertEqual(ctx.exception.code, "E_NOT_FOUND")
        self.assertIn("no .c/.h files", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
