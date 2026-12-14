"""Lead integration contract: A (markup -> IR) and B (IR -> ui.bin) agree.

The individual workstreams test themselves; this file locks the seam between
them so a future change on either side cannot silently break the other. It also
pins the fixture's end-to-end invariants used by C/D/E/F.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"

if str(ROOT / "middleware" / "generator") not in sys.path:
    sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import spec as spec_mod  # noqa: E402
from aiui import ui_bin, ui_markup  # noqa: E402


class TestMarkupToBinContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ir, cls.diags = ui_markup.compile_markup(FIXTURE)
        cls.blob = ui_bin.serialize(cls.ir)
        cls.decoded = ui_bin.decode(cls.blob)

    def test_markup_compiles_without_errors(self) -> None:
        self.assertFalse(self.diags.has_errors(), self.diags.as_list()[:5])
        self.assertIsInstance(self.ir, dict)

    def test_compiled_ir_passes_spec_validation(self) -> None:
        issues = spec_mod.validate(self.ir, None)
        self.assertFalse(issues.has_errors(), [i.as_dict() for i in issues.errors][:5])

    def test_bin_is_deterministic(self) -> None:
        self.assertEqual(ui_bin.serialize(self.ir), self.blob)
        self.assertEqual(ui_bin.sha256(self.blob), self.decoded["sha256"])

    def test_decoded_screens_and_nodes(self) -> None:
        screens = self.decoded["screens"]
        self.assertEqual([s["id"] for s in screens], ["home", "settings"])
        self.assertGreaterEqual(len(self.decoded["nodes"]), 10)
        # The implicit abs screen root exists and covers the display.
        root = self.decoded["nodes"][0]
        self.assertEqual(root["type"], "obj")
        self.assertEqual(root["layout"], "abs")
        self.assertEqual((root["x"], root["y"], root["w"], root["h"]), (0, 0, 240, 240))
        ids = [n["id"] for n in self.decoded["nodes"]]
        self.assertEqual(len(ids), len(set(ids)), "node ids must be unique")

    def test_decoded_bindings_and_events(self) -> None:
        self.assertGreater(len(self.decoded["binds"]), 0)
        self.assertGreater(len(self.decoded["events"]), 0)
        self.assertEqual(len(self.decoded["nav"]), 2)
        # Two-way switch binding + checked event survive the round trip.
        bind_names = {b.get("target") for b in self.decoded["binds"]}
        self.assertIn("target_c", bind_names)
        self.assertIn("brightness", bind_names)

    def test_theme_and_contract_names(self) -> None:
        theme = self.decoded["theme"]
        self.assertGreater(len(theme.get("colors") or []), 0)
        self.assertGreater(len(theme.get("fonts") or []), 0)
        contract = self.decoded["contract"]
        self.assertIn("target_c", contract.get("subjects") or [])
        self.assertIn("TEMP_UP", contract.get("commands") or [])
        self.assertIn("TEMP_SET", contract.get("events") or [])

    def test_corruption_is_detected(self) -> None:
        damaged = bytearray(self.blob)
        damaged[-1] ^= 0xFF
        with self.assertRaises(ui_bin.UiBinError) as ctx:
            ui_bin.decode(bytes(damaged))
        self.assertEqual(ctx.exception.code, "E_CHECKSUM")

    def test_ir_hash_is_stable(self) -> None:
        again, _ = ui_markup.compile_markup(FIXTURE)
        self.assertEqual(ui_markup.canonical_ir_hash(self.ir), ui_markup.canonical_ir_hash(again))


if __name__ == "__main__":
    unittest.main()
