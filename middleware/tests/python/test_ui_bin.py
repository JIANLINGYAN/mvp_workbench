"""Tests for the AIUI-UI-BIN v1 compiler and reference parser (workstream B).

The golden fixture under ``fixtures/ui_bin/`` is shared with the C runtime
loader tests, so these tests pin both the format decisions and the exact bytes.
"""

from __future__ import annotations

import json
import re
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GENERATOR = ROOT / "middleware" / "generator"
TESTS = ROOT / "middleware" / "tests" / "python"
FIXTURE_DIR = TESTS / "fixtures" / "ui_bin"
LVGL_STYLE_HEADER = ROOT / "tools" / "opt" / "lvgl-9.5.0" / "src" / "misc" / "lv_style.h"

if str(GENERATOR) not in sys.path:
    sys.path.insert(0, str(GENERATOR))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from aiui import ui_bin  # noqa: E402
from fixtures.ui_bin import build_fixture  # noqa: E402

NONE = 0xFFFFFFFF
NODE_IDS = [
    "home_root",
    "home_col",
    "status_text",
    "temp_value",
    "mode_label",
    "home_row",
    "btn_plus",
    "temp_slider",
    "child_lock_switch",
    "home_line",
]
REQUIRED_SECTION_IDS = {1, 2, 4, 5, 6}


def load_ir() -> dict:
    return json.loads((FIXTURE_DIR / "ir_home.json").read_text(encoding="utf-8"))


def load_golden() -> bytes:
    return (FIXTURE_DIR / "ui.bin").read_bytes()


def section_map(decoded: dict) -> dict[int, dict]:
    return {section["id"]: section for section in decoded["sections"]}


def node_map(decoded: dict) -> dict[str, dict]:
    return {node["id"]: node for node in decoded["nodes"]}


def with_checksum(blob: bytes) -> bytes:
    """Recompute the header CRC after deliberately corrupting a field."""
    data = bytearray(blob)
    data[44:48] = b"\0\0\0\0"
    struct.pack_into("<I", data, 44, zlib.crc32(bytes(data)) & 0xFFFFFFFF)
    return bytes(data)


def minimal_ir() -> dict:
    """One screen/root only: no optional sections must be emitted."""
    return {
        "proto_version": 1,
        "meta": {"name": "minimal", "display": {"width": 120, "height": 120, "color_depth": 16}},
        "theme": {"colors": {}, "fonts": {}, "radius": {}, "space": {}},
        "subjects": [],
        "commands": [],
        "events": [],
        "screens": [
            {
                "id": "main",
                "root": {
                    "id": "main_root",
                    "type": "obj",
                    "layout": {"type": "abs", "pos": [0, 0], "size": [120, 120]},
                },
            }
        ],
    }


class TestGoldenFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ir = load_ir()
        cls.golden = load_golden()
        cls.decoded = ui_bin.decode(cls.golden)

    def test_serializer_reproduces_committed_bin(self) -> None:
        self.assertEqual(ui_bin.serialize(self.ir), self.golden)

    def test_build_script_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = FIXTURE_DIR / "ui.bin"
            out_a = Path(tmp) / "a.bin"
            out_b = Path(tmp) / "b.bin"
            blob_a = build_fixture.build(FIXTURE_DIR / "ir_home.json", out_a)
            blob_b = build_fixture.build(FIXTURE_DIR / "ir_home.json", out_b)
            self.assertEqual(blob_a, blob_b)
            self.assertEqual(out_a.read_bytes(), out_b.read_bytes())
            self.assertEqual(blob_a, first.read_bytes())

    def test_fixture_digest_matches_readme(self) -> None:
        digest = ui_bin.sha256(self.golden)
        readme = (FIXTURE_DIR / "README.md").read_text(encoding="utf-8")
        match = re.search(r"sha256 ([0-9a-f]{64})", readme)
        self.assertIsNotNone(match, "README.md must record the fixture sha256")
        self.assertEqual(match.group(1), digest)
        self.assertEqual(len(digest), 64)
        self.assertEqual(self.decoded["sha256"], digest)

    def test_fixture_structure(self) -> None:
        header = self.decoded["header"]
        self.assertEqual(header["version"], 1)
        self.assertEqual(header["lvgl"], [9, 5, 0])
        self.assertEqual(header["node_count"], len(NODE_IDS))
        self.assertEqual(header["screen_count"], 1)
        self.assertEqual([node["id"] for node in self.decoded["nodes"]], NODE_IDS)
        self.assertEqual([screen["id"] for screen in self.decoded["screens"]], ["home"])
        self.assertEqual(self.decoded["points"], [[8, 8], [24, 16], [40, 8]])
        self.assertEqual(self.decoded["values"], ["Cool", "Heat"])


class TestHeaderAndSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blob = ui_bin.serialize(load_ir())
        cls.decoded = ui_bin.decode(cls.blob)
        cls.sections = section_map(cls.decoded)

    def test_header_fields(self) -> None:
        header = self.decoded["header"]
        self.assertEqual(self.blob[:8], b"AIUIBIN\0")
        self.assertEqual(header["magic"], "AIUIBIN\0")
        self.assertEqual(header["version"], ui_bin.FORMAT_VERSION)
        self.assertEqual(header["header_size"], ui_bin.HEADER_SIZE)
        self.assertEqual(header["flags"], 0)
        self.assertEqual(header["file_size"], len(self.blob))
        self.assertEqual(header["section_table_offset"], ui_bin.HEADER_SIZE)
        self.assertEqual(header["section_count"], len(self.decoded["sections"]))
        self.assertEqual(header["node_count"], len(self.decoded["nodes"]))
        self.assertEqual(header["screen_count"], len(self.decoded["screens"]))

    def test_checksum_covers_whole_file(self) -> None:
        zeroed = bytearray(self.blob)
        zeroed[44:48] = b"\0\0\0\0"
        self.assertEqual(self.decoded["header"]["checksum"], zlib.crc32(bytes(zeroed)) & 0xFFFFFFFF)
        self.assertEqual(ui_bin.crc32(bytes(zeroed)), ui_bin.decode(self.blob)["header"]["checksum"])

    def test_section_table_is_sorted_aligned_and_in_bounds(self) -> None:
        table_end = ui_bin.HEADER_SIZE + 16 * len(self.sections)
        previous_id = 0
        previous_end = table_end
        for index, section in enumerate(self.decoded["sections"]):
            self.assertGreater(section["id"], previous_id, "sections must be sorted by id")
            previous_id = section["id"]
            self.assertEqual(section["offset"] % 4, 0, f"section {section['name']} offset not aligned")
            self.assertEqual(section["flags"], 0)
            self.assertEqual(section["reserved"], 0)
            self.assertGreaterEqual(section["offset"], table_end)
            self.assertLessEqual(section["offset"] + section["size"], len(self.blob))
            self.assertGreaterEqual(section["offset"], previous_end, f"section {section['name']} overlaps")
            previous_end = section["offset"] + section["size"]
            self.assertEqual(section["name"], ui_bin.SECTION_NAMES[section["id"]])
            self.assertGreater(section["offset"], ui_bin.HEADER_SIZE + index * 16 - 1)

    def test_required_sections_present(self) -> None:
        self.assertTrue(REQUIRED_SECTION_IDS <= set(self.sections))
        for required in (ui_bin.STRINGS, ui_bin.THEME, ui_bin.CONTRACT, ui_bin.SCREENS, ui_bin.NODES):
            self.assertIn(required, self.sections)

    def test_string_table_header_matches_section(self) -> None:
        header = self.decoded["header"]
        strings = self.sections[ui_bin.STRINGS]
        self.assertEqual(header["string_table_offset"], strings["offset"])
        self.assertEqual(header["string_table_size"], strings["size"])

    def test_optional_sections_omitted_when_empty(self) -> None:
        decoded = ui_bin.decode(ui_bin.serialize(minimal_ir()))
        self.assertEqual({section["id"] for section in decoded["sections"]}, REQUIRED_SECTION_IDS)
        self.assertEqual(decoded["header"]["node_count"], 1)
        self.assertEqual(decoded["nodes"][0]["id"], "main_root")
        self.assertEqual(decoded["nodes"][0]["parent"], NONE)


class TestStringTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blob = ui_bin.serialize(load_ir())
        cls.decoded = ui_bin.decode(cls.blob)

    def test_strings_are_sorted_deduped_and_empty_is_zero(self) -> None:
        strings = self.decoded["strings"]
        self.assertEqual(strings[0], "")
        self.assertEqual(len(strings), len(set(strings)))
        self.assertEqual(strings, sorted(strings, key=lambda value: value.encode("utf-8")))

    def test_raw_string_table_bytes(self) -> None:
        section = section_map(self.decoded)[ui_bin.STRINGS]
        offset, size = section["offset"], section["size"]
        count = struct.unpack_from("<I", self.blob, offset)[0]
        self.assertEqual(count, len(self.decoded["strings"]))
        table_size = 4 + 4 * count
        data_start = offset + table_size
        offsets = [struct.unpack_from("<I", self.blob, offset + 4 + 4 * index)[0] for index in range(count)]
        self.assertEqual(offsets[0], 0)
        self.assertEqual(self.blob[data_start], 0)
        self.assertEqual(offsets, sorted(offsets))
        raws = []
        for string_offset in offsets:
            end = self.blob.index(b"\0", data_start + string_offset)
            raws.append(self.blob[data_start + string_offset : end])
        self.assertEqual(raws, sorted(set(raws)))
        self.assertEqual(offset + size, data_start + offsets[-1] + len(raws[-1]) + 1)

    def test_duplicate_names_are_deduped(self) -> None:
        decoded = ui_bin.decode(ui_bin.serialize(load_ir()))
        self.assertEqual(decoded["contract"]["subjects"].count("target_c"), 1)
        self.assertEqual(len(decoded["strings"]), len(set(decoded["strings"])))


class TestRoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ir = load_ir()
        cls.blob = ui_bin.serialize(cls.ir)
        cls.decoded = ui_bin.decode(cls.blob)
        cls.nodes = node_map(cls.decoded)

    def test_theme_round_trip(self) -> None:
        theme = self.decoded["theme"]
        colors = {record["name"]: record["rgba"] for record in theme["colors"]}
        for name, value in self.ir["theme"]["colors"].items():
            expected = int(value[1:], 16)
            expected = (expected << 8) | 0xFF if len(value) == 7 else expected
            self.assertEqual(colors[name], expected, f"color token {name}")
        fonts = {record["name"]: record for record in theme["fonts"]}
        self.assertEqual(fonts["body"]["builtin"], "Montserrat")
        self.assertIsNone(fonts["body"]["file"])
        self.assertEqual(fonts["body"]["size"], 16)
        self.assertEqual(fonts["body"]["weight"], 400)
        self.assertEqual(fonts["title"]["size"], 28)
        self.assertEqual(fonts["title"]["weight"], 700)
        radius = {record["name"]: record["value"] for record in theme["radius"]}
        space = {record["name"]: record["value"] for record in theme["space"]}
        self.assertEqual(radius, {"card": 12})
        self.assertEqual(space, {"sm": 8, "md": 12})

    def test_contract_round_trip(self) -> None:
        contract = self.decoded["contract"]
        self.assertEqual(sorted(contract["subjects"]), sorted(subject["name"] for subject in self.ir["subjects"]))
        self.assertEqual(sorted(contract["commands"]), sorted(command["name"] for command in self.ir["commands"]))
        self.assertEqual(sorted(contract["events"]), sorted(event["name"] for event in self.ir["events"]))

    def test_screens_and_tree(self) -> None:
        screen = self.decoded["screens"][0]
        self.assertEqual(screen["id"], "home")
        self.assertEqual(screen["root"], 0)
        root = self.decoded["nodes"][0]
        self.assertEqual(root["type"], "obj")
        self.assertEqual(root["layout"], "abs")
        self.assertEqual((root["x"], root["y"], root["w"], root["h"]), (0, 0, 240, 240))
        self.assertEqual(root["parent"], NONE)
        self.assertEqual(root["children"], [1])
        self.assertEqual(self.nodes["home_col"]["layout"], "flex-column")
        self.assertEqual((self.nodes["home_col"]["gap"], self.nodes["home_col"]["pad_row"]), (12, 12))
        self.assertEqual((self.nodes["home_col"]["pad_left"], self.nodes["home_col"]["pad_top"]), (12, 12))
        self.assertEqual(self.nodes["home_row"]["layout"], "flex-row")
        self.assertEqual(self.nodes["home_row"]["align_main"], 1)  # center
        self.assertEqual((self.nodes["temp_slider"]["x"], self.nodes["temp_slider"]["w"]), (0, 96))

    def test_props_round_trip(self) -> None:
        self.assertEqual([prop["key_name"] for prop in self.nodes["status_text"]["props"]], ["text"])
        self.assertEqual(self.nodes["status_text"]["props"][0]["value"], "AURA")
        slider = {prop["key_name"]: prop["value"] for prop in self.nodes["temp_slider"]["props"]}
        self.assertEqual(slider, {"value": 21, "min": 10, "max": 30})
        line = self.nodes["home_line"]["props"][0]
        self.assertEqual(line["key_name"], "points")
        self.assertEqual(line["aux"], 3)
        self.assertEqual(line["points"], [[8, 8], [24, 16], [40, 8]])

    def test_styles_round_trip(self) -> None:
        styles = {record["prop_name"]: record for record in self.nodes["temp_value"]["styles"]}
        self.assertEqual(styles["text_font"]["value"], "title")
        self.assertEqual(styles["text_font"]["type"], 2)
        self.assertEqual(styles["text_align"]["value"], 1)
        self.assertEqual(styles["text_align"]["type"], 0)
        self.assertIn("text_color", styles)
        self.assertEqual(styles["text_color"]["type"], 1)
        self.assertEqual(self.nodes["btn_plus"]["styles"][2]["prop_name"], "radius")
        self.assertEqual(self.nodes["btn_plus"]["styles"][2]["value"], 12)
        opa = {record["prop_name"]: record["value"] for record in self.nodes["temp_slider"]["styles"]}
        self.assertEqual(opa, {"bg_opa": 180})

    def test_binds_round_trip(self) -> None:
        binds = {record["kind_name"]: record for record in self.nodes["home_col"]["binds"]} if self.nodes["home_col"]["binds"] else {}
        self.assertEqual(binds, {})
        text_bind = self.nodes["status_text"]["binds"][0]
        self.assertEqual((text_bind["kind_name"], text_bind["target"], text_bind["fmt"]), ("TEXT", "status", ""))
        int_bind = self.nodes["temp_value"]["binds"][0]
        self.assertEqual((int_bind["kind_name"], int_bind["target"], int_bind["fmt"]), ("TEXT_INT", "target_c", "%d°C"))
        map_bind = self.nodes["mode_label"]["binds"][0]
        self.assertEqual((map_bind["kind_name"], map_bind["target"], map_bind["values"]), ("TEXT_MAP", "mode", ["Cool", "Heat"]))
        self.assertGreaterEqual(map_bind["values_off"], 4)
        self.assertEqual(self.nodes["temp_slider"]["binds"][0]["kind_name"], "SLIDER")
        self.assertEqual(self.nodes["child_lock_switch"]["binds"][0]["kind_name"], "CHECKED")
        for bind in self.decoded["binds"]:
            self.assertIn("node", bind)
            self.assertNotEqual(bind["kind_name"], "CLICK_CMD", "event wiring belongs in EVENTS, not BINDS")

    def test_events_round_trip(self) -> None:
        button = self.nodes["btn_plus"]["events"]
        self.assertEqual([(record["on_name"], record["kind_name"], record["target"]) for record in button], [
            ("click", "cmd", "TEMP_UP"),
            ("long_press", "cmd", "TEMP_DOWN"),
        ])
        slider = self.nodes["temp_slider"]["events"][0]
        self.assertEqual((slider["on_name"], slider["kind_name"], slider["target"]), ("value_changed", "event", "TEMP_SET"))
        switch = self.nodes["child_lock_switch"]["events"][0]
        self.assertEqual((switch["on_name"], switch["kind_name"], switch["target"]), ("checked", "event", "CHILD_LOCK_CHANGED"))

    def test_nav_round_trip(self) -> None:
        nav = {(edge["cmd"], edge["screen"]) for edge in self.decoded["nav"]}
        self.assertEqual(
            nav,
            {(edge["cmd"], edge["screen"]) for edge in self.ir["nav"]},
        )


def asset_ir() -> dict:
    """Minimal IR exercising the optional ASSETS section + an image node."""
    ir = minimal_ir()
    ir["assets"] = [
        {"id": "sun", "kind": "image", "path": "assets/sun.png", "origin": "generated", "license": "CC0-1.0"},
        {"id": "icon_fan", "kind": "icon", "path": "assets/fan.svg", "origin": "user", "license": "MIT"},
    ]
    ir["screens"][0]["root"]["children"] = [
        {
            "id": "sun_image",
            "type": "image",
            "layout": {"type": "abs", "pos": [8, 8], "size": [32, 32]},
            "props": {"src": "sun"},
        }
    ]
    return ir


class TestAssets(unittest.TestCase):
    def test_assets_round_trip(self) -> None:
        blob = ui_bin.serialize(asset_ir())
        decoded = ui_bin.decode(blob)
        sections = section_map(decoded)
        self.assertIn(ui_bin.ASSETS, sections)
        self.assertEqual(sections[ui_bin.ASSETS]["size"], 4 + 2 * ui_bin.ASSET_RECORD_SIZE)
        assets = {asset["id"]: asset for asset in decoded["assets"]}
        self.assertEqual(assets["sun"]["kind"], "image")
        self.assertEqual(assets["sun"]["path"], "assets/sun.png")
        self.assertEqual(assets["sun"]["origin"], "generated")
        self.assertEqual(assets["sun"]["license"], "CC0-1.0")
        self.assertEqual(assets["icon_fan"]["kind"], "icon")
        image_node = node_map(decoded)["sun_image"]
        self.assertEqual(image_node["type"], "image")
        src = [prop for prop in image_node["props"] if prop["key_name"] == "src"][0]
        self.assertEqual(src["value"], "sun")

    def test_assets_section_omitted_without_assets(self) -> None:
        decoded = ui_bin.decode(ui_bin.serialize(minimal_ir()))
        self.assertNotIn(ui_bin.ASSETS, section_map(decoded))
        self.assertEqual(decoded["assets"], [])


class TestOffsetsAndRecords(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blob = ui_bin.serialize(load_ir())
        cls.decoded = ui_bin.decode(cls.blob)
        cls.sections = section_map(cls.decoded)

    def test_node_offsets_are_inside_their_sections(self) -> None:
        limits = {
            "style": (ui_bin.STYLES, ui_bin.STYLE_RECORD_SIZE),
            "prop": (ui_bin.PROPS, ui_bin.PROP_RECORD_SIZE),
            "bind": (ui_bin.BINDS, ui_bin.BIND_RECORD_SIZE),
            "event": (ui_bin.EVENTS, ui_bin.EVENT_RECORD_SIZE),
        }
        for node in self.decoded["nodes"]:
            for prefix, (section_id, record_size) in limits.items():
                count = node[f"{prefix}_count"]
                offset = node[f"{prefix}_off"]
                self.assertEqual(offset % record_size, 0, f"node {node['id']} {prefix}_off not aligned")
                if count:
                    self.assertIn(section_id, self.sections)
                    size = self.sections[section_id]["size"]
                    self.assertLessEqual(offset + count * record_size, size, f"node {node['id']} {prefix} out of section")
                else:
                    self.assertEqual(offset, 0, f"node {node['id']} unused {prefix}_off must be 0")

    def test_bind_values_offsets_are_inside_values(self) -> None:
        values_section = self.sections[ui_bin.VALUES]
        for bind in self.decoded["binds"]:
            if not bind["values_off"]:
                continue
            self.assertGreaterEqual(bind["values_off"], 4)
            self.assertEqual(bind["values_off"] % 4, 0)
            self.assertLessEqual(bind["values_off"], values_section["size"])
            self.assertTrue(bind["values"], "TEXT_MAP bind must decode values")

    def test_points_prop_offsets_are_inside_points(self) -> None:
        points_section = self.sections[ui_bin.POINTS]
        for node in self.decoded["nodes"]:
            for prop in node["props"]:
                if prop["key_name"] != "points":
                    continue
                self.assertGreaterEqual(prop["value"], 4)
                self.assertEqual(prop["value"] % 4, 0)
                self.assertLessEqual(prop["value"] + prop["aux"] * 4, points_section["size"])
                self.assertEqual(len(prop["points"]), prop["aux"])

    def test_node_records_are_72_bytes_and_readable(self) -> None:
        nodes_section = self.sections[ui_bin.NODES]
        self.assertEqual(nodes_section["size"], self.decoded["header"]["node_count"] * ui_bin.NODE_RECORD_SIZE)
        fields = struct.Struct("<BBHIIIIhhhhHHHBBHHHHIHHIIHHII")
        self.assertEqual(fields.size, 72)
        offset = nodes_section["offset"]
        (
            node_type,
            layout,
            flags,
            id_str,
            parent,
            first_child,
            next_sibling,
            x,
            y,
            w,
            h,
            _gap,
            _pad_row,
            _pad_column,
            _align_main,
            _align_cross,
            _pad_top,
            _pad_bottom,
            _pad_left,
            _pad_right,
            style_off,
            style_count,
            prop_count,
            prop_off,
            bind_off,
            bind_count,
            event_count,
            event_off,
            reserved,
        ) = fields.unpack_from(self.blob, offset)
        self.assertEqual((node_type, layout, flags), (0, 0, 0))
        self.assertEqual(self.decoded["strings"][id_str], "home_root")
        self.assertEqual((parent, first_child, next_sibling), (NONE, 1, NONE))
        self.assertEqual((x, y, w, h), (0, 0, 240, 240))
        self.assertEqual(reserved, 0)
        self.assertEqual(style_count, 1)
        self.assertEqual(prop_count, 0)
        self.assertEqual(bind_count, 0)
        self.assertEqual(event_count, 0)
        for node in self.decoded["nodes"]:
            self.assertEqual(node["reserved"], 0)

    def test_tree_is_dfs_numbered_and_consistent(self) -> None:
        nodes = self.decoded["nodes"]
        visited: list[int] = []

        def walk(index: int, parent: int) -> None:
            node = nodes[index]
            self.assertEqual(node["parent"], parent)
            visited.append(index)
            for child in node["children"]:
                walk(child, index)

        walk(self.decoded["screens"][0]["root"], NONE)
        self.assertEqual(visited, list(range(len(nodes))))
        for index, node in enumerate(nodes):
            for child in node["children"]:
                self.assertEqual(nodes[child]["parent"], index)
            if node["next_sibling"] != NONE:
                self.assertGreater(node["next_sibling"], index, "siblings are in DFS order")

    def test_prop_records_are_16_bytes(self) -> None:
        nodes = node_map(self.decoded)
        slider = nodes["temp_slider"]
        self.assertEqual(slider["prop_count"], 3)
        # status_text and btn_plus each have one prop record before it
        self.assertEqual(slider["prop_off"], 2 * ui_bin.PROP_RECORD_SIZE)
        self.assertEqual(self.sections[ui_bin.PROPS]["size"], 6 * ui_bin.PROP_RECORD_SIZE)
        props_offset = self.sections[ui_bin.PROPS]["offset"]
        for index in range(6):
            record = props_offset + index * ui_bin.PROP_RECORD_SIZE
            self.assertEqual(self.blob[record + 3], 0, "prop reserved byte")
            self.assertEqual(struct.unpack_from("<I", self.blob, record + 12)[0], 0, "prop reserved trailer")


class TestReservedFields(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blob = ui_bin.serialize(load_ir())
        cls.decoded = ui_bin.decode(cls.blob)
        cls.sections = section_map(cls.decoded)

    def test_header_and_section_reserved_are_zero(self) -> None:
        self.assertEqual(self.blob[15], 0)  # header flags
        for section in self.decoded["sections"]:
            self.assertEqual(section["flags"], 0)
            self.assertEqual(section["reserved"], 0)
        screens_offset = self.sections[ui_bin.SCREENS]["offset"]
        self.assertEqual(struct.unpack_from("<H", self.blob, screens_offset + 4 + 10)[0], 0)
        if ui_bin.ASSETS in self.sections:
            assets_offset = self.sections[ui_bin.ASSETS]["offset"]
            self.assertEqual(self.blob[assets_offset + 4 + 5 : assets_offset + 4 + 8], b"\0\0\0")

    def test_node_style_bind_event_reserved_are_zero(self) -> None:
        nodes_offset = self.sections[ui_bin.NODES]["offset"]
        for index in range(self.decoded["header"]["node_count"]):
            record = nodes_offset + index * ui_bin.NODE_RECORD_SIZE
            self.assertEqual(struct.unpack_from("<I", self.blob, record + 68)[0], 0)
        styles_offset = self.sections[ui_bin.STYLES]["offset"]
        for index in range(self.sections[ui_bin.STYLES]["size"] // ui_bin.STYLE_RECORD_SIZE):
            record = styles_offset + index * ui_bin.STYLE_RECORD_SIZE
            _, part, state, value_type, reserved = struct.unpack_from("<HHHBB", self.blob, record)
            self.assertEqual(part, 0)
            self.assertEqual(state, 0)
            self.assertIn(value_type, (0, 1, 2, 3))
            self.assertEqual(reserved, 0)
        binds_offset = self.sections[ui_bin.BINDS]["offset"]
        for index in range(self.sections[ui_bin.BINDS]["size"] // ui_bin.BIND_RECORD_SIZE):
            record = binds_offset + index * ui_bin.BIND_RECORD_SIZE
            self.assertEqual(self.blob[record + 7], 0, "bind reserved byte")
        events_offset = self.sections[ui_bin.EVENTS]["offset"]
        for index in range(self.sections[ui_bin.EVENTS]["size"] // ui_bin.EVENT_RECORD_SIZE):
            record = events_offset + index * ui_bin.EVENT_RECORD_SIZE
            self.assertEqual(struct.unpack_from("<H", self.blob, record + 6)[0], 0, "event reserved")


class TestCorruptionRejected(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blob = ui_bin.serialize(load_ir())
        cls.sections = section_map(ui_bin.decode(cls.blob))

    def test_crc_catches_payload_corruption(self) -> None:
        corrupted = bytearray(self.blob)
        nodes_offset = self.sections[ui_bin.NODES]["offset"]
        corrupted[nodes_offset + 10] ^= 0xFF
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(bytes(corrupted))
        self.assertEqual(raised.exception.code, "E_CHECKSUM")

    def test_crc_catches_checksum_field_corruption(self) -> None:
        corrupted = bytearray(self.blob)
        corrupted[44] ^= 0x01
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(bytes(corrupted))
        self.assertEqual(raised.exception.code, "E_CHECKSUM")

    def test_bad_magic_rejected(self) -> None:
        corrupted = bytearray(self.blob)
        corrupted[0] = ord("X")
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(bytes(corrupted))
        self.assertEqual(raised.exception.code, "E_MAGIC")

    def test_truncated_file_rejected(self) -> None:
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(self.blob[:-16])
        self.assertIn(raised.exception.code, ("E_FORMAT", "E_TRUNCATED", "E_SECTION"))

    def test_bad_node_type_rejected_after_checksum_fix(self) -> None:
        corrupted = bytearray(self.blob)
        nodes_offset = self.sections[ui_bin.NODES]["offset"]
        corrupted[nodes_offset] = 99  # node 0 type
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(with_checksum(bytes(corrupted)))
        self.assertEqual(raised.exception.code, "E_NODE")

    def test_node_reserved_field_rejected(self) -> None:
        corrupted = bytearray(self.blob)
        nodes_offset = self.sections[ui_bin.NODES]["offset"]
        struct.pack_into("<I", corrupted, nodes_offset + 68, 1)
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(with_checksum(bytes(corrupted)))
        self.assertEqual(raised.exception.code, "E_RESERVED")

    def test_prop_reserved_trailer_rejected(self) -> None:
        corrupted = bytearray(self.blob)
        props_offset = self.sections[ui_bin.PROPS]["offset"]
        struct.pack_into("<I", corrupted, props_offset + 12, 1)
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(with_checksum(bytes(corrupted)))
        self.assertEqual(raised.exception.code, "E_RESERVED")

    def test_style_part_rejected(self) -> None:
        corrupted = bytearray(self.blob)
        styles_offset = self.sections[ui_bin.STYLES]["offset"]
        struct.pack_into("<H", corrupted, styles_offset + 2, 1)  # part
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(with_checksum(bytes(corrupted)))
        self.assertEqual(raised.exception.code, "E_STYLE")

    def test_string_table_unsorted_rejected(self) -> None:
        corrupted = bytearray(self.blob)
        strings_offset = self.sections[ui_bin.STRINGS]["offset"]
        count = struct.unpack_from("<I", corrupted, strings_offset)[0]
        first = struct.unpack_from("<I", corrupted, strings_offset + 4)[0]
        second = struct.unpack_from("<I", corrupted, strings_offset + 8)[0]
        struct.pack_into("<I", corrupted, strings_offset + 4, second)
        struct.pack_into("<I", corrupted, strings_offset + 8, first)
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(with_checksum(bytes(corrupted)))
        self.assertIn(raised.exception.code, ("E_STRING", "E_TRUNCATED"))


class TestVersionChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.blob = ui_bin.serialize(load_ir())

    def test_format_version_mismatch_detected(self) -> None:
        corrupted = bytearray(self.blob)
        struct.pack_into("<H", corrupted, 8, 2)
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(bytes(corrupted))
        self.assertEqual(raised.exception.code, "E_VERSION")

    def test_lvgl_version_mismatch_detected(self) -> None:
        corrupted = bytearray(self.blob)
        corrupted[13] = 6  # minor: 5 -> 6
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(bytes(corrupted))
        self.assertEqual(raised.exception.code, "E_LVGL_VERSION")

    def test_header_size_mismatch_detected(self) -> None:
        corrupted = bytearray(self.blob)
        struct.pack_into("<H", corrupted, 10, 64)
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(bytes(corrupted))
        self.assertEqual(raised.exception.code, "E_FORMAT")

    def test_expected_version_can_be_supplied(self) -> None:
        decoded = ui_bin.decode(self.blob, format_version=1, lvgl_version=(9, 5, 0))
        self.assertEqual(decoded["header"]["version"], 1)
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.decode(self.blob, lvgl_version=(9, 6, 0))
        self.assertEqual(raised.exception.code, "E_LVGL_VERSION")


class TestDeterminism(unittest.TestCase):
    def test_same_ir_same_bytes(self) -> None:
        ir = load_ir()
        self.assertEqual(ui_bin.serialize(ir), ui_bin.serialize(ir))

    def test_key_order_does_not_matter(self) -> None:
        ir = load_ir()
        reordered = json.loads(json.dumps(ir, sort_keys=True))
        self.assertEqual(ui_bin.serialize(ir), ui_bin.serialize(reordered))

    def test_optional_lists_order_is_semantic(self) -> None:
        ir = load_ir()
        clone = json.loads(json.dumps(ir))
        clone["commands"] = list(reversed(clone["commands"]))
        # contract lists are emitted sorted, so declaration order must not matter
        self.assertEqual(ui_bin.serialize(ir), ui_bin.serialize(clone))

    def test_write_ui_bin_helper(self) -> None:
        ir = load_ir()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ui.bin"
            written = ui_bin.write_ui_bin(path, ir)
            self.assertEqual(written, len(load_golden()))
            self.assertEqual(path.read_bytes(), load_golden())


class TestCompilerValidation(unittest.TestCase):
    def test_unknown_node_type_rejected(self) -> None:
        ir = load_ir()
        ir["screens"][0]["root"]["children"][0]["type"] = "webview"
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize(ir)
        self.assertEqual(raised.exception.code, "E_IR")

    def test_missing_screens_rejected(self) -> None:
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize({"proto_version": 1, "screens": []})
        self.assertEqual(raised.exception.code, "E_IR")

    def test_unknown_font_token_rejected(self) -> None:
        ir = load_ir()
        ir["screens"][0]["root"]["children"][0]["children"][0]["style"]["font"] = "comic-sans"
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize(ir)
        self.assertEqual(raised.exception.code, "E_IR")

    def test_unknown_image_src_rejected(self) -> None:
        ir = minimal_ir()
        ir["screens"][0]["root"]["children"] = [
            {"id": "pic", "type": "image", "props": {"src": "missing_asset"}}
        ]
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize(ir)
        self.assertEqual(raised.exception.code, "E_IR")

    def test_unknown_bind_subject_rejected(self) -> None:
        ir = load_ir()
        ir["screens"][0]["root"]["children"][0]["children"][1]["bind"]["subject"] = "nope"
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize(ir)
        self.assertEqual(raised.exception.code, "E_IR")

    def test_duplicate_node_id_rejected(self) -> None:
        ir = load_ir()
        ir["screens"][0]["root"]["children"][0]["children"][1]["id"] = "status_text"
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize(ir)
        self.assertEqual(raised.exception.code, "E_IR")

    def test_unknown_style_key_rejected(self) -> None:
        ir = load_ir()
        ir["screens"][0]["root"]["children"][0]["children"][0]["style"]["transform"] = "rotate(3deg)"
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize(ir)
        self.assertEqual(raised.exception.code, "E_IR")

    def test_overlong_string_rejected(self) -> None:
        ir = minimal_ir()
        ir["screens"][0]["root"]["id"] = "x" * 600
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize(ir)
        self.assertEqual(raised.exception.code, "E_RANGE")

    def test_i16_overflow_rejected(self) -> None:
        ir = minimal_ir()
        ir["screens"][0]["root"]["layout"]["size"] = [70000, 120]
        with self.assertRaises(ui_bin.UiBinError) as raised:
            ui_bin.serialize(ir)
        self.assertEqual(raised.exception.code, "E_RANGE")


class TestApi(unittest.TestCase):
    def test_crc32_known_vectors(self) -> None:
        self.assertEqual(ui_bin.crc32(b""), 0)
        self.assertEqual(ui_bin.crc32(b"123456789"), 0xCBF43926)

    def test_sha256_is_64_hex(self) -> None:
        digest = ui_bin.sha256(b"ui.bin")
        self.assertEqual(len(digest), 64)
        int(digest, 16)

    def test_dump_alias_matches_decode(self) -> None:
        blob = ui_bin.serialize(load_ir())
        self.assertEqual(ui_bin.dump(blob), ui_bin.decode(blob))

    def test_decode_accepts_bytearray_and_memoryview(self) -> None:
        blob = ui_bin.serialize(load_ir())
        self.assertEqual(ui_bin.decode(bytearray(blob))["sha256"], ui_bin.sha256(blob))
        self.assertEqual(ui_bin.decode(memoryview(blob))["sha256"], ui_bin.sha256(blob))

    def test_format_dump_is_human_readable(self) -> None:
        text = ui_bin.format_dump(ui_bin.serialize(load_ir()))
        self.assertIn("AIUI-UI-BIN v1", text)
        self.assertIn("home_root", text)
        self.assertIn("TEXT_MAP", text)
        self.assertIn("sections:", text)


def _lvgl_style_enum() -> dict[str, int]:
    text = LVGL_STYLE_HEADER.read_text(encoding="utf-8", errors="replace")
    start = text.index("enum _lv_style_id_t {")
    body = text[start : text.index("};", start)]
    values: dict[str, int] = {}
    current = None
    for line in body.splitlines():
        line = line.split("/*")[0].strip().rstrip(",")
        match = re.match(r"LV_STYLE_([A-Z0-9_]+)(?:\s*=\s*(\d+))?", line)
        if not match:
            continue
        if match.group(2):
            current = int(match.group(2))
        else:
            current = 0 if current is None else current + 1
        values[match.group(1)] = current
    return values


class TestStylePropsGrounded(unittest.TestCase):
    def test_numeric_style_props_from_pinned_headers(self) -> None:
        if not LVGL_STYLE_HEADER.is_file():
            self.skipTest("vendored LVGL 9.5.0 source not available")
        enum = _lvgl_style_enum()
        for name, value in ui_bin.LV_STYLE_PROP.items():
            self.assertIn(name.upper(), enum, f"{name} is not a 9.5.0 style prop")
            self.assertEqual(value, enum[name.upper()], f"LV_STYLE_{name.upper()} numeric mismatch")


if __name__ == "__main__":
    unittest.main()
