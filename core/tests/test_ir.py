import json
import unittest
from pathlib import Path

from core.adapters.aidogui import AIDOGUIAdapter
from core.ir.model import (IRProject, Widget, load_widget_registry,
                           normalize_widget_class)
from core.io_generator import merge_io_contract

ROOT = Path(__file__).resolve().parents[2]
IMPORT = ROOT / "engine" / "ui_import"


class TestAdapter(unittest.TestCase):
    def test_all_bundled_exports_convert_to_valid_ir(self):
        adapter = AIDOGUIAdapter()
        dirs = [p for p in sorted(IMPORT.iterdir()) if p.is_dir() and adapter.detect(p)]
        self.assertTrue(dirs, "no AIDOGUI exports found for regression")
        for p in dirs:
            with self.subTest(export=p.name):
                ir = adapter.convert(p, p.name)
                self.assertGreater(len(ir.screens), 0)
                self.assertEqual(ir.validate(), [], f"{p.name}: {ir.validate()}")
                self.assertTrue(ir.bootstrap in ir.screen_ids)
                self.assertTrue(all(w.source_props == w.props
                                   for s in ir.screens for w in s.widgets))

    def test_gui_guider_adapter_is_interface_only(self):
        from core.adapters.guider import GuiGuiderAdapter
        from core.adapters.base import UnsupportedSourceError
        self.assertEqual(GuiGuiderAdapter.name, "guider")
        with self.assertRaises(UnsupportedSourceError):
            GuiGuiderAdapter().convert(IMPORT / "WATCH", "WATCH")


class TestIRModel(unittest.TestCase):
    def test_schema_and_registry_exist(self):
        schema = json.loads((ROOT / "core/ir/schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["ir_version"]["const"], 1)
        reg = load_widget_registry()
        self.assertIn("button", reg["types"])
        self.assertEqual(normalize_widget_class("lv_btn_create"), "button")
        self.assertEqual(normalize_widget_class("img"), "image")

    def test_roundtrip_preserves_everything(self):
        ir = AIDOGUIAdapter().convert(IMPORT / "WATCH", "WATCH")
        raw = json.dumps(ir.to_dict(), ensure_ascii=False)
        again = IRProject.from_dict(json.loads(raw))
        self.assertEqual(again.to_dict(), ir.to_dict())

    def test_overrides_only_track_changed_props(self):
        w = Widget(id="btn_a", type="button", props={"x": 10, "w": 80},
                   source_props={"x": 10, "w": 80})
        self.assertEqual(w.overrides(), {})
        w.props["x"] = 25
        self.assertEqual(w.overrides(), {"x": 25})

    def test_referential_validation(self):
        ir = AIDOGUIAdapter().convert(IMPORT / "WATCH", "WATCH")
        ir.flows[0].to = "this_screen_does_not_exist"
        self.assertTrue(any("flow.to" in e for e in ir.validate()))

    def test_io_contract_migration(self):
        ir = AIDOGUIAdapter().convert(IMPORT / "ComplexHMI", "ComplexHMI")
        io_path = ROOT / "projects" / "ComplexHMI" / "io.json"
        if not io_path.is_file():
            self.skipTest("legacy io.json not present")
        io = json.loads(io_path.read_text(encoding="utf-8"))
        merge_io_contract(ir, io)
        self.assertEqual(ir.validate(), [])
        self.assertGreater(len(ir.fields), 0)
        self.assertEqual(ir.to_io_contract()["version"], 2)


if __name__ == "__main__":
    unittest.main()
