"""Stable ids + safe incremental generation."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import gen as gen_mod  # noqa: E402
from aiui import ids as idlock  # noqa: E402
from aiui.paths import Project  # noqa: E402


class TestStableIds(unittest.TestCase):
    def test_existing_ids_do_not_move(self) -> None:
        tmp = tempfile.mkdtemp(prefix="aiui-ids-")
        try:
            project = Project.at(Path(tmp))
            project.ensure_layout()
            spec = {"subjects": [{"name": "alpha"}, {"name": "beta"}],
                    "commands": [{"name": "UP"}], "events": [{"name": "EV"}],
                    "screens": [{"id": "home"}]}
            lock1 = idlock.assign(project, spec)
            self.assertEqual(lock1["subjects"], {"alpha": 0, "beta": 1})
            contract = {"subjects": spec["subjects"], "commands": spec["commands"], "events": spec["events"]}
            idlock.decorate_contract(contract, spec, lock1)
            self.assertEqual([x["id"] for x in contract["subjects"]], [0, 1])

            spec2 = {"subjects": [{"name": "aardvark"}, {"name": "alpha"}, {"name": "beta"}],
                     "commands": spec["commands"], "events": spec["events"], "screens": spec["screens"]}
            lock2 = idlock.assign(project, spec2)
            self.assertEqual(lock2["subjects"]["alpha"], 0)
            self.assertEqual(lock2["subjects"]["beta"], 1)
            self.assertEqual(lock2["subjects"]["aardvark"], 2)
            contract2 = {"subjects": spec2["subjects"], "commands": spec2["commands"], "events": spec2["events"]}
            idlock.decorate_contract(contract2, spec2, lock2)
            self.assertEqual([x["id"] for x in contract2["subjects"]], [0, 1, 2])

            # Removing beta keeps its id reserved and leaves alpha/aardvark stable.
            spec3 = {"subjects": [{"name": "alpha"}, {"name": "aardvark"}],
                     "commands": spec["commands"], "events": spec["events"], "screens": spec["screens"]}
            lock3 = idlock.assign(project, spec3)
            contract3 = {"subjects": spec3["subjects"], "commands": spec3["commands"], "events": spec3["events"]}
            idlock.decorate_contract(contract3, spec3, lock3)
            by_name = {x.get("removed_name"): x["id"] for x in contract3["subjects"] if x.get("removed_name")}
            self.assertEqual(by_name.get("beta"), 1)
            self.assertEqual([x["id"] for x in contract3["subjects"]], [0, 1, 2])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestSafeGen(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="aiui-inc-")
        self.root = Path(self.tmp) / "demo-2s"
        shutil.copytree(ROOT / "test_examples" / "demo-2s", self.root)
        self.project = Project.at(self.root)
        gen_mod.generate(self.project, force=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_second_gen_is_a_noop_and_keeps_mtime(self) -> None:
        target = self.root / "ui" / "src" / "screens" / "home.c"
        before = target.stat().st_mtime_ns
        report = gen_mod.generate(self.project)
        self.assertTrue(report["ok"])
        self.assertEqual(target.stat().st_mtime_ns, before)

    def test_modified_generated_file_is_a_conflict(self) -> None:
        target = self.root / "ui" / "src" / "screens" / "home.c"
        target.write_text(target.read_text() + "\n/* local */\n", encoding="utf-8")
        with self.assertRaises(Exception) as ctx:
            gen_mod.generate(self.project)
        self.assertEqual(getattr(ctx.exception, "code", None), "E_GENERATED_MODIFIED")
        plan = gen_mod.generate(self.project, plan=True)
        self.assertTrue(plan["conflicts"])
        self.assertIn("ui/src/screens/home.c", plan["conflicts"][0]["path"])

    def test_force_and_new_modes(self) -> None:
        target = self.root / "ui" / "src" / "screens" / "home.c"
        original = target.read_text()
        target.write_text(original + "\n/* local */\n", encoding="utf-8")
        report = gen_mod.generate(self.project, new_mode=True)
        self.assertTrue((self.root / "ui" / "src" / "screens" / "home.c.new").is_file())
        gen_mod.generate(self.project, force=True)
        self.assertNotIn("/* local */", target.read_text())

    def test_per_screen_files_are_independent_units(self) -> None:
        screens = sorted((self.root / "ui" / "src" / "screens").glob("*.c"))
        self.assertEqual([p.name for p in screens], ["home.c", "settings.c"])
        self.assertTrue((self.root / "ui" / "src" / "ui_screens.c").is_file())
        self.assertTrue((self.root / "ui" / "src" / "review_panel_gen.c").is_file())


if __name__ == "__main__":
    unittest.main()
