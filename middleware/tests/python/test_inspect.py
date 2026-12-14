"""Inspector tests: hit -> node mapping, source locations, atomic patch ops.

Covers the workstream F contract (``middleware/docs/LIVE-API.md`` §3
``/api/inspect`` and ``/api/spec/apply``):

* hit-test widget name -> IR node id / screen / ``file:line:column``;
* props/style/bind/events read from the canonical IR;
* ``set-attr`` changes only the target node's source line;
* invalid patches raise ``LIVE_COMPILE`` with UIxxx diagnostics and leave the
  markup **byte-identical**;
* successful patches return ``spec_sha256`` + reload info.

No browser, no network, stdlib only.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from middleware.generator.aiui import inspect as inspector  # noqa: E402
from middleware.generator.aiui.paths import Project  # noqa: E402

FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"
SHA_RE = __import__("re").compile(r"^[0-9a-f]{64}$")


class InspectTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="aiui-inspect-test-"))
        (self.tmp / "design").mkdir(parents=True)
        self.markup = self.tmp / "design" / "app.ui.xml"
        shutil.copy(FIXTURE, self.markup)
        self.project = Project.at(self.tmp)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ---------------------------------------------------------
    def line_of(self, needle: str) -> int:
        for number, line in enumerate(self.markup.read_text(encoding="utf-8").splitlines(), start=1):
            if needle in line:
                return number
        raise AssertionError(f"marker not found: {needle!r}")

    def column_of(self, needle: str) -> int:
        for line in self.markup.read_text(encoding="utf-8").splitlines():
            if needle in line:
                return line.index("<") + 1
        raise AssertionError(f"marker not found: {needle!r}")

    def document(self) -> inspector.Document:
        return inspector.load_document(self.markup, project=self.project)

    def apply(self, *ops: dict) -> dict:
        return inspector.apply_ops(self.markup, list(ops), project=self.project)

    @staticmethod
    def sha(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    # -- hit-test -> node / source --------------------------------------
    def test_hit_widget_maps_to_node_and_source(self) -> None:
        document = self.document()
        rect = [239, 151, 64, 64]
        hit = document.inspect_hit({"name": "btn_plus", "screen": "home",
                                    "rect": rect, "node": 7})
        self.assertTrue(hit["ok"])
        self.assertEqual(hit["node"], 7)
        self.assertEqual(hit["id"], "btn_plus")
        self.assertEqual(hit["type"], "button")
        self.assertEqual(hit["screen"], "home")
        self.assertEqual(hit["rect"], rect)
        self.assertEqual(hit["props"].get("text"), "+")
        self.assertEqual(hit["events"], [{"on": "click", "cmd": "TEMP_UP"}])
        self.assertIsNone(hit["bind"])
        self.assertEqual(hit["source"]["file"], "design/app.ui.xml")
        self.assertEqual(hit["source"]["line"], self.line_of('id="btn_plus"'))
        self.assertEqual(hit["source"]["column"], self.column_of('id="btn_plus"'))
        # additive editor payload (raw markup spelling, not IR spelling)
        self.assertEqual(hit["markup"]["tag"], "button")
        self.assertEqual(hit["markup"]["attrs"]["text"], "+")

    def test_every_ir_node_has_source_location(self) -> None:
        document = self.document()
        self.assertTrue(document.records)
        for record in document.records:
            self.assertIsNotNone(record.source, record.id)
            self.assertGreater(record.line, 0, record.id)
            self.assertGreater(record.column, 0, record.id)

    def test_hit_unlabeled_container_uses_fallback_alias(self) -> None:
        document = self.document()
        # live_api's fallback model names unlabeled widgets <tag>_<index>.
        hit = document.inspect_hit({"name": "col_1", "screen": "home"})
        self.assertEqual(hit["id"], "home_content")
        self.assertEqual(hit["source"]["line"], self.line_of('<col pad="md"'))
        root = document.inspect_hit({"name": "home_root", "screen": "home"})
        self.assertEqual(root["id"], "home_root")
        self.assertEqual(root["type"], "obj")

    def test_unknown_widget_is_bad_request(self) -> None:
        document = self.document()
        with self.assertRaises(inspector.InspectError) as caught:
            document.inspect_hit({"name": "not_a_widget"})
        self.assertEqual(caught.exception.code, "LIVE_BAD_REQUEST")
        self.assertEqual(caught.exception.http_status, 400)

    def test_ir_style_bind_events_read_from_ir(self) -> None:
        document = self.document()
        by_id = document.by_id
        self.assertEqual(by_id["temp_value"].ir["style"]["text_color"], "text")
        self.assertEqual(by_id["temp_value"].ir["bind"]["subject"], "target_c")
        self.assertEqual(by_id["temp_value"].ir["bind"]["fmt"], "%d°C")
        self.assertEqual(by_id["temp_slider"].ir["events"][0]["event"], "TEMP_SET")
        self.assertEqual(by_id["child_lock_switch"].ir["bind"]["prop"], "checked")

    def test_module_inspect_node_by_id(self) -> None:
        hit = inspector.inspect_node(self.markup, "settings_title", project=self.project)
        self.assertEqual(hit["id"], "settings_title")
        self.assertEqual(hit["props"]["text"], "Settings")
        self.assertEqual(hit["screen"], "settings")

    # -- set-attr is surgical -------------------------------------------
    def test_set_attr_changes_only_target_node(self) -> None:
        before_bytes = self.markup.read_bytes()
        before_lines = before_bytes.decode("utf-8").splitlines()
        result = self.apply({"op": "set-attr", "node": "btn_plus",
                             "name": "text", "value": "Add"})
        self.assertTrue(result["ok"])
        self.assertTrue(result["changed"])
        self.assertEqual(result["ops"], 1)
        self.assertRegex(result["spec_sha256"], SHA_RE)
        self.assertEqual(result["diagnostics"], [])

        after = self.markup.read_bytes()
        self.assertEqual(result["spec_sha256"], self.sha(after))
        after_lines = after.decode("utf-8").splitlines()
        self.assertEqual(len(before_lines), len(after_lines))
        changed = [index for index, (old, new) in enumerate(zip(before_lines, after_lines)) if old != new]
        self.assertEqual(changed, [self.line_of('id="btn_plus"') - 1])
        self.assertIn('text="Add"', after.decode("utf-8"))
        # unrelated label untouched (byte-level)
        self.assertIn('text="Settings"', after.decode("utf-8"))
        self.assertIn('<button id="btn_minus" text="−" cmd="TEMP_DOWN"/>', after.decode("utf-8"))

        reloaded = self.document()
        self.assertEqual(reloaded.by_id["btn_plus"].ir["props"]["text"], "Add")
        self.assertEqual(reloaded.by_id["btn_settings"].ir["props"]["text"], "Settings")

    def test_apply_returns_reload_info(self) -> None:
        result = self.apply({"op": "set-style", "node": "temp_value",
                             "name": "text-color", "value": "accent"})
        self.assertTrue(result["ok"])
        self.assertTrue(result["changed"])
        self.assertRegex(result["spec_sha256"], SHA_RE)
        self.assertRegex(result["ir_sha256"], SHA_RE)
        self.assertIsInstance(result["reload"], dict)
        self.assertTrue(result["reload"]["ok"])
        self.assertIsInstance(result["reload"]["ms"], int)
        self.assertEqual(result["reload"]["reason"], "spec-apply")
        self.assertEqual(self.document().by_id["temp_value"].ir["style"]["text_color"], "accent")

    # -- invalid patches are atomic -------------------------------------
    def test_invalid_attr_leaves_file_byte_identical(self) -> None:
        before = self.markup.read_bytes()
        with self.assertRaises(inspector.InspectError) as caught:
            self.apply({"op": "set-attr", "node": "btn_plus", "name": "bogus", "value": "x"})
        error = caught.exception
        self.assertEqual(error.code, "LIVE_COMPILE")
        self.assertEqual(error.http_status, 422)
        self.assertTrue(error.details)
        detail = error.details[0]
        self.assertEqual(detail["code"], "UI003")
        self.assertEqual(detail["file"], "design/app.ui.xml")
        self.assertEqual(detail["line"], self.line_of('id="btn_plus"'))
        self.assertGreater(detail["column"], 0)
        self.assertTrue(detail["message"])
        self.assertTrue(detail["hint"])
        self.assertEqual(self.markup.read_bytes(), before)
        # the in-memory document cache did not change either
        self.assertEqual(self.document().sha256, self.sha(before))

    def test_invalid_style_value_reports_file_line_column(self) -> None:
        before = self.markup.read_bytes()
        with self.assertRaises(inspector.InspectError) as caught:
            self.apply({"op": "set-style", "node": "temp_value",
                        "name": "font", "value": "no_such_font"})
        detail = caught.exception.details[0]
        self.assertEqual(detail["code"], "UI007")
        self.assertEqual(detail["file"], "design/app.ui.xml")
        self.assertEqual(detail["line"], self.line_of('id="temp_value"'))
        self.assertGreater(detail["column"], 0)
        self.assertIn("no_such_font", detail["message"])
        self.assertEqual(self.markup.read_bytes(), before)

    def test_invalid_structural_patch_leaves_file_unchanged(self) -> None:
        before = self.markup.read_bytes()
        with self.assertRaises(inspector.InspectError) as caught:
            # labels require an id -> UI004, nothing is written
            self.apply({"op": "add-node", "node": "home_content",
                        "element": "label", "attrs": {"text": "NoId"}})
        self.assertEqual(caught.exception.code, "LIVE_COMPILE")
        self.assertEqual(caught.exception.details[0]["code"], "UI004")
        self.assertEqual(self.markup.read_bytes(), before)

    def test_empty_and_unknown_ops_are_bad_requests(self) -> None:
        before = self.markup.read_bytes()
        for ops in ([], [{"op": "frobnicate", "node": "btn_plus"}]):
            with self.assertRaises(inspector.InspectError) as caught:
                inspector.apply_ops(self.markup, ops, project=self.project)
            self.assertEqual(caught.exception.code, "LIVE_BAD_REQUEST")
            self.assertEqual(caught.exception.http_status, 400)
        with self.assertRaises(inspector.InspectError) as caught:
            self.apply({"op": "set-attr", "node": "nope", "name": "text", "value": "x"})
        self.assertEqual(caught.exception.code, "LIVE_BAD_REQUEST")
        self.assertEqual(self.markup.read_bytes(), before)

    def test_broken_document_reports_line_and_column(self) -> None:
        self.markup.write_text("<ui version='1'><screens>\n", encoding="utf-8")
        with self.assertRaises(inspector.InspectError) as caught:
            self.document()
        error = caught.exception
        self.assertEqual(error.code, "LIVE_COMPILE")
        self.assertEqual(error.details[0]["code"], "UI001")
        self.assertGreaterEqual(error.details[0]["line"], 1)
        self.assertGreaterEqual(error.details[0]["column"], 1)

    # -- the other v1 ops ------------------------------------------------
    def test_set_bind_and_set_event(self) -> None:
        result = self.apply(
            {"op": "set-bind", "node": "status_text", "subject": "brightness",
             "prop": "text", "fmt": "%d%%"},
            {"op": "set-event", "node": "status_text", "cmd": "TEMP_UP"},
        )
        self.assertTrue(result["ok"])
        document = self.document()
        label = document.by_id["status_text"]
        self.assertEqual(label.ir["bind"], {"subject": "brightness", "prop": "text", "fmt": "%d%%"})
        self.assertEqual(label.ir["events"], [{"on": "click", "cmd": "TEMP_UP"}])
        # set-event replaced nothing but added cmd; clearing the binding fmt
        self.apply({"op": "set-bind", "node": "status_text",
                    "subject": "status", "prop": "text"})
        self.assertNotIn("fmt", self.document().by_id["status_text"].ir["bind"])

    def test_remove_attr_and_missing_attr(self) -> None:
        result = self.apply({"op": "remove-attr", "node": "btn_minus", "name": "text"})
        self.assertTrue(result["ok"])
        after = self.markup.read_text(encoding="utf-8")
        self.assertNotIn('id="btn_minus" text=', after)
        self.assertNotIn("text", self.document().by_id["btn_minus"].ir.get("props") or {})
        before = self.markup.read_bytes()
        with self.assertRaises(inspector.InspectError) as caught:
            self.apply({"op": "remove-attr", "node": "btn_minus", "name": "text"})
        self.assertEqual(caught.exception.code, "LIVE_BAD_REQUEST")
        self.assertEqual(self.markup.read_bytes(), before)

    def test_set_token_edits_theme_value(self) -> None:
        before = self.markup.read_bytes()
        result = self.apply({"op": "set-token", "name": "accent", "kind": "color",
                             "value": "#ff0000"})
        self.assertTrue(result["ok"])
        self.assertTrue(result["changed"])
        text = self.markup.read_text(encoding="utf-8")
        self.assertIn('<color name="accent" value="#ff0000"/>', text)
        self.assertEqual(len(text.splitlines()), len(before.decode("utf-8").splitlines()))
        self.assertEqual(self.document().ir["theme"]["colors"]["accent"], "#ff0000")
        with self.assertRaises(inspector.InspectError) as caught:
            self.apply({"op": "set-token", "name": "accent", "value": "not-a-color"})
        self.assertEqual(caught.exception.code, "LIVE_COMPILE")
        self.assertIn(caught.exception.details[0]["code"], {"UI005", "UI007"})
        self.assertEqual(self.document().ir["theme"]["colors"]["accent"], "#ff0000")

    def test_add_and_remove_node(self) -> None:
        before = self.markup.read_bytes()
        result = self.apply({"op": "add-node", "node": "home_content",
                             "element": "label",
                             "attrs": {"id": "extra_label", "text": "Extra"}})
        self.assertTrue(result["ok"])
        document = self.document()
        self.assertIn("extra_label", document.by_id)
        self.assertEqual(document.by_id["extra_label"].ir["props"]["text"], "Extra")
        self.assertEqual(document.by_id["extra_label"].screen, "home")
        self.assertNotEqual(self.markup.read_bytes(), before)
        result = self.apply({"op": "remove-node", "node": "extra_label"})
        self.assertTrue(result["ok"])
        self.assertNotIn("extra_label", self.document().by_id)
        # removing a required widget id is rejected atomically
        before = self.markup.read_bytes()
        with self.assertRaises(inspector.InspectError) as caught:
            self.apply({"op": "remove-attr", "node": "btn_plus", "name": "id"})
        self.assertEqual(caught.exception.code, "LIVE_COMPILE")
        self.assertEqual(caught.exception.details[0]["code"], "UI004")
        self.assertEqual(self.markup.read_bytes(), before)

    def test_move_node_reorders_and_restores(self) -> None:
        result = self.apply({"op": "move-node", "node": "btn_settings",
                             "parent": "home_content", "index": 1})
        self.assertTrue(result["ok"])
        order = [child["id"] for child in self.document().by_id["home_content"].ir["children"]]
        self.assertEqual(order[1], "btn_settings")
        self.assertTrue(self.markup.read_text(encoding="utf-8").startswith("<!--"))
        result = self.apply({"op": "move-node", "node": "btn_settings",
                             "parent": "home_content"})
        self.assertTrue(result["ok"])
        order = [child["id"] for child in self.document().by_id["home_content"].ir["children"]]
        self.assertEqual(order[-1], "btn_settings")

    def test_dry_run_does_not_write(self) -> None:
        before = self.markup.read_bytes()
        result = inspector.apply_ops(self.markup,
                                     [{"op": "set-attr", "node": "btn_plus",
                                       "name": "text", "value": "Draft"}],
                                     project=self.project, write=False)
        self.assertTrue(result["ok"])
        self.assertTrue(result["changed"])
        self.assertEqual(self.markup.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()


class LiveIntegrationTest(unittest.TestCase):
    """The live server delegates /api/inspect and /api/spec/apply to inspect.py."""

    def setUp(self) -> None:
        from middleware.generator.aiui import live_api

        self.live_api = live_api
        self.tmp = Path(tempfile.mkdtemp(prefix="aiui-inspect-live-test-"))
        (self.tmp / "design").mkdir(parents=True)
        self.markup = self.tmp / "design" / "app.ui.xml"
        shutil.copy(FIXTURE, self.markup)
        self.session = live_api.LiveSession(self.tmp, sim="stub")

    def tearDown(self) -> None:
        self.session.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_api_inspect_returns_canonical_ir_and_source(self) -> None:
        widget = next(w for w in self.session.tree()["screens"][0]["widgets"]
                      if w["name"] == "btn_plus")
        rect = widget["rect"]
        hit = self.session.inspect(rect[0] + rect[2] // 2, rect[1] + rect[3] // 2)
        self.assertEqual(hit["id"], "btn_plus")
        self.assertEqual(hit["source"]["file"], "design/app.ui.xml")
        expected_line = next(
            number
            for number, line in enumerate(self.markup.read_text(encoding="utf-8").splitlines(), 1)
            if 'id="btn_plus"' in line
        )
        self.assertEqual(hit["source"]["line"], expected_line)
        # the authoritative-IR path adds the additive editor payload
        self.assertIn("markup", hit)
        self.assertIn("theme", hit["markup"])
        self.assertEqual(hit["markup"]["attrs"]["text"], "+")

    def test_api_spec_apply_is_validated_atomic_patch(self) -> None:
        before_lines = self.markup.read_text(encoding="utf-8").splitlines()
        result = self.session.spec_apply(
            [{"op": "set-attr", "node": "btn_plus", "name": "text", "value": "Add"}]
        )
        self.assertTrue(result["ok"])
        self.assertTrue(result["changed"])
        self.assertRegex(result["spec_sha256"], SHA_RE)
        self.assertRegex(result["ir_sha256"], SHA_RE)
        self.assertTrue(result["reload"]["ok"])
        self.assertEqual(result["diagnostics"], [])
        after_lines = self.markup.read_text(encoding="utf-8").splitlines()
        changed = [index for index, (old, new) in enumerate(zip(before_lines, after_lines))
                   if old != new]
        self.assertEqual(len(changed), 1)
        self.assertIn('text="Add"', after_lines[changed[0]])
        widget = next(w for w in self.session.tree()["screens"][0]["widgets"]
                      if w["name"] == "btn_plus")
        self.assertEqual(widget.get("text"), "Add")
        self.assertEqual(self.session.hashes["spec_sha256"], result["spec_sha256"])

    def test_api_spec_apply_invalid_leaves_markup_intact(self) -> None:
        before = self.markup.read_bytes()
        with self.assertRaises(self.live_api.LiveError) as caught:
            self.session.spec_apply(
                [{"op": "set-attr", "node": "btn_plus", "name": "bogus", "value": "x"}]
            )
        error = caught.exception
        self.assertEqual(error.code, "LIVE_COMPILE")
        self.assertEqual(error.http_status, 422)
        self.assertEqual(error.details[0]["code"], "UI003")
        self.assertEqual(self.markup.read_bytes(), before)
