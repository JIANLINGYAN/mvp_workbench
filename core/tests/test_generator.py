import tempfile
import unittest
from pathlib import Path

from core.adapters.aidogui import AIDOGUIAdapter
from core.arch_check import check_generated, check_runtime
from core.generator import USER_BEGIN, Generator
from core.ir.model import DisplayBind, Field, IRProject
from core.packager import export_bundle
from core.project import Project

ROOT = Path(__file__).resolve().parents[2]
IMPORT = ROOT / "engine" / "ui_import"


def _ir(name="ComplexHMI"):
    return AIDOGUIAdapter().convert(IMPORT / name, name)


class TestRuntimeArchitecture(unittest.TestCase):
    def test_pure_c_layers_are_lvgl_free(self):
        self.assertEqual(check_runtime(), [], "dependency-direction violation")


class TestGenerator(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wb_test_")
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_generates_full_skeleton(self):
        ir = _ir()
        result = Generator(ir).generate(self.out, ui_tree=IMPORT / "ComplexHMI")
        expected = {
            "app_cmd.h", "app_cmd.c", "app_model.h", "app_model.c",
            "app_nav_table.c", "app_edges.c", "view_bind.c", "view_apply.c",
            "view_display.h", "view_display.c",
            "ui_overrides.h", "ui_overrides.c", "mvp_meta.json",
            "transitions.csv", "custom/custom.c",
        }
        got = set(result.written) | set(result.kept)
        self.assertTrue(expected.issubset(got), f"missing: {expected - got}")
        self.assertEqual(check_generated(self.out), [])
        meta = (self.out / "mvp_meta.json").read_text(encoding="utf-8")
        self.assertIn("widget_classes", meta)

    def test_display_binds_generate_view_code(self):
        """displayBinds (model field -> widget) must reach the generated C."""
        ir = _ir()
        screen = ir.screens[0]
        label = next((w for w in screen.widgets if w.type == "label"), None)
        self.assertIsNotNone(label)
        ir.display_binds.append(
            DisplayBind(screen=screen.id, widget=label.id, field="my_field",
                       prop="text")
        )
        ir.fields.append(Field(name="my_field", ctype="string", init=""))
        Generator(ir).generate(self.out)
        text = (self.out / "view_display.c").read_text(encoding="utf-8")
        self.assertIn("lv_label_set_text(", text)
        self.assertIn("my_field", text)
        # The user hook stays untouched: it is a separate file.
        apply_text = (self.out / "view_apply.c").read_text(encoding="utf-8")
        self.assertIn("void view_apply(", apply_text)
        self.assertNotIn("lv_label_set_text(", apply_text)

    def test_generated_c_is_ascii_only(self):
        Generator(_ir()).generate(self.out)
        for p in self.out.glob("*.c"):
            self.assertTrue(p.read_bytes().isascii(), f"non-ASCII in {p.name}")
        for p in self.out.glob("*.h"):
            self.assertTrue(p.read_bytes().isascii(), f"non-ASCII in {p.name}")

    def test_user_blocks_are_never_overwritten(self):
        ir = _ir()
        Generator(ir).generate(self.out)
        target = self.out / "app_model.c"
        self.assertIn(USER_BEGIN, target.read_text(encoding="utf-8"))
        target.write_text(target.read_text(encoding="utf-8").replace(
            "(void)m; (void)cmd; (void)from; (void)to;", "/* HANDWRITTEN */"),
            encoding="utf-8")
        result = Generator(ir).generate(self.out)
        self.assertIn("app_model.c", result.kept)
        self.assertIn("/* HANDWRITTEN */", target.read_text(encoding="utf-8"))

    def test_user_block_survives_but_generated_part_refreshes(self):
        """The user block is preserved; the generated part still tracks the IR.

        Freezing the whole file used to leave app_model.c with a stale screen
        enum after the IR gained a screen.
        """
        ir = _ir()
        Generator(ir).generate(self.out)
        target = self.out / "app_model.c"
        target.write_text(target.read_text(encoding="utf-8").replace(
            "(void)m; (void)cmd; (void)from; (void)to;", "/* HANDWRITTEN */"),
            encoding="utf-8")
        before = target.read_text(encoding="utf-8")

        ir2 = _ir()
        ir2.project = "ComplexHMI2"
        # Move the bootstrap screen: app_model.c must follow the IR.
        ir2.screens[0].bootstrap = False
        ir2.screens[1].bootstrap = True
        Generator(ir2).generate(self.out)

        after = target.read_text(encoding="utf-8")
        self.assertIn("/* HANDWRITTEN */", after, "user block was lost")
        self.assertRegex(after, r"m->screen = APP_SCREEN_\w+;")
        self.assertNotEqual(before, after)

    def test_view_apply_user_block_is_carried_over(self):
        ir = _ir()
        Generator(ir).generate(self.out)
        target = self.out / "view_apply.c"
        target.write_text(target.read_text(encoding="utf-8").replace(
            "    (void)m;", "    (void)m; /* MY-BINDING */"),
            encoding="utf-8")
        Generator(ir).generate(self.out)
        self.assertIn("/* MY-BINDING */", target.read_text(encoding="utf-8"))

    def test_ui_finetuning_becomes_overrides(self):
        ir = _ir("WATCH")
        screen = ir.screens[0]
        target = next((w for w in screen.widgets if w.id != "root"), None)
        self.assertIsNotNone(target)
        target.props["x"] = (target.source_props.get("x", 0) or 0) + 37
        label = next((w for s in ir.screens for w in s.widgets
                      if w.type == "label"), None)
        if label:
            label.props["text"] = "Hello 中文"
        Generator(ir).generate(self.out)
        text = (self.out / "ui_overrides.c").read_text(encoding="utf-8")
        self.assertIn("lv_obj_set_x(", text)
        if label:
            self.assertIn("lv_label_set_text(", text)
        self.assertTrue((self.out / "ui_overrides.c").read_bytes().isascii())

    def test_invalid_ir_is_rejected(self):
        ir = _ir()
        ir.screens = []
        with self.assertRaises(ValueError):
            Generator(ir).generate(self.out)


class TestBundle(unittest.TestCase):
    def test_bundle_is_self_contained(self):
        name = "BundleSmoke"
        ir = _ir("SnakeHandheld")
        ir.project = name
        with tempfile.TemporaryDirectory(prefix="wb_bundle_") as tmp:
            base = Path(tmp)
            project = Project(name, base / name)
            project.root.mkdir(parents=True)
            project.mvp_dir.mkdir()
            project.ui_dir.mkdir()
            ir.save(project.ir_path)
            Generator(ir).generate(project.mvp_dir)
            info = export_bundle(project, base / "dist")
            bundle = Path(info["bundle"])
            self.assertTrue((bundle / "lvgl" / "lvgl.h").is_file())
            self.assertTrue((bundle / "CMakeLists.txt").is_file())
            self.assertTrue((bundle / "manifest.json").is_file())
            self.assertTrue((bundle / "README.txt").is_file())
            self.assertTrue((bundle / "runtime" / "mvp_presenter.c").is_file())
            self.assertTrue((bundle / "mvp" / "app_model.h").is_file())
            self.assertEqual(info["manifest"]["source_tool"], "aidogui")


if __name__ == "__main__":
    unittest.main()
