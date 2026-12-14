"""P0.6: the shared markup fixture and the C ABI header stay valid.

The fixture is the independent input for workstreams A/B/C/E/G.  If it drifts
from the documented vocabulary, parallel work silently diverges, so keep these
checks cheap and strict.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"
HEADER = ROOT / "middleware" / "include" / "aiui" / "ui_data.h"
LVGL = ROOT / "tools" / "opt" / "lvgl-9.5.0"

if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import ui_vocab  # noqa: E402

KNOWN_ELEMENTS = set(ui_vocab.NODE_TAGS) | {
    "ui", "theme", "color", "font", "radius", "space", "assets", "image",
    "subjects", "subject", "commands", "command", "events", "event",
    "screens", "screen", "rules", "rule", "set", "nav", "go",
    "scenarios", "scenario", "cmd", "event", "tap", "set", "expect",
    "shots", "shot", "questions", "question",
}


class TestMarkupFixture(unittest.TestCase):
    def test_fixture_is_well_formed(self) -> None:
        root = ET.parse(FIXTURE).getroot()
        self.assertEqual(root.tag, "ui")
        self.assertEqual(root.attrib.get("version"), "1")
        self.assertEqual(root.attrib.get("lvgl"), ui_vocab.manifest_version())
        for key in ("name", "width", "height", "color-depth", "input"):
            self.assertIn(key, root.attrib)

    def test_fixture_uses_known_elements_only(self) -> None:
        root = ET.parse(FIXTURE).getroot()
        unknown = sorted({el.tag for el in root.iter()} - KNOWN_ELEMENTS)
        self.assertEqual(unknown, [], f"fixture uses elements that are not in UI-MARKUP v1: {unknown}")

    def test_fixture_covers_the_core_vocabulary(self) -> None:
        root = ET.parse(FIXTURE).getroot()
        tags = {el.tag for el in root.iter()}
        for required in ("col", "row", "label", "button", "slider", "switch"):
            self.assertIn(required, tags)
        self.assertGreaterEqual(len(root.findall("./subjects/subject")), 2)
        self.assertGreaterEqual(len(root.findall("./commands/command")), 2)
        self.assertGreaterEqual(len(root.findall("./events/event")), 2)
        self.assertGreaterEqual(len(root.findall("./scenarios/scenario")), 3)
        self.assertGreaterEqual(len(root.findall("./shots/shot")), 1)

    def test_fixture_has_no_script_or_style_code(self) -> None:
        text = FIXTURE.read_text(encoding="utf-8")
        for forbidden in ("<script", "<style", "javascript:", "rules_js"):
            self.assertNotIn(forbidden, text)


class TestUIDataHeader(unittest.TestCase):
    def test_header_is_syntax_clean(self) -> None:
        if not (LVGL / "lvgl.h").is_file():
            self.skipTest("vendored LVGL source not available")
        compiler = None
        for candidate in (ROOT / "tools" / "bin" / "gcc",):
            if candidate.is_file():
                compiler = str(candidate)
                break
        if compiler is None:
            compiler = shutil.which("gcc") or shutil.which("cc")
        if not compiler:
            self.skipTest("no C compiler available")
        source = ROOT / ".tmp" / "ui_data_header_check.c"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text('#include "aiui/ui_data.h"\nint main(void) { return 0; }\n', encoding="utf-8")
        proc = subprocess.run(
            [
                compiler,
                "-fsyntax-only",
                "-std=c99",
                "-DLV_CONF_INCLUDE_SIMPLE",
                f"-I{ROOT / 'middleware' / 'include'}",
                f"-I{ROOT / 'middleware' / 'tooling' / 'engine'}",
                f"-I{LVGL}",
                f"-I{LVGL / 'src'}",
                str(source),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        source.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
