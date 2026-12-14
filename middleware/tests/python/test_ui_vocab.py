"""P0: the curated UI-markup vocabulary must be grounded in LVGL 9.5.0.

These tests are intentionally source-independent: the committed manifest is the
contract.  A separate test regenerates it from the vendored LVGL source when the
toolchain is present, so drift is caught locally and in CI.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GEN = ROOT / "middleware" / "tooling" / "scripts" / "gen_lvgl_vocab.py"
LVGL = ROOT / "tools" / "opt" / "lvgl-9.5.0"

if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import spec as spec_mod  # noqa: E402
from aiui import ui_vocab  # noqa: E402


class TestLVGLVocab(unittest.TestCase):
    def test_manifest_is_pinned_9_5(self) -> None:
        data = ui_vocab.manifest()
        self.assertEqual(data["schema"], "aiui.lvgl_vocab/1")
        self.assertEqual(data["lvgl_version"], "9.5.0")
        self.assertEqual(tuple(data["lvgl_version_tuple"]), (9, 5, 0))
        self.assertGreater(data["counts"]["widgets"], 20)
        self.assertGreater(data["counts"]["style_props"], 50)
        self.assertGreater(data["counts"]["events"], 20)
        self.assertGreater(data["counts"]["style_constants"], 50)

    def test_curated_vocabulary_is_grounded(self) -> None:
        self.assertEqual(ui_vocab.mapping_issues(), ())

    def test_spec_widget_types_are_covered(self) -> None:
        missing = sorted(set(spec_mod.NODE_TYPES) - set(ui_vocab.NODE_CREATE))
        self.assertEqual(missing, [], f"IR node types without an LVGL 9.5.0 create fn: {missing}")

    def test_spec_style_keys_are_covered(self) -> None:
        missing = sorted(set(spec_mod.STYLE_KEYS) - set(ui_vocab.SPEC_STYLE_PROPS))
        self.assertEqual(missing, [], f"spec style keys without a 9.5.0 mapping: {missing}")

    def test_spec_events_are_covered(self) -> None:
        spec_events = set()
        for events in spec_mod.NODE_EVENTS.values():
            spec_events |= set(events)
        missing = sorted(spec_events - set(ui_vocab.SPEC_EVENT_TO_ATTR))
        self.assertEqual(missing, [], f"spec events without a markup mapping: {missing}")
        for event in spec_events:
            attr = ui_vocab.SPEC_EVENT_TO_ATTR[event]
            self.assertIn(attr, ui_vocab.EVENT_ATTRS)

    def test_markup_tags_map_to_spec_node_types(self) -> None:
        self.assertTrue(set(ui_vocab.NODE_TAGS.values()) <= set(spec_mod.NODE_TYPES))
        for tag, node_type in ui_vocab.NODE_TAGS.items():
            self.assertIn(node_type, ui_vocab.NODE_CREATE, tag)

    def test_manifest_is_deterministic_if_source_available(self) -> None:
        if not (LVGL / "lv_version.h").is_file():
            self.skipTest("vendored LVGL source not available")
        proc = subprocess.run(
            [sys.executable, str(GEN), "--check"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)

    def test_manifest_matches_pinned_source_label(self) -> None:
        data = ui_vocab.manifest()
        self.assertEqual(data["source"], "tools/opt/lvgl-9.5.0")
        self.assertRegex(data["source_sha256"], r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
