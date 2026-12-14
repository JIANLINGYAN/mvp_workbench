"""Tests for the AIUI-UI-MARKUP v1 frontend (:mod:`aiui.ui_markup`).

Coverage:

* the committed conformance fixture (``test_examples/ui-markup/app.ui.xml``)
  compiles with zero errors and its IR passes :func:`aiui.spec.validate`;
* the canonical IR shape (implicit screen root, layouts, binds, events, rules,
  nav, scenarios, shots, questions);
* an invalid corpus for every UI001..UI012 error code, with exact line/column
  assertions for attribute- and element-scoped diagnostics;
* deterministic IR hashing and a clean public API (``parse_markup``,
  ``compile_markup``, ``validate_markup``, ``canonical_ir_hash``).
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"

if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import spec as spec_mod  # noqa: E402
from aiui import ui_markup, ui_vocab  # noqa: E402
from aiui.errors import AIUIError  # noqa: E402

BASE_ROOT = (
    'version="1" lvgl="9.5.0" name="t" width="240" height="240" '
    'color-depth="16" input="touch"'
)
DEFAULT_SCREEN = """      <col pad="md" gap="md">
        <label id="title" text="Hi" bind="value" prop="text" fmt="%d"/>
        <button id="go" text="Go" cmd="GO"/>
      </col>"""


def markup(*, root: str = BASE_ROOT, screen: str = DEFAULT_SCREEN, extra: str = "") -> str:
    """Build a small but complete valid markup document with one screen."""
    return f"""<ui {root}>
  <theme>
    <color name="bg" value="#000000"/>
    <color name="text" value="#ffffff"/>
    <font name="body" builtin="Montserrat" size="16"/>
    <radius name="card" value="8"/>
    <space name="md" value="8"/>
  </theme>
  <subjects>
    <subject name="value" type="int" init="5" min="0" max="10"/>
    <subject name="flag" type="bool" init="false"/>
    <subject name="label_text" type="string" init="hi" max-len="16"/>
  </subjects>
  <commands>
    <command name="GO"/>
  </commands>
  <events>
    <event name="SET" arg="int"/>
    <event name="PING" arg="none"/>
  </events>
  <screens>
    <screen id="home">
{screen}
    </screen>
  </screens>{extra}
  <scenarios>
    <scenario name="s1">
      <cmd name="GO"/>
      <expect subject="value" value="5"/>
    </scenario>
  </scenarios>
  <shots>
    <shot name="home" screen="home"/>
  </shots>
</ui>"""


def _compile(text: str, **kwargs) -> tuple[dict | None, ui_markup.Diagnostics]:
    return ui_markup.compile_markup(text, **kwargs)


def _find(diags: ui_markup.Diagnostics, code: str) -> ui_markup.Diagnostic:
    for item in diags:
        if item.code == code:
            return item
    raise AssertionError(f"no {code} in diagnostics: {[d.format() for d in diags]}")


def _codes(diags: ui_markup.Diagnostics) -> list[str]:
    return [item.code for item in diags]


def _position(text: str, needle: str, occurrence: int = 0) -> tuple[int, int]:
    """Return the 1-based (line, column) of the n-th occurrence of ``needle``."""
    seen = 0
    for line_no, line in enumerate(text.splitlines(), start=1):
        start = 0
        while True:
            index = line.find(needle, start)
            if index < 0:
                break
            if seen == occurrence:
                return line_no, index + 1
            seen += 1
            start = index + 1
    raise AssertionError(f"needle {needle!r} occurrence {occurrence} not found")


class TestFixtureCompilation(unittest.TestCase):
    """The P0 conformance fixture is the independent input for A/B/C/E/G."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.ir, cls.diags = ui_markup.parse_markup(FIXTURE)

    def test_fixture_compiles_without_errors(self) -> None:
        self.assertIsNotNone(self.ir)
        self.assertFalse(self.diags.has_errors(), [d.format() for d in self.diags.errors])
        self.assertTrue(self.diags.errors == [])

    def test_ir_passes_canonical_spec_validation(self) -> None:
        issues = spec_mod.validate(self.ir)
        self.assertFalse(issues.has_errors(), [i.as_dict() for i in issues.errors])
        self.assertEqual(issues.errors, [])

    def test_meta_and_theme(self) -> None:
        meta = self.ir["meta"]
        self.assertEqual(self.ir["proto_version"], 1)
        self.assertEqual(meta["name"], "ui-markup-fixture")
        self.assertEqual(meta["display"], {"width": 240, "height": 240, "color_depth": 16})
        self.assertEqual(meta["input"], "touch")
        self.assertEqual(meta["lvgl_target"], ui_vocab.manifest_version())
        self.assertEqual(meta["touch"], {"tap": True, "long_press": False, "swipe": False, "multi_touch": False})
        theme = self.ir["theme"]
        self.assertEqual(theme["colors"]["accent"], "#ffb347")
        self.assertEqual(theme["fonts"]["title"], {"size": 28, "weight": 700, "builtin": "Montserrat"})
        self.assertEqual(theme["radius"], {"card": 12})
        self.assertEqual(theme["space"], {"sm": 8, "md": 12})

    def test_implicit_absolute_root_wraps_screen_content(self) -> None:
        screens = self.ir["screens"]
        self.assertEqual([s["id"] for s in screens], ["home", "settings"])
        home = screens[0]["root"]
        self.assertEqual(home["id"], "home_root")
        self.assertEqual(home["type"], "obj")
        self.assertEqual(home["layout"], {"type": "abs", "pos": [0, 0], "size": [240, 240]})
        content = home["children"][0]
        # Containers may omit id; the compiler derives a stable one.
        self.assertEqual(content["id"], "home_content")
        self.assertEqual(content["type"], "obj")
        self.assertEqual(content["layout"], {"type": "flex", "dir": "column", "gap": 12, "pad": 12, "size": [240, 240]})
        self.assertEqual(screens[1]["root"]["children"][0]["id"], "settings_content")

    def test_contract_elements(self) -> None:
        self.assertEqual(
            [s["name"] for s in self.ir["subjects"]],
            ["target_c", "brightness", "child_lock", "status"],
        )
        self.assertEqual(
            [s["type"] for s in self.ir["subjects"]], ["int", "int", "bool", "string"]
        )
        status = self.ir["subjects"][3]
        self.assertEqual(status["max_len"], 64)
        self.assertFalse(status["exposed"])
        self.assertEqual([c["name"] for c in self.ir["commands"]],
                         ["TEMP_UP", "TEMP_DOWN", "GO_HOME", "GO_SETTINGS"])
        child_lock_event = next(e for e in self.ir["events"] if e["name"] == "CHILD_LOCK_CHANGED")
        self.assertEqual(child_lock_event["arg"], "int")

    def test_bindings_and_events(self) -> None:
        home_nodes = {}

        def walk(node: dict) -> None:
            home_nodes[node["id"]] = node
            for child in node.get("children") or []:
                walk(child)

        walk(self.ir["screens"][0]["root"])
        self.assertEqual(home_nodes["temp_value"]["bind"],
                         {"subject": "target_c", "prop": "text", "fmt": "%d°C"})
        self.assertEqual(home_nodes["temp_slider"]["bind"],
                         {"subject": "target_c", "prop": "value"})
        self.assertEqual(home_nodes["temp_slider"]["events"],
                         [{"on": "value_changed", "event": "TEMP_SET"}])
        self.assertEqual(home_nodes["temp_slider"]["layout"],
                         {"type": "abs", "pos": [0, 0], "size": [96, 24]})
        self.assertEqual(home_nodes["btn_plus"]["events"],
                         [{"on": "click", "cmd": "TEMP_UP"}])
        self.assertEqual(home_nodes["temp_value"]["style"]["font"], "title")
        self.assertEqual(home_nodes["temp_value"]["style"]["text_color"], "text")
        row = home_nodes["home_content_2"]
        self.assertEqual(row["layout"],
                         {"type": "flex", "dir": "row", "gap": 8, "align_main": "center"})

    def test_switch_two_way_binding_and_fact_event(self) -> None:
        settings = self.ir["screens"][1]["root"]
        switch = None
        stack = [settings]
        while stack:
            node = stack.pop()
            if node["id"] == "child_lock_switch":
                switch = node
            stack.extend(node.get("children") or [])
        self.assertIsNotNone(switch)
        self.assertEqual(switch["bind"], {"subject": "child_lock", "prop": "checked"})
        self.assertEqual(switch["events"], [{"on": "checked", "event": "CHILD_LOCK_CHANGED"}])
        rule = next(r for r in self.ir["rules"] if r["on"].get("event") == "CHILD_LOCK_CHANGED")
        self.assertEqual(rule["do"], [{"target": "child_lock", "op": "set", "value_from": "arg"}])

    def test_rules_nav_scenarios_shots_questions(self) -> None:
        self.assertGreaterEqual(len(self.ir["rules"]), 5)
        temp_up = next(r for r in self.ir["rules"] if r["on"] == {"cmd": "TEMP_UP"})
        self.assertEqual(temp_up["do"], [{"target": "target_c", "op": "add", "value": 1}])
        clamp_rule = next(r for r in self.ir["rules"] if r["on"] == {"event": "TEMP_SENSOR"})
        self.assertEqual(clamp_rule["do"][-1], {"target": "target_c", "op": "clamp"})
        self.assertEqual(self.ir["nav"], [
            {"cmd": "GO_SETTINGS", "screen": "settings"},
            {"cmd": "GO_HOME", "screen": "home"},
        ])
        scenarios = {s["name"]: s for s in self.ir["scenarios"]}
        self.assertIn("temp_buttons", scenarios)
        slider_steps = scenarios["slider"]["steps"]
        self.assertEqual(slider_steps[0], {"set": "temp_slider", "value": 25})
        self.assertEqual(slider_steps[1], {"expect": {"subject": "target_c", "value": 25}})
        self.assertEqual(slider_steps[2], {"expect": {"widget": "temp_value", "text": "25°C"}})
        settings_steps = scenarios["settings_controls"]["steps"]
        self.assertIn({"expect": {"subject": "child_lock", "value": True}}, settings_steps)
        self.assertIn({"tap": "child_lock_switch"}, settings_steps)
        home_warm = next(s for s in self.ir["shots"] if s["name"] == "home_warm")
        self.assertEqual(home_warm["set"], {"target_c": 24, "status": "Warm"})
        settings_shot = next(s for s in self.ir["shots"] if s["name"] == "settings")
        self.assertEqual(settings_shot["set"], {"brightness": 40, "child_lock": False})
        self.assertEqual([q["id"] for q in self.ir["open_questions"]], ["q-range", "q-font"])

    def test_ir_is_json_serializable_and_has_no_path_provenance(self) -> None:
        round_tripped = json.loads(json.dumps(self.ir))
        self.assertEqual(round_tripped, self.ir)
        self.assertNotIn("source", self.ir)


class TestPublicApi(unittest.TestCase):
    def test_parse_markup_returns_ir_and_diagnostics(self) -> None:
        ir, diags = ui_markup.parse_markup(str(FIXTURE))
        self.assertIsInstance(ir, dict)
        self.assertIsInstance(diags, ui_markup.Diagnostics)
        summary = diags.summary()
        self.assertEqual(summary["errors"], 0)
        self.assertIn("items", summary)
        self.assertTrue(diags)
        self.assertEqual(len(diags), len(diags.items))

    def test_validate_markup_returns_only_diagnostics(self) -> None:
        diags = ui_markup.validate_markup(FIXTURE)
        self.assertIsInstance(diags, ui_markup.Diagnostics)
        self.assertFalse(diags.has_errors())

    def test_diagnostic_as_dict_shape(self) -> None:
        ir, diags = _compile(markup(root=BASE_ROOT.replace('color-depth="16"', 'color-depth="12"')))
        self.assertIsNotNone(ir)
        item = _find(diags, "UI005")
        data = item.as_dict()
        self.assertEqual(
            set(data),
            {"severity", "code", "file", "line", "column", "path", "message", "hint"},
        )
        self.assertEqual(data["severity"], "error")
        self.assertEqual(data["file"], "<markup>")
        self.assertTrue(data["hint"])
        self.assertIn("error UI005:", item.format())

    def test_missing_file_raises_actionable_error(self) -> None:
        with self.assertRaises(AIUIError) as caught:
            ui_markup.parse_markup(ROOT / "does-not-exist.ui.xml")
        self.assertEqual(caught.exception.code, "E_NOT_FOUND")
        self.assertTrue(caught.exception.hint)

    def test_canonical_ir_hash_is_sha256(self) -> None:
        ir, _ = ui_markup.parse_markup(FIXTURE)
        digest = ui_markup.canonical_ir_hash(ir)
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertEqual(digest, ui_markup.canonical_ir_hash(ir))


class TestDeterminism(unittest.TestCase):
    def test_same_markup_yields_same_ir_hash(self) -> None:
        text = markup()
        first, _ = _compile(text)
        second, _ = _compile(text)
        self.assertEqual(ui_markup.canonical_ir_hash(first), ui_markup.canonical_ir_hash(second))
        self.assertEqual(first, second)

    def test_fixture_file_and_text_compile_identically(self) -> None:
        from_file, _ = ui_markup.parse_markup(FIXTURE)
        from_text, _ = _compile(FIXTURE.read_text(encoding="utf-8"), source_name="fixture")
        self.assertEqual(from_file, from_text)
        self.assertEqual(ui_markup.canonical_ir_hash(from_file), ui_markup.canonical_ir_hash(from_text))

    def test_markup_change_changes_hash(self) -> None:
        first, _ = _compile(markup())
        second, _ = _compile(markup(screen=DEFAULT_SCREEN.replace('text="Hi"', 'text="Hello"')))
        self.assertNotEqual(ui_markup.canonical_ir_hash(first), ui_markup.canonical_ir_hash(second))

    def test_fixture_hash_is_stable(self) -> None:
        first, _ = ui_markup.parse_markup(FIXTURE)
        second, _ = ui_markup.parse_markup(FIXTURE)
        self.assertEqual(ui_markup.canonical_ir_hash(first), ui_markup.canonical_ir_hash(second))


class TestValidMarkup(unittest.TestCase):
    def test_minimal_markup_compiles_without_errors(self) -> None:
        ir, diags = _compile(markup())
        self.assertFalse(diags.has_errors(), [d.format() for d in diags.errors])
        self.assertEqual(spec_mod.validate(ir).errors, [])
        self.assertEqual(ir["screens"][0]["root"]["children"][0]["id"], "home_content")

    def test_explicit_container_id_is_preserved(self) -> None:
        screen = DEFAULT_SCREEN.replace('<col pad="md" gap="md">', '<col id="home_content" pad="md" gap="md">')
        ir, diags = _compile(markup(screen=screen))
        self.assertFalse(diags.has_errors())
        self.assertEqual(ir["screens"][0]["root"]["children"][0]["id"], "home_content")

    def test_absolute_layout_children(self) -> None:
        screen = """      <abs id="panel" x="0" y="0" w="240" h="240">
        <label id="title" x="8" y="8" w="120" h="24" text="Hi"/>
      </abs>"""
        ir, diags = _compile(markup(screen=screen))
        self.assertFalse(diags.has_errors(), [d.format() for d in diags.errors])
        root_child = ir["screens"][0]["root"]["children"][0]
        self.assertEqual(root_child["layout"], {"type": "abs", "pos": [0, 0], "size": [240, 240]})
        self.assertEqual(root_child["children"][0]["layout"],
                         {"type": "abs", "pos": [8, 8], "size": [120, 24]})
        self.assertEqual(spec_mod.validate(ir).errors, [])

    def test_style_tokens_are_preserved(self) -> None:
        screen = DEFAULT_SCREEN.replace(
            'text="Hi" bind="value" prop="text" fmt="%d"',
            'text="Hi" bind="value" prop="text" fmt="%d" font="body" text-color="text" bg="bg" radius="card" pad="md"',
        )
        ir, diags = _compile(markup(screen=screen))
        self.assertFalse(diags.has_errors(), [d.format() for d in diags.errors])
        node = ir["screens"][0]["root"]["children"][0]["children"][0]
        self.assertEqual(
            node["style"],
            {"text_color": "text", "bg_color": "bg", "radius": "card", "pad_all": "md", "font": "body"},
        )


class TestInvalidCorpus(unittest.TestCase):
    """One focused case per stable error code (UI001..UI012), with positions."""

    def assert_code(self, text: str, code: str) -> tuple[dict | None, ui_markup.Diagnostics]:
        ir, diags = _compile(text)
        self.assertIn(code, _codes(diags), [d.format() for d in diags])
        return ir, diags

    # -- UI001 ---------------------------------------------------------
    def test_ui001_malformed_xml(self) -> None:
        text = '<ui version="1">\n  <theme>\n</ui>'
        ir, diags = _compile(text)
        self.assertIsNone(ir)
        item = _find(diags, "UI001")
        self.assertEqual(item.severity, "error")
        self.assertEqual(item.line, 3)
        self.assertGreaterEqual(item.column, 1)
        self.assertIn("malformed XML", item.message)

    # -- UI002 ---------------------------------------------------------
    def test_ui002_unknown_element(self) -> None:
        screen = DEFAULT_SCREEN.replace("</col>", '        <widget id="ghost"/>\n      </col>')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI002")
        item = _find(diags, "UI002")
        self.assertEqual((item.line, item.column), _position(text, "<widget"))
        self.assertEqual(item.path, "/screens/0/root/children/2")
        self.assertIn("unknown element", item.message)

    # -- UI003 ---------------------------------------------------------
    def test_ui003_unknown_attribute(self) -> None:
        screen = DEFAULT_SCREEN.replace('id="title"', 'id="title" bogus="1"')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI003")
        item = _find(diags, "UI003")
        self.assertEqual((item.line, item.column), _position(text, "bogus"))
        self.assertEqual(item.path, "/screens/0/root/children/0")

    def test_ui003_lvgl_pro_or_css_token(self) -> None:
        # LVGL Pro XML / CSS tokens are not part of AIUI-UI-MARKUP.
        screen = DEFAULT_SCREEN.replace('id="title"', 'id="title" border-radius="4"')
        _ir, diags = self.assert_code(markup(screen=screen), "UI003")
        self.assertIn("border-radius", _find(diags, "UI003").message)

    # -- UI004 ---------------------------------------------------------
    def test_ui004_missing_required_attribute(self) -> None:
        screen = DEFAULT_SCREEN.replace('id="go" ', "")
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI004")
        item = next(d for d in diags if d.code == "UI004" and "requires id" in d.message)
        self.assertEqual((item.line, item.column), _position(text, "<button"))
        self.assertIn("id", item.hint)

    def test_ui004_missing_root_attribute(self) -> None:
        text = markup(root=BASE_ROOT.replace('name="t" ', ""))
        _ir, diags = self.assert_code(text, "UI004")
        self.assertTrue(any("requires name" in d.message for d in diags if d.code == "UI004"))

    # -- UI005 ---------------------------------------------------------
    def test_ui005_invalid_value(self) -> None:
        text = markup(root=BASE_ROOT.replace('color-depth="16"', 'color-depth="12"'))
        _ir, diags = self.assert_code(text, "UI005")
        item = _find(diags, "UI005")
        self.assertEqual((item.line, item.column), _position(text, "color-depth"))
        self.assertIn("16, 24 or 32", item.message)

    def test_ui005_invalid_subject_init(self) -> None:
        text = markup().replace('type="int" init="5"', 'type="int" init="nope"')
        _ir, diags = self.assert_code(text, "UI005")
        self.assertIn("integer", " ".join(d.message for d in diags if d.code == "UI005"))

    # -- UI006 ---------------------------------------------------------
    def test_ui006_duplicate_node_id(self) -> None:
        screen = DEFAULT_SCREEN.replace('id="go"', 'id="title"')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI006")
        item = _find(diags, "UI006")
        self.assertEqual((item.line, item.column), _position(text, 'id="title"', occurrence=1))
        self.assertIn("duplicate node id", item.message)

    def test_ui006_duplicate_screen_id(self) -> None:
        screen = DEFAULT_SCREEN
        text = markup(screen=screen).replace(
            "</screens>",
            '    <screen id="home"><col pad="md"/></screen>\n  </screens>',
        )
        _ir, diags = self.assert_code(text, "UI006")
        self.assertTrue(any("duplicate screen id" in d.message for d in diags if d.code == "UI006"))

    def test_ui006_shared_contract_namespace(self) -> None:
        text = markup().replace(
            '<command name="GO"/>', '<command name="GO"/>\n    <command name="value"/>'
        )
        _ir, diags = self.assert_code(text, "UI006")
        self.assertTrue(any("duplicate contract name" in d.message for d in diags if d.code == "UI006"))

    # -- UI007 ---------------------------------------------------------
    def test_ui007_unknown_subject(self) -> None:
        screen = DEFAULT_SCREEN.replace('bind="value"', 'bind="ghost"')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI007")
        item = _find(diags, "UI007")
        self.assertEqual((item.line, item.column), _position(text, "bind=\"ghost\""))
        self.assertIn("unknown subject", item.message)

    def test_ui007_unknown_command(self) -> None:
        screen = DEFAULT_SCREEN.replace('cmd="GO"', 'cmd="NOPE"')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI007")
        self.assertTrue(any("unknown command" in d.message for d in diags if d.code == "UI007"))

    def test_ui007_unknown_theme_token(self) -> None:
        screen = DEFAULT_SCREEN.replace('id="title"', 'id="title" bg="ghost"')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI007")
        self.assertTrue(any("theme color token" in d.message for d in diags if d.code == "UI007"))
        self.assertEqual(_find(diags, "UI007").line, _position(text, "bg=\"ghost\"")[0])

    def test_ui007_unknown_asset(self) -> None:
        screen = DEFAULT_SCREEN.replace("</col>", '        <image id="pic" src="ghost" size="40 40"/>\n      </col>')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI007")
        self.assertTrue(any("unknown asset id" in d.message for d in diags if d.code == "UI007"))

    def test_ui007_unknown_widget_reference(self) -> None:
        text = markup().replace(
            '<expect subject="value" value="5"/>', '<tap widget="ghost"/>'
        )
        _ir, diags = self.assert_code(text, "UI007")
        self.assertTrue(any("unknown widget" in d.message for d in diags if d.code == "UI007"))

    def test_ui007_missing_theme_font_file(self) -> None:
        text = markup().replace(
            '<font name="body" builtin="Montserrat" size="16"/>',
            '<font name="body" file="assets/missing.woff" size="16"/>',
        )
        with tempfile.TemporaryDirectory() as tmp:
            _ir, diags = _compile(text, base_dir=tmp)
        self.assertIn("UI007", _codes(diags))
        self.assertTrue(any("font file not found" in d.message for d in diags if d.code == "UI007"))
        # Without a base directory no filesystem probing happens.
        _ir, diags_no_base = _compile(text)
        self.assertNotIn("UI007", _codes(diags_no_base))

    # -- UI008 ---------------------------------------------------------
    def test_ui008_space_evenly_has_no_ir_representation(self) -> None:
        screen = DEFAULT_SCREEN.replace(
            '<col pad="md" gap="md">', '<col pad="md" gap="md" align-main="space-evenly">'
        )
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI008")
        item = _find(diags, "UI008")
        self.assertEqual((item.line, item.column), _position(text, "align-main"))
        self.assertIn("space-evenly", item.message)

    def test_ui008_p1_components_syntax(self) -> None:
        _ir, diags = self.assert_code(markup(extra="\n  <components/>"), "UI008")
        self.assertTrue(any("P1" in d.message for d in diags if d.code == "UI008"))

    def test_ui008_p1_named_style(self) -> None:
        screen = DEFAULT_SCREEN.replace('<col pad="md" gap="md">', '<col style="card" pad="md" gap="md">')
        _ir, diags = self.assert_code(markup(screen=screen), "UI008")
        self.assertTrue(any("named styles" in d.message for d in diags if d.code == "UI008"))

    # -- UI009 ---------------------------------------------------------
    def test_ui009_multiple_screen_children(self) -> None:
        screen = '<col pad="md"/>\n      <col pad="md"/>'
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI009")
        item = _find(diags, "UI009")
        self.assertEqual((item.line, item.column), _position(text, "<col pad=\"md\"/>", occurrence=1))
        self.assertIn("exactly one direct child", item.message)

    def test_ui009_flex_with_absolute_coordinates(self) -> None:
        screen = DEFAULT_SCREEN.replace('<col pad="md" gap="md">', '<col pad="md" gap="md" x="0">')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI009")
        item = _find(diags, "UI009")
        self.assertEqual((item.line, item.column), _position(text, "x=\"0\""))

    # -- UI010 ---------------------------------------------------------
    def test_ui010_markup_version_mismatch(self) -> None:
        text = markup(root=BASE_ROOT.replace('version="1"', 'version="2"'))
        _ir, diags = self.assert_code(text, "UI010")
        item = _find(diags, "UI010")
        self.assertEqual((item.line, item.column), _position(text, "version"))
        self.assertIn("markup version", item.message)

    def test_ui010_lvgl_version_mismatch(self) -> None:
        text = markup(root=BASE_ROOT.replace('lvgl="9.5.0"', 'lvgl="9.6.0"'))
        _ir, diags = self.assert_code(text, "UI010")
        item = _find(diags, "UI010")
        self.assertIn("9.5.0", item.message)
        self.assertEqual((item.line, item.column), _position(text, "lvgl"))

    # -- UI011 ---------------------------------------------------------
    def test_ui011_widget_unsupported_attribute(self) -> None:
        screen = DEFAULT_SCREEN.replace('text="Hi"', 'text="Hi" value="3"')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI011")
        item = _find(diags, "UI011")
        self.assertEqual((item.line, item.column), _position(text, "value=\"3\""))
        self.assertIn("not supported on <label>", item.message)

    def test_ui011_widget_unsupported_event(self) -> None:
        screen = DEFAULT_SCREEN.replace(
            'prop="text" fmt="%d"', 'prop="text" fmt="%d" cmd="GO" on="long-press"'
        )
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI011")
        self.assertTrue(any("cannot emit" in d.message for d in diags if d.code == "UI011"))

    def test_ui011_leaf_cannot_contain_children(self) -> None:
        screen = DEFAULT_SCREEN.replace(
            "</col>", '        <label id="outer" text="x"><label id="inner" text="y"/></label>\n      </col>'
        )
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI011")
        self.assertTrue(any("cannot contain children" in d.message for d in diags if d.code == "UI011"))

    # -- UI012 ---------------------------------------------------------
    def test_ui012_duplicate_section(self) -> None:
        extra = '\n  <subjects>\n    <subject name="extra" type="int" init="1"/>\n  </subjects>'
        text = markup(extra=extra)
        _ir, diags = self.assert_code(text, "UI012")
        item = _find(diags, "UI012")
        self.assertEqual((item.line, item.column), _position(text, "<subjects>", occurrence=1))
        self.assertIn("duplicate <subjects>", item.message)

    def test_ui012_node_with_cmd_and_event(self) -> None:
        screen = DEFAULT_SCREEN.replace('cmd="GO"', 'cmd="GO" event="SET"')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI012")
        self.assertTrue(any("both cmd= and event=" in d.message for d in diags if d.code == "UI012"))

    def test_ui012_rule_value_and_value_from(self) -> None:
        extra = (
            '\n  <rules>\n    <rule on="cmd:GO">\n'
            '      <set target="value" op="set" value="1" value-from="arg"/>\n'
            "    </rule>\n  </rules>"
        )
        text = markup(extra=extra)
        _ir, diags = self.assert_code(text, "UI012")
        item = _find(diags, "UI012")
        self.assertEqual((item.line, item.column), _position(text, "value-from"))

    # -- warning: literal style token bypass ---------------------------
    def test_ui030_literal_style_is_a_warning(self) -> None:
        screen = DEFAULT_SCREEN.replace('id="title"', 'id="title" bg="#ff0000"')
        text = markup(screen=screen)
        _ir, diags = self.assert_code(text, "UI030")
        self.assertFalse(diags.has_errors(), [d.format() for d in diags.errors])
        item = _find(diags, "UI030")
        self.assertEqual(item.severity, "warning")
        self.assertEqual((item.line, item.column), _position(text, "bg=\"#ff0000\""))


class TestRecoveryAndPositions(unittest.TestCase):
    def test_unknown_element_does_not_abort_compilation(self) -> None:
        screen = DEFAULT_SCREEN.replace("</col>", '        <widget id="ghost"/>\n      </col>')
        ir, diags = _compile(markup(screen=screen))
        self.assertTrue(diags.has_errors())
        self.assertIsNotNone(ir)
        # The remaining nodes still compiled, so callers can show a best effort.
        self.assertEqual(ir["screens"][0]["root"]["children"][0]["id"], "home_content")

    def test_multiple_diagnostics_are_ordered_and_positioned(self) -> None:
        text = (
            markup()
            .replace('color-depth="16"', 'color-depth="12"')
            .replace('id="title"', 'id="title" bogus="1"')
            .replace('cmd="GO"', 'cmd="NOPE"')
        )
        _ir, diags = _compile(text)
        self.assertGreaterEqual(len(diags.errors), 3)
        for item in diags.errors:
            self.assertGreaterEqual(item.line, 1)
            self.assertGreaterEqual(item.column, 1)
            self.assertTrue(item.path.startswith("/"))
            self.assertTrue(item.message)
        self.assertEqual(_find(diags, "UI005").line, _position(text, "color-depth")[0])
        self.assertEqual(_find(diags, "UI003").line, _position(text, "bogus")[0])


if __name__ == "__main__":
    unittest.main()
