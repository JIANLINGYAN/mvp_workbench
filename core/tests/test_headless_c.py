"""Compile and run the pure-C presenter unit test against generated IR output.

This proves Model/Presenter/Domain can be built and tested with a plain C
compiler: no LVGL headers, no ui.h, no SDL, no imported UI tree.
"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from core.adapters.aidogui import AIDOGUIAdapter
from core.generator import Generator
from core.layout import relpath

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "engine" / "app" / "runtime"
TESTS = ROOT / "engine" / "tests"


def _gcc() -> str:
    for candidate in (
        ROOT / "toolchain" / "mingw64" / "bin" / "gcc.exe",
        ROOT / "toolchain" / "mingw64" / "bin" / "gcc",
    ):
        if candidate.is_file():
            return str(candidate)
    return "gcc"


class TestHeadlessPresenter(unittest.TestCase):
    def test_presenter_compiles_without_lvgl(self):
        gcc = _gcc()
        try:
            subprocess.run([gcc, "--version"], capture_output=True, timeout=20, check=True)
        except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
            self.skipTest("no C compiler available")

        ir = AIDOGUIAdapter().convert(ROOT / "engine/ui_import/WATCH", "WATCH")
        with tempfile.TemporaryDirectory(prefix="wb_headless_") as tmp:
            mvp = Path(tmp)
            user = mvp / "user"
            Generator(ir).generate(mvp, user_dir=user)
            exe = mvp / ("test_presenter.exe" if os.name == "nt" else "test_presenter")
            layer_includes = [f"-I{mvp / layer}" for layer in
                              ("domain", "model", "presenter", "view")]
            cmd = [
                gcc, "-std=c11", "-DMVP_HEADLESS", "-Wall", "-Wextra",
                f"-I{mvp}", f"-I{user}", *layer_includes,
                f"-I{RUNTIME}", f"-I{TESTS}",
                str(RUNTIME / "mvp_domain.c"),
                str(RUNTIME / "mvp_presenter.c"),
                str(mvp / relpath("app_cmd.c")),
                str(mvp / relpath("app_model.c")),
                str(mvp / relpath("app_edges.c")),
                str(user / "app_model_hooks.c"),
                str(TESTS / "presenter_stubs.c"),
                str(TESTS / "test_presenter_headless.c"),
                "-o", str(exe),
            ]
            build = subprocess.run(cmd, cwd=ROOT, capture_output=True,
                                   text=True, errors="replace", timeout=180)
            self.assertEqual(build.returncode, 0,
                             "headless C build failed:\n" + build.stdout + build.stderr)
            self.assertNotIn("lvgl.h", build.stderr + build.stdout)

            env = dict(os.environ)
            env["PATH"] = str(Path(gcc).parent) + os.pathsep + env.get("PATH", "")
            run = subprocess.run([str(exe)], cwd=mvp, env=env, capture_output=True,
                                  text=True, errors="replace", timeout=60)
            self.assertEqual(run.returncode, 0,
                             "headless C test failed:\n" + run.stdout + run.stderr)
            self.assertIn("ALL PASS", run.stdout)


if __name__ == "__main__":
    unittest.main()
