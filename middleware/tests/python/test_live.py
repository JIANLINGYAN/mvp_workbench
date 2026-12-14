"""Real data-driven live-session tests (compile -> ui.bin -> sim -> hot reload).

Gated by ``AIUI_TEST_TOOLCHAIN=1`` because they build the sandbox simulator
(gcc + CMake + SDL2 + LVGL 9.5.0) and run it headless through the pipe protocol.
No browser, no network, no writes outside the project sandbox.

What this pins (workstream D):

  * A->B -> C loader -> real LVGL widget tree inside the generic SDL host;
  * CMD/EVENT/TAP/SET/STATE/SCREEN pipe commands reach the real presenter;
  * SNAP writes a real 240x240 frame under ``design/shots/``;
  * editing one markup attribute hot-reloads the running sim
    (``aiui_ui_reload`` + destroy/recreate the view) in well under 100 ms with
    the subject state and current screen preserved;
  * bad markup keeps the last good UI;
  * reloads do not leak (LVGL heap stays flat) and touch nothing outside
    ``.aiui/live/`` / ``design/shots|traces``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GENERATOR = ROOT / "middleware" / "generator"
FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"
LVGL = ROOT / "tools" / "opt" / "lvgl-9.5.0" / "lvgl.h"
GCC = ROOT / "tools" / "bin" / "gcc"
CMAKE = ROOT / "tools" / "bin" / "cmake"

if str(GENERATOR) not in sys.path:
    sys.path.insert(0, str(GENERATOR))

from aiui import live  # noqa: E402

TOOLCHAIN = os.environ.get("AIUI_TEST_TOOLCHAIN") == "1"
HAVE_TOOLCHAIN = TOOLCHAIN and LVGL.is_file() and GCC.is_file() and CMAKE.is_file()
SKIP = None if HAVE_TOOLCHAIN else (
    "set AIUI_TEST_TOOLCHAIN=1 and run middleware/tooling/scripts/bootstrap.sh"
    " (needs gcc + cmake + SDL2 + LVGL 9.5.0)"
)

ALLOWED_WRITES = (".aiui/live/", "design/shots/", "design/traces/")
SETTINGS_TITLE = '<label id="settings_title" text="Settings"'


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _project_snapshot(root: Path) -> dict[str, str]:
    """sha256 of every file that is *not* inside an allowed live-write dir."""
    out: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if any(rel == prefix.rstrip("/") or rel.startswith(prefix) for prefix in ALLOWED_WRITES):
            continue
        out[rel] = _sha(path.read_bytes())
    return out


@unittest.skipIf(SKIP is not None, SKIP or "")
class LiveRealSimTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="aiui-live-real-"))
        shutil.copy(FIXTURE, cls.tmp / "app.ui.xml")
        cls.markup = cls.tmp / "app.ui.xml"
        cls.original = cls.markup.read_text(encoding="utf-8")
        cls.benchmark: dict[str, object] = {}
        started = time.perf_counter()
        cls.runner = live.LiveRunner(cls.tmp)
        cls.runner.start()
        cls.benchmark["cold_start_ms"] = int((time.perf_counter() - started) * 1000)

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls.runner.close()
        finally:
            if cls.benchmark:
                print(f"\n[live] benchmark: {json.dumps(cls.benchmark, sort_keys=True)}")
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self) -> None:
        # every test starts on home with the original markup on disk
        current = self.markup.read_text(encoding="utf-8") if self.markup.is_file() else ""
        if current != self.original:
            self.markup.write_text(self.original, encoding="utf-8")
            result = self.runner.reload(reason="test-setup")
            self.assertTrue(result["ok"], result)
        self.runner.send("cmd", "GO_HOME")
        self.runner.send("event", "TEMP_SET", 21)
        self.runner.send("event", "BRIGHTNESS_SET", 70)

    # -- 1. sandbox + real sim ------------------------------------------
    def test_01_sandbox_and_sim_start(self) -> None:
        self.assertTrue(self.runner.sim_info()["running"])
        status = self.runner.status()
        self.assertEqual(status["screens"], ["home", "settings"])
        self.assertEqual(status["screen"], "home")
        self.assertEqual(status["subjects"]["target_c"], 21)
        self.assertEqual(status["subjects"]["brightness"], 70)
        self.assertEqual(status["reload"]["count"], 0)

        sandbox = self.tmp / ".aiui" / "live"
        self.assertTrue((sandbox / "ui.bin").is_file())
        self.assertTrue((sandbox / "ui.ir.json").is_file())
        self.assertTrue((sandbox / "build" / live.SIM_TARGET).is_file())
        self.assertTrue((sandbox / "contract" / "gen" / "aiui" / "contract_gen.c").is_file())
        # A+B determinism: the sandbox bin is exactly B(serialize(A(markup)))
        ir, diags = live.ui_markup.compile_markup(self.original, source_name="app.ui.xml")
        self.assertFalse([d for d in diags if d.severity == "error"])
        self.assertEqual(_sha(live.ui_bin.serialize(ir)), _sha((sandbox / "ui.bin").read_bytes()))

    # -- 2. pipe commands -> real LVGL/widgets/presenter ------------------
    def test_02_send_cmd_tap_event_set(self) -> None:
        self.assertEqual(self.runner.send("cmd", "TEMP_UP")["subjects"]["target_c"], 22)
        self.assertEqual(self.runner.send("cmd", "TEMP_DOWN")["subjects"]["target_c"], 21)
        self.assertEqual(self.runner.send("tap", "btn_plus")["subjects"]["target_c"], 22)
        self.assertEqual(self.runner.send("tap", "btn_minus")["subjects"]["target_c"], 21)
        self.assertEqual(self.runner.send("event", "TEMP_SET", 27)["subjects"]["target_c"], 27)
        self.assertEqual(self.runner.send("event", "TEMP_SENSOR", 99)["subjects"]["target_c"], 30)

        state = self.runner.send("set", "temp_slider", 25)
        self.assertEqual(state["subjects"]["target_c"], 25)
        widgets = {w["name"]: w for w in self.runner.tree()["screens"][0]["widgets"]}
        self.assertEqual(widgets["temp_value"].get("text"), "25°C")

        self.assertEqual(self.runner.send("cmd", "GO_SETTINGS")["screen"], "settings")
        self.assertEqual(self.runner.send("tap", "btn_back")["screen"], "home")
        self.assertEqual(self.runner.send("state", "child_lock", "true")["subjects"]["child_lock"], True)

    # -- 3. real frame ----------------------------------------------------
    def test_03_shot_is_a_real_png(self) -> None:
        self.runner.send("cmd", "GO_SETTINGS")
        shot = self.runner.shot("live_settings", screen="settings")
        self.assertTrue(shot["ok"])
        self.assertIn("design/shots/", shot["file"])
        target = self.tmp / shot["file"]
        self.assertTrue(target.is_file())
        self.assertEqual((shot["width"], shot["height"]), (240, 240))
        self.assertEqual(shot["sha256"], _sha(target.read_bytes()))
        data = target.read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.runner.send("cmd", "GO_HOME")

    # -- 4. attribute edit -> hot reload, state + screen preserved --------
    def test_04_attribute_edit_hot_reload(self) -> None:
        self.runner.send("event", "TEMP_SET", 24)
        self.runner.send("cmd", "GO_SETTINGS")
        before = self.runner.state()
        self.assertEqual(before["screen"], "settings")
        self.assertEqual(before["subjects"]["target_c"], 24)

        old_bin = _sha(self.runner.artifacts.blob)
        started = time.perf_counter()
        self.markup.write_text(
            self.original.replace(SETTINGS_TITLE, '<label id="settings_title" text="Settings!"'),
            encoding="utf-8",
        )
        result = self.runner.reload()
        wall_ms = (time.perf_counter() - started) * 1000
        self.assertTrue(result["ok"], result)
        self.assertFalse(result["sources_changed"])  # UI only: no C rebuild
        self.assertLess(result["reload"]["last_ms"], live.RELOAD_BUDGET_MS, result)
        self.assertLess(wall_ms, live.RELOAD_BUDGET_MS, f"wall {wall_ms:.1f} ms")

        after = self.runner.state()
        self.assertEqual(after["screen"], "settings")
        self.assertEqual(after["subjects"]["target_c"], 24)
        self.assertNotEqual(_sha(self.runner.artifacts.blob), old_bin)
        widgets = {w["name"]: w for w in self.runner.tree()["screens"][0]["widgets"]}
        self.assertEqual(widgets["settings_title"].get("text"), "Settings!")

        self.benchmark["reload_budget_ms"] = live.RELOAD_BUDGET_MS
        self.benchmark["attribute_reload_ms"] = result["reload"]["last_ms"]
        self.benchmark["attribute_reload_wall_ms"] = round(wall_ms, 1)
        self.assertLess(self.benchmark["attribute_reload_ms"], live.RELOAD_BUDGET_MS)
        self.runner.send("cmd", "GO_HOME")

    # -- 5. bad markup keeps the last good UI -----------------------------
    def test_05_bad_markup_keeps_last_good_ui(self) -> None:
        self.runner.send("event", "TEMP_SET", 23)
        self.runner.send("cmd", "GO_SETTINGS")
        good_bin = _sha(self.runner.artifacts.blob)

        self.markup.write_text(self.original.replace("</ui>", ""), encoding="utf-8")
        result = self.runner.reload()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "LIVE_COMPILE")
        self.assertTrue(result["last_good"])
        self.assertEqual(result["reload"]["ok"], False)

        # old UI, old bin, old state, old screen all still there
        self.assertEqual(_sha(self.runner.artifacts.blob), good_bin)
        state = self.runner.state()
        self.assertEqual(state["screen"], "settings")
        self.assertEqual(state["subjects"]["target_c"], 23)
        widgets = {w["name"]: w for w in self.runner.tree()["screens"][0]["widgets"]}
        self.assertEqual(widgets["settings_title"].get("text"), "Settings")

        # a good edit after the failure recovers without a restart
        self.markup.write_text(self.original, encoding="utf-8")
        self.assertTrue(self.runner.reload()["ok"])
        self.assertEqual(self.runner.state()["screen"], "settings")
        self.runner.send("cmd", "GO_HOME")

    # -- 6. writes stay inside the sandbox / shots -----------------------
    def test_06_no_writes_outside_sandbox(self) -> None:
        before = _project_snapshot(self.tmp)
        self.runner.send("event", "TEMP_SET", 26)
        self.assertTrue(self.runner.reload()["ok"])
        self.runner.shot("live_write_check")
        after = _project_snapshot(self.tmp)
        self.assertEqual(before, after)
        # the sandbox and the shot live in the allowed places only
        self.assertTrue((self.tmp / ".aiui" / "live" / "ui.bin").is_file())
        self.assertTrue((self.tmp / "design" / "shots" / "live_write_check.png").is_file())

    # -- 7. reload loop: no leak, frames still valid ---------------------
    def test_07_reload_loop_is_stable(self) -> None:
        self.runner.send("event", "TEMP_SET", 24)
        for _ in range(2):
            self.runner.reload()
        baseline = self.runner.perf()["heap_free"]
        times: list[int] = []
        for _ in range(8):
            result = self.runner.reload()
            self.assertTrue(result["ok"], result)
            times.append(result["reload"]["last_ms"])
        after = self.runner.perf()["heap_free"]
        self.assertGreaterEqual(after, baseline - 64 * 1024, f"heap dropped {baseline - after}")
        self.assertEqual(self.runner.state()["subjects"]["target_c"], 24)
        self.benchmark["reload_ms_median"] = statistics.median(times)
        self.benchmark["reload_ms_max"] = max(times)
        self.assertLess(max(times), live.RELOAD_BUDGET_MS, times)

    # -- 8. schema/presenter change: rebuild + restart, state replayed ---
    def test_08_contract_change_rebuilds_and_preserves_state(self) -> None:
        self.runner.send("event", "TEMP_SET", 25)
        self.runner.send("cmd", "GO_SETTINGS")
        edited = self.original.replace('max="30"', 'max="35"')
        self.markup.write_text(edited, encoding="utf-8")
        started = time.perf_counter()
        result = self.runner.reload()
        build_ms = int((time.perf_counter() - started) * 1000)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["sources_changed"])  # schema is compiled into C
        state = self.runner.state()
        self.assertEqual(state["screen"], "settings")
        self.assertEqual(state["subjects"]["target_c"], 25)
        # the new range from the new schema is live
        self.assertEqual(self.runner.send("event", "TEMP_SENSOR", 99)["subjects"]["target_c"], 35)
        self.benchmark["schema_change_build_ms"] = build_ms
        self.runner.send("cmd", "GO_HOME")

    # -- 9. polling watch with debounce ----------------------------------
    def test_09_watch_reloads_on_change(self) -> None:
        self.runner.send("event", "TEMP_SET", 22)
        self.runner.send("cmd", "GO_SETTINGS")
        count = self.runner.reload_info["count"]
        self.runner.start_watch(interval=0.1, debounce=0.1)
        try:
            self.markup.write_text(
                self.original.replace(SETTINGS_TITLE, '<label id="settings_title" text="Settings-WATCH"'),
                encoding="utf-8",
            )
            deadline = time.time() + 15
            while time.time() < deadline and self.runner.reload_info["count"] <= count:
                time.sleep(0.05)
            self.assertGreater(self.runner.reload_info["count"], count)
            self.assertEqual(self.runner.reload_info["ok"], True)
            widgets = {w["name"]: w for w in self.runner.tree()["screens"][0]["widgets"]}
            self.assertEqual(widgets["settings_title"].get("text"), "Settings-WATCH")
            state = self.runner.state()
            self.assertEqual(state["screen"], "settings")
            self.assertEqual(state["subjects"]["target_c"], 22)
        finally:
            self.runner.stop_watch()

    # -- 10. E's injectable hooks are usable from the outside ------------
    def test_10_live_api_adapters(self) -> None:
        hashes = live.compute_hashes(self.tmp)
        self.assertRegex(hashes["spec_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(hashes["ui_bin_sha256"], self.runner.artifacts.ui_bin_sha256)
        self.assertEqual(hashes["build_sha256"], _sha((self.tmp / ".aiui" / "live" / "build" / live.SIM_TARGET).read_bytes()))
        options = live.live_session_options(self.tmp)
        self.assertIn("transport_factory", options)
        self.assertTrue(callable(live.start_server))
        self.assertTrue(callable(live.serve))
        factory = options["transport_factory"]
        transport = factory(None)
        try:
            self.assertEqual(transport.state()["screen"], "home")
            self.assertEqual(transport.sim_info()["running"], True)
            transport.send("cmd", "TEMP_UP", 0)
            self.assertEqual(transport.state()["subjects"]["target_c"], 22)
            png = transport.frame_png()
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        finally:
            transport.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
