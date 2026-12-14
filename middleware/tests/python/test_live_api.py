"""LIVE-API v1 tests (no browser, no external network).

The suite boots the documented server on loopback against a temp project whose
``design/app.ui.xml`` is a copy of the shared ``test_examples/ui-markup``
fixture, using the in-process sim-less transport.  Each test gets a fresh
session so trace/coverage/receipt state never leaks between cases.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from middleware.generator.aiui import live_api  # noqa: E402

FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class LiveApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="aiui-live-test-"))
        (self.tmp / "design").mkdir(parents=True)
        shutil.copy(FIXTURE, self.tmp / "design" / "app.ui.xml")
        self.server = live_api.start(self.tmp, sim="stub")
        self.url = self.server.url

    def tearDown(self) -> None:
        self.server.shutdown()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- HTTP helpers ----------------------------------------------------
    def get_raw(self, path: str) -> tuple[int, str, bytes]:
        try:
            with urllib.request.urlopen(self.url + path, timeout=5) as resp:
                return resp.status, resp.headers.get("Content-Type", ""), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers.get("Content-Type", ""), exc.read()

    def get_json(self, path: str) -> tuple[int, dict]:
        status, _ctype, body = self.get_raw(path)
        return status, json.loads(body.decode("utf-8"))

    def post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        request = urllib.request.Request(
            self.url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def post_raw(self, path: str, raw: bytes) -> tuple[int, dict]:
        request = urllib.request.Request(
            self.url + path, data=raw, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    # -- helpers ---------------------------------------------------------
    def assert_error(self, status: int, data: dict, code: str, expected_status: int) -> None:
        self.assertEqual(status, expected_status)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], code)
        self.assertTrue(data["error"]["message"])

    def widget_rect(self, screen: str, name: str) -> list[int]:
        _, tree = self.get_json("/api/tree")
        for entry in tree["screens"]:
            if entry["id"] != screen:
                continue
            for widget in entry["widgets"]:
                if widget["name"] == name:
                    return list(widget["rect"])
        raise AssertionError(f"widget {name} not in tree")

    def run_all_scenarios(self) -> None:
        _, status = self.get_json("/api/status")
        self.assertTrue(status["ok"])
        for name in ("temp_buttons", "slider", "sensor", "nav", "settings_controls", "clamp"):
            code, data = self.post_json("/api/scenario/run", {"name": name})
            self.assertEqual(code, 200, data)
            self.assertTrue(data["pass"], data)

    def take_screenshots(self, reviewed: bool = True) -> None:
        for name, screen in (("home_idle", "home"), ("settings_idle", "settings")):
            code, data = self.post_json(
                "/api/screenshot", {"name": name, "screen": screen, "reviewed": reviewed}
            )
            self.assertEqual(code, 200, data)
            self.assertTrue(data["ok"])

    def record_trace(self, save: str = "design/traces/test.json") -> dict:
        code, data = self.post_json("/api/scenario/record", {"action": "start"})
        self.assertEqual(code, 200, data)
        code, data = self.post_json("/api/send", {"kind": "tap", "name": "btn_plus"})
        self.assertEqual(code, 200, data)
        code, data = self.post_json(
            "/api/scenario/record", {"action": "stop", "save": save}
        )
        self.assertEqual(code, 200, data)
        return data

    # -- status / read endpoints ----------------------------------------
    def test_status_contract(self) -> None:
        status, data = self.get_json("/api/status")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["stage"], "live")
        self.assertEqual(data["markup_version"], 1)
        self.assertEqual(data["lvgl_version"], "9.5.0")
        self.assertEqual(Path(data["project"]), self.tmp.resolve())
        for key in ("session", "spec_sha256", "ui_bin_sha256", "build_sha256",
                    "reload", "sim", "errors"):
            self.assertIn(key, data)
        for key in ("spec_sha256", "ui_bin_sha256", "build_sha256"):
            self.assertRegex(data[key], SHA_RE)
        for key in ("id", "started_at", "pid"):
            self.assertIn(key, data["session"])
        self.assertNotIn("nonce", data["session"])  # nonce stays server-side
        for key in ("last_ms", "ok", "count"):
            self.assertIn(key, data["reload"])
        for key in ("running", "pid", "fps"):
            self.assertIn(key, data["sim"])
        self.assertEqual(data["errors"], [])

    def test_state_and_send(self) -> None:
        _, state = self.get_json("/api/state")
        self.assertTrue(state["ok"])
        self.assertEqual(state["screen"], "home")
        self.assertEqual(state["screen_index"], 0)
        self.assertEqual(state["subjects"]["target_c"], 21)
        self.assertIn("seq", state)

        status, sent = self.post_json("/api/send", {"kind": "cmd", "name": "TEMP_UP", "value": 0})
        self.assertEqual(status, 200)
        self.assertTrue(sent["ok"])
        self.assertEqual(sent["state"]["subjects"]["target_c"], 22)
        self.assertEqual(sent["state"]["screen"], "home")

        _, state = self.get_json("/api/state")
        self.assertEqual(state["subjects"]["target_c"], 22)
        self.assertGreater(state["seq"], 0)

        _, sent = self.post_json("/api/send", {"kind": "cmd", "name": "GO_SETTINGS"})
        self.assertEqual(sent["state"]["screen"], "settings")
        self.assertEqual(sent["state"]["screen_index"], 1)

        _, sent = self.post_json("/api/send", {"kind": "set", "name": "brightness_slider", "value": 44})
        self.assertEqual(sent["state"]["subjects"]["brightness"], 44)

        _, sent = self.post_json("/api/send", {"kind": "tap", "name": "child_lock_switch"})
        self.assertTrue(sent["state"]["subjects"]["child_lock"])

        _, sent = self.post_json("/api/send", {"kind": "state", "name": "status", "value": "Warm"})
        self.assertEqual(sent["state"]["subjects"]["status"], "Warm")

        _, sent = self.post_json("/api/send", {"kind": "event", "name": "TEMP_SENSOR", "value": 25})
        self.assertEqual(sent["state"]["subjects"]["target_c"], 25)

    def test_send_errors(self) -> None:
        status, data = self.post_json("/api/send", {"kind": "nope", "name": "X"})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.post_json("/api/send", {"kind": "cmd"})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.post_json("/api/send", {"kind": "cmd", "name": "TEMP_UP", "value": "x"})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.post_json("/api/send", {"kind": "screen", "name": "nowhere"})
        self.assert_error(status, data, "LIVE_SIM", 503)
        status, data = self.post_json("/api/send", {"kind": "tap", "name": "nope"})
        self.assert_error(status, data, "LIVE_SIM", 503)

    def test_frame_png_and_overrides(self) -> None:
        status, content_type, body = self.get_raw("/api/frame.png")
        self.assertEqual(status, 200)
        self.assertEqual(content_type, "image/png")
        self.assertEqual(body[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(live_api.png_dimensions(body), (240, 240))

        status, content_type, body = self.get_raw(
            "/api/frame.png?screen=settings&set=brightness:40,status:Warm"
        )
        self.assertEqual(status, 200)
        self.assertEqual(body[:8], b"\x89PNG\r\n\x1a\n")
        _, state = self.get_json("/api/state")
        self.assertEqual(state["screen"], "settings")
        self.assertEqual(state["subjects"]["brightness"], 40)
        self.assertEqual(state["subjects"]["status"], "Warm")

        status, data = self.get_json("/api/frame.png?set=not-a-pair")
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

    def test_tree_and_inspect(self) -> None:
        _, tree = self.get_json("/api/tree")
        self.assertTrue(tree["ok"])
        self.assertEqual([screen["id"] for screen in tree["screens"]], ["home", "settings"])
        home = tree["screens"][0]
        self.assertEqual(home["root"], "home_root")
        by_name = {widget["name"]: widget for widget in home["widgets"]}
        self.assertIn("btn_plus", by_name)
        widget = by_name["btn_plus"]
        for key in ("name", "type", "parent", "children", "rect", "node"):
            self.assertIn(key, widget)
        self.assertEqual(widget["type"], "button")
        rect = widget["rect"]
        self.assertEqual(len(rect), 4)
        x, y = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2

        status, hit = self.post_json("/api/inspect", {"x": x, "y": y})
        self.assertEqual(status, 200, hit)
        self.assertTrue(hit["ok"])
        self.assertEqual(hit["id"], "btn_plus")
        self.assertEqual(hit["type"], "button")
        self.assertEqual(hit["screen"], "home")
        self.assertEqual(hit["rect"], rect)
        self.assertEqual(hit["props"].get("text"), "+")
        self.assertIsInstance(hit["events"], list)
        self.assertEqual(hit["events"][0].get("cmd"), "TEMP_UP")
        self.assertEqual(hit["source"]["file"], "design/app.ui.xml")
        self.assertGreater(hit["source"]["line"], 0)
        self.assertGreater(hit["source"]["column"], 0)

        status, data = self.post_json("/api/inspect", {"x": 9999, "y": 9999})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

    def test_log_and_perf(self) -> None:
        self.post_json("/api/send", {"kind": "cmd", "name": "TEMP_UP"})
        self.post_json("/api/send", {"kind": "state", "name": "status", "value": "Warm"})
        _, log = self.get_json("/api/log")
        self.assertTrue(log["ok"])
        self.assertEqual([entry["kind"] for entry in log["entries"]], ["cmd", "state"])
        first = log["entries"][0]
        for key in ("seq", "t", "kind", "name", "arg"):
            self.assertIn(key, first)
        second = log["entries"][1]
        self.assertEqual(second["value"], "Warm")

        _, limited = self.get_json("/api/log?since=%d&limit=1" % first["seq"])
        self.assertEqual(len(limited["entries"]), 1)
        self.assertEqual(limited["entries"][0]["kind"], "state")

        _, perf = self.get_json("/api/perf")
        for key in ("ok", "heap_used", "heap_free", "frame_p50_us", "frame_p95_us", "fps"):
            self.assertIn(key, perf)

    def test_coverage_and_waivers(self) -> None:
        _, coverage = self.get_json("/api/coverage")
        self.assertTrue(coverage["ok"])
        self.assertEqual(coverage["interactive_widgets"], 7)
        self.assertEqual(coverage["exercised"], 0)
        self.assertEqual(coverage["commands"], 4)
        self.assertEqual(coverage["events"], 4)
        self.assertEqual(coverage["scenarios"], 6)
        self.assertEqual(len(coverage["items"]), 7 + 4 + 4 + 6)
        self.assertEqual(coverage["waivers"], [])
        item = {(entry["kind"], entry["id"]): entry for entry in coverage["items"]}
        self.assertIn(("widget", "btn_plus"), item)
        self.assertIn(("command", "TEMP_UP"), item)
        self.assertIn(("event", "TEMP_SET"), item)
        self.assertIn(("scenario", "temp_buttons"), item)
        self.assertFalse(item[("widget", "btn_plus")]["exercised"])
        self.assertEqual(item[("widget", "btn_plus")]["screen"], "home")

        self.post_json("/api/send", {"kind": "cmd", "name": "TEMP_UP"})
        _, coverage = self.get_json("/api/coverage")
        item = {(entry["kind"], entry["id"]): entry for entry in coverage["items"]}
        self.assertTrue(item[("command", "TEMP_UP")]["exercised"])
        self.assertEqual(item[("command", "TEMP_UP")]["via"], "trace")
        # firing a command also exercises the widget wired to it
        self.assertTrue(item[("widget", "btn_plus")]["exercised"])

        status, data = self.post_json(
            "/api/coverage",
            {"waivers": [{"kind": "widget", "id": "nope", "reason": "x"}]},
        )
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.post_json(
            "/api/coverage",
            {"waivers": [{"kind": "widget", "id": "temp_slider", "reason": ""}]},
        )
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.post_json(
            "/api/coverage",
            {"waivers": [{"kind": "widget", "id": "temp_slider",
                          "reason": "covered by the human's manual check"}]},
        )
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["waivers"]), 1)
        self.assertEqual(data["waivers"][0]["by"], "human")

    def test_coverage_from_recorded_trace(self) -> None:
        trace_dir = self.tmp / "design" / "traces"
        trace_dir.mkdir(parents=True, exist_ok=True)
        trace = {
            "schema": "aiui.live_trace/1",
            "steps": [
                {"cmd": "TEMP_UP"},
                {"tap": "btn_minus"},
                {"set": "brightness_slider", "value": 30},
                {"expect": {"subject": "target_c", "value": 22}},
            ],
        }
        (trace_dir / "imported.json").write_text(json.dumps(trace), encoding="utf-8")
        other = live_api.start(self.tmp, sim="stub", trace_files=["design/traces/imported.json"])
        try:
            payload = other.session.coverage()
            items = {(entry["kind"], entry["id"]): entry for entry in payload["items"]}
            self.assertTrue(items[("command", "TEMP_UP")]["exercised"])
            self.assertEqual(items[("command", "TEMP_UP")]["via"], "trace")
            self.assertTrue(items[("widget", "btn_minus")]["exercised"])
            self.assertTrue(items[("widget", "brightness_slider")]["exercised"])
            # trace-only coverage does not fabricate scenario coverage
            self.assertFalse(items[("scenario", "temp_buttons")]["exercised"])
        finally:
            other.shutdown()
        with self.assertRaises(live_api.LiveError) as caught:
            live_api.start(self.tmp, sim="stub", trace_files=["design/traces/missing.json"])
        self.assertEqual(caught.exception.code, "LIVE_BAD_REQUEST")

    # -- replay / scenarios ---------------------------------------------
    def test_replay(self) -> None:
        steps = [
            {"cmd": "GO_SETTINGS"},
            {"set": "brightness_slider", "value": 40},
            {"expect": {"subject": "brightness", "value": 40}},
            {"expect": {"screen": "settings"}},
        ]
        status, data = self.post_json("/api/replay", {"steps": steps})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertTrue(data["pass"])
        self.assertEqual(data["checks"], len(steps))
        self.assertEqual(data["failures"], [])
        self.assertEqual(len(data["trace"]["steps"]), 2)

        status, data = self.post_json(
            "/api/replay",
            {"steps": [{"expect": {"subject": "brightness", "value": 99}}]},
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertFalse(data["pass"])
        self.assertEqual(len(data["failures"]), 1)
        self.assertEqual(data["failures"][0]["actual"], 40)

        status, data = self.post_json("/api/replay", {"steps": [{"nope": 1}]})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.post_json("/api/replay", {})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

    def test_scenarios_run_and_cover(self) -> None:
        self.run_all_scenarios()
        _, coverage = self.get_json("/api/coverage")
        self.assertEqual(coverage["exercised"], coverage["interactive_widgets"])
        self.assertFalse([entry for entry in coverage["items"] if not entry["exercised"]])
        for entry in coverage["items"]:
            if entry["kind"] == "scenario":
                self.assertEqual(entry["via"], "scenario")

        status, data = self.post_json("/api/scenario/run", {"name": "does-not-exist"})
        self.assert_error(status, data, "LIVE_SCENARIO", 422)
        self.assertIn("failures", data["error"]["details"])

        status, data = self.post_json("/api/scenario/run", {})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

    def test_scenario_inline_steps_and_failure(self) -> None:
        status, data = self.post_json(
            "/api/scenario/run",
            {"steps": [{"cmd": "TEMP_UP"}, {"expect": {"subject": "target_c", "value": 22}}]},
        )
        self.assertEqual(status, 200, data)
        self.assertTrue(data["pass"])

        status, data = self.post_json(
            "/api/scenario/run",
            {"name": None, "steps": [{"expect": {"subject": "target_c", "value": 999}}]},
        )
        self.assert_error(status, data, "LIVE_SCENARIO", 422)
        self.assertEqual(len(data["error"]["details"]["failures"]), 1)

    # -- trace recording -------------------------------------------------
    def test_record_trace(self) -> None:
        status, data = self.post_json("/api/scenario/record", {"action": "start"})
        self.assertEqual(status, 200)
        self.assertTrue(data["recording"])

        self.post_json("/api/send", {"kind": "tap", "name": "btn_plus"})
        self.post_json("/api/send", {"kind": "state", "name": "status", "value": "Warm"})
        self.post_json("/api/send", {"kind": "screen", "name": "settings"})
        # replay is *not* a human action: it must not enter the trace
        self.post_json("/api/replay", {"steps": [{"cmd": "TEMP_UP"}]})

        status, stopped = self.post_json(
            "/api/scenario/record", {"action": "stop", "save": "design/traces/live-test.json"}
        )
        self.assertEqual(status, 200, stopped)
        self.assertTrue(stopped["ok"])
        self.assertEqual(stopped["file"], "design/traces/live-test.json")
        self.assertEqual(stopped["steps"], 3)
        self.assertRegex(stopped["sha256"], SHA_RE)

        trace_path = self.tmp / "design" / "traces" / "live-test.json"
        raw = trace_path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), stopped["sha256"])
        trace = json.loads(raw.decode("utf-8"))
        self.assertEqual(trace["schema"], "aiui.live_trace/1")
        self.assertEqual(trace["steps"][0], {"tap": "btn_plus"})
        self.assertEqual(trace["steps"][1], {"state": "status", "value": "Warm"})
        self.assertEqual(trace["steps"][2], {"screen": "settings"})

        status, data = self.post_json("/api/scenario/record", {"action": "stop"})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.post_json("/api/scenario/record", {"action": "bogus"})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

        self.post_json("/api/scenario/record", {"action": "start"})
        status, data = self.post_json(
            "/api/scenario/record", {"action": "stop", "save": "../escape.json"}
        )
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

    # -- screenshots -----------------------------------------------------
    def test_screenshot(self) -> None:
        status, data = self.post_json(
            "/api/screenshot", {"name": "home_warm", "screen": "home", "set": {"target_c": 24}}
        )
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])
        self.assertEqual(data["file"], "design/shots/home_warm.png")
        self.assertRegex(data["sha256"], SHA_RE)
        self.assertEqual((data["width"], data["height"]), (240, 240))
        shot_path = self.tmp / data["file"]
        self.assertTrue(shot_path.is_file())
        self.assertEqual(hashlib.sha256(shot_path.read_bytes()).hexdigest(), data["sha256"])
        self.assertEqual(shot_path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

        index = json.loads((self.tmp / "design" / "shots" / "index.json").read_text(encoding="utf-8"))
        _, status_payload = self.get_json("/api/status")
        self.assertEqual(index["spec_sha256"], status_payload["spec_sha256"])
        self.assertEqual(index["width"], 240)
        entries = {entry["name"]: entry for entry in index["shots"]}
        self.assertIn("home_warm", entries)
        self.assertTrue(entries["home_warm"]["reviewed"])
        self.assertEqual(entries["home_warm"]["screen"], "home")

        # same name replaces the index entry instead of duplicating it
        self.post_json("/api/screenshot", {"name": "home_warm", "screen": "home",
                                           "set": {"target_c": 25}})
        index = json.loads((self.tmp / "design" / "shots" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(len([e for e in index["shots"] if e["name"] == "home_warm"]), 1)

        status, data = self.post_json("/api/screenshot", {"name": "bad name"})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

    # -- spec apply / reload ---------------------------------------------
    def test_spec_apply(self) -> None:
        before = (self.tmp / "design" / "app.ui.xml").read_bytes()
        _, status_before = self.get_json("/api/status")

        status, data = self.post_json(
            "/api/spec/apply",
            {"ops": [
                {"op": "set-attr", "node": "btn_plus", "name": "text", "value": "Add"},
                {"op": "set-style", "node": "btn_plus", "name": "font", "value": "body"},
            ]},
        )
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])
        self.assertRegex(data["spec_sha256"], SHA_RE)
        self.assertNotEqual(data["spec_sha256"], status_before["spec_sha256"])
        self.assertEqual(data["diagnostics"], [])
        self.assertTrue(data["reload"]["ok"])
        after = (self.tmp / "design" / "app.ui.xml").read_bytes()
        self.assertNotEqual(before, after)
        self.assertIn(b'text="Add"', after)
        _, status_after = self.get_json("/api/status")
        self.assertEqual(status_after["spec_sha256"], data["spec_sha256"])

        # the reload really rebuilt the transport model
        _, tree = self.get_json("/api/tree")
        widgets = {w["name"]: w for w in tree["screens"][0]["widgets"]}
        self.assertEqual(widgets["btn_plus"].get("text"), "Add")

        # invalid edit -> LIVE_COMPILE, markup untouched
        before = (self.tmp / "design" / "app.ui.xml").read_bytes()
        status, data = self.post_json(
            "/api/spec/apply",
            {"ops": [{"op": "set-attr", "node": "btn_plus", "name": "bogus", "value": "x"}]},
        )
        self.assert_error(status, data, "LIVE_COMPILE", 422)
        self.assertTrue(data["error"]["details"])
        self.assertEqual(data["error"]["details"][0]["code"], "UI003")
        self.assertEqual((self.tmp / "design" / "app.ui.xml").read_bytes(), before)

        status, data = self.post_json(
            "/api/spec/apply",
            {"ops": [{"op": "set-style", "node": "btn_plus", "name": "not-a-style", "value": "x"}]},
        )
        self.assert_error(status, data, "LIVE_COMPILE", 422)

        status, data = self.post_json(
            "/api/spec/apply", {"ops": [{"op": "set-attr", "node": "nope", "name": "text", "value": "x"}]}
        )
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

        status, data = self.post_json("/api/spec/apply", {"ops": []})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

    def test_reload(self) -> None:
        _, status_before = self.get_json("/api/status")
        status, data = self.post_json("/api/reload", {"reason": "test"})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])
        self.assertTrue(data["reload"]["ok"])
        self.assertEqual(data["reload"]["count"], status_before["reload"]["count"] + 1)

        # break the markup: reload fails, old UI/session stays usable
        markup = self.tmp / "design" / "app.ui.xml"
        good = markup.read_text(encoding="utf-8")
        markup.write_text("<ui version='1'><screens>", encoding="utf-8")
        status, data = self.post_json("/api/reload", {"reason": "broken"})
        self.assert_error(status, data, "LIVE_RELOAD", 500)
        self.assertIn("details", data["error"])
        _, status_after = self.get_json("/api/status")
        self.assertEqual(status_after["spec_sha256"], status_before["spec_sha256"])
        status, state = self.get_json("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["screen"], "home")

        markup.write_text(good, encoding="utf-8")
        status, data = self.post_json("/api/reload", {"reason": "fixed"})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])

    # -- approval --------------------------------------------------------
    def test_approve_requires_phrase(self) -> None:
        status, data = self.post_json("/api/approve", {"reviewer": "human"})
        self.assert_error(status, data, "LIVE_APPROVE", 400)
        self.assertIn("hint", data["error"])
        status, data = self.post_json("/api/approve", {"phrase": "   "})
        self.assert_error(status, data, "LIVE_APPROVE", 400)
        status, data = self.post_json("/api/approve", {"phrase": "ok", "reviewer": " "})
        self.assert_error(status, data, "LIVE_APPROVE", 400)

    def test_approve_coverage_required_then_waiver_flow(self) -> None:
        self.take_screenshots()
        self.record_trace()
        status, data = self.post_json(
            "/api/approve", {"phrase": "I reviewed it", "reviewer": "human"}
        )
        self.assert_error(status, data, "LIVE_COVERAGE", 422)
        self.assertIn("uncovered", data["error"]["details"])

        _, coverage = self.get_json("/api/coverage")
        waivers = [
            {"kind": entry["kind"], "id": entry["id"], "reason": "reviewed visually in the console"}
            for entry in coverage["items"] if not entry["exercised"]
        ]
        status, data = self.post_json("/api/approve", {
            "phrase": "  I reviewed it  ", "reviewer": "human", "waivers": waivers,
        })
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])
        receipt_rel = data["receipt"]
        self.assertEqual(receipt_rel, "design/approved/receipt.json")
        receipt_path = self.tmp / receipt_rel
        self.assertTrue(receipt_path.is_file())
        self.assertEqual(hashlib.sha256(receipt_path.read_bytes()).hexdigest(), data["sha256"])
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(receipt["schema"], "aiui.live_receipt/1")
        self.assertEqual(receipt["phrase"], "I reviewed it")
        self.assertEqual(receipt["reviewer"], "human")
        self.assertEqual(receipt["channel"], "live-console")
        self.assertEqual(receipt["markup_version"], 1)
        self.assertEqual(receipt["lvgl_version"], "9.5.0")
        self.assertRegex(receipt["session"]["nonce"], r"^[0-9a-f]+$")
        self.assertEqual({screen["id"] for screen in receipt["screens"]}, {"home", "settings"})
        self.assertTrue(all(screen["reviewed"] for screen in receipt["screens"]))
        self.assertEqual(len(receipt["coverage"]["waivers"]), len(waivers))
        trace_path = self.tmp / receipt["trace"]["file"]
        self.assertTrue(trace_path.is_file())
        self.assertEqual(
            hashlib.sha256(trace_path.read_bytes()).hexdigest(), receipt["trace"]["sha256"]
        )

        # one receipt per session nonce
        status, data = self.post_json("/api/approve", {"phrase": "again"})
        self.assert_error(status, data, "LIVE_APPROVE", 400)

    def test_approve_full_coverage_flow(self) -> None:
        self.run_all_scenarios()
        self.take_screenshots()
        trace = self.record_trace(save="design/traces/full.json")
        status, data = self.post_json(
            "/api/approve", {"phrase": "approved after reviewing all screens",
                             "reviewer": "human", "checklist": ["home", "settings"]}
        )
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])
        receipt = json.loads((self.tmp / data["receipt"]).read_text(encoding="utf-8"))
        self.assertEqual(receipt["coverage"]["exercised"], receipt["coverage"]["interactive_widgets"])
        self.assertEqual(receipt["coverage"]["waivers"], [])
        self.assertEqual(receipt["trace"]["file"], trace["file"])
        self.assertEqual(receipt["trace"]["steps"], trace["steps"])

    def test_approve_rejects_stale_screenshots(self) -> None:
        self.run_all_scenarios()
        self.take_screenshots()
        self.record_trace()
        status, data = self.post_json(
            "/api/spec/apply",
            {"ops": [{"op": "set-attr", "node": "btn_plus", "name": "text", "value": "Add"}]},
        )
        self.assertEqual(status, 200, data)
        status, data = self.post_json("/api/approve", {"phrase": "ship it"})
        self.assert_error(status, data, "LIVE_APPROVE", 400)
        self.assertIn("index_spec_sha256", data["error"]["details"])
        # retaking the screenshots against the new spec unlocks approval
        self.take_screenshots()
        status, data = self.post_json("/api/approve", {"phrase": "ship it"})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])

    def test_approve_requires_reviewed_shots(self) -> None:
        self.run_all_scenarios()
        self.take_screenshots(reviewed=False)
        self.record_trace()
        status, data = self.post_json("/api/approve", {"phrase": "ship it"})
        self.assert_error(status, data, "LIVE_APPROVE", 400)
        self.assertEqual(set(data["error"]["details"]["missing_screens"]), {"home", "settings"})

    # -- lifecycle / transport selection ---------------------------------
    def test_close_and_no_session(self) -> None:
        status, data = self.post_json("/api/close", {})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        for path in ("/api/status", "/api/state", "/api/coverage"):
            status, data = self.get_json(path)
            self.assert_error(status, data, "LIVE_NO_SESSION", 410)
        status, data = self.post_json("/api/send", {"kind": "cmd", "name": "TEMP_UP"})
        self.assert_error(status, data, "LIVE_NO_SESSION", 410)
        status, data = self.post_json("/api/close", {})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

    def test_transport_selection(self) -> None:
        model_path = self.tmp / "design" / "app.ui.xml"
        model = live_api.compile_markup(model_path.read_text(encoding="utf-8"), model_path)
        transport = live_api.build_transport(self.tmp, model, "auto")
        self.assertIsInstance(transport, live_api.StubTransport)
        with self.assertRaises(live_api.LiveError) as caught:
            live_api.build_transport(self.tmp, model, "real")
        self.assertEqual(caught.exception.code, "LIVE_SIM")

    def test_remote_bind_refused_by_default(self) -> None:
        with self.assertRaises(live_api.LiveError) as caught:
            live_api.start(self.tmp, sim="stub", host="0.0.0.0")
        self.assertEqual(caught.exception.code, "LIVE_BAD_REQUEST")

    # -- protocol hygiene ------------------------------------------------
    def test_unknown_routes_and_bad_json(self) -> None:
        status, data = self.get_json("/api/unknown")
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 404)
        status, data = self.post_json("/api/unknown", {})
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 404)
        status, data = self.post_raw("/api/send", b"{not json")
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.post_raw("/api/send", b"[]")
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)
        status, data = self.get_json("/api/log?limit=abc")
        self.assert_error(status, data, "LIVE_BAD_REQUEST", 400)

    def test_console_page(self) -> None:
        status, content_type, body = self.get_raw("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        html = body.decode("utf-8")
        self.assertIn("/api/approve", html)
        self.assertIn("phrase", html)
        self.assertIn("aiui live", html)


if __name__ == "__main__":
    unittest.main()
