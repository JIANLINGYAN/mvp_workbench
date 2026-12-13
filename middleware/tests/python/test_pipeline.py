"""Full generation/build/test/verify pipeline (needs the C toolchain).

Run with AIUI_TEST_TOOLCHAIN=1; the default unit suite stays fast and portable.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import build as build_mod  # noqa: E402
from aiui import gen as gen_mod  # noqa: E402
from aiui import verify as verify_mod  # noqa: E402
from aiui.paths import COMPONENT_ROOT, Project  # noqa: E402

FIXTURE = ROOT / "test_examples" / "demo-2s"


def toolchain_available() -> bool:
    try:
        build_mod.cmake()
        build_mod.compiler()
        build_mod.lvgl_dir(Project.at(FIXTURE))
        return True
    except Exception:  # noqa: BLE001
        return False


@unittest.skipUnless(os.environ.get("AIUI_TEST_TOOLCHAIN") and toolchain_available(), "set AIUI_TEST_TOOLCHAIN=1")
class TestPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="aiui-pipeline-")
        self.root = Path(self.tmp) / "demo-2s"
        shutil.copytree(FIXTURE, self.root)
        self.project = Project.at(self.root)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_generate_build_test_verify(self) -> None:
        gen_mod.generate(self.project, force=True)
        build = build_mod.build(self.project, clean=True)
        self.assertTrue(build["ok"])
        self.assertTrue(Path(build["sim"]).is_file())
        tests = build_mod.run_tests(self.project)
        self.assertTrue(tests["ok"], tests)
        report = verify_mod.verify(self.project, rebuild=False)
        self.assertTrue(report["ok"], report.get("failures"))
        self.assertEqual(len(report["screens"]), 3)
        for screen in report["screens"]:
            self.assertGreaterEqual(screen["structure"]["f1"], 0.95)
        self.assertLess(report["leak"]["delta"], 4096)
        self.assertTrue((Path(report["report_dir"]) / "report.html").is_file())


if __name__ == "__main__":
    unittest.main()
