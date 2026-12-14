# UI-BIN v1 golden fixture

Tiny, committed `ui.bin` + canonical IR used by the Python serializer tests
(workstream B) and by the C runtime-loader tests (workstream C) so both can
start before the markup frontend (A) and the project build exist.

```
ir_home.json        canonical IR (prototype.spec.json v1 model, spec.py)
ui.bin              deterministic UI-BIN v1 output for ir_home.json
build_fixture.py    regenerates ui.bin from ir_home.json
```

Regenerate (must be byte-identical):

```bash
python3 middleware/tests/python/fixtures/ui_bin/build_fixture.py
```

Current digest:

```
size   2176 bytes
sha256 6d127e660e5e808451a0f258ef18c28538a78662cd3b984cae250c9584928991
```

The byte format is `middleware/docs/UI-BIN.md`; the exact serializer decisions
(including the ambiguities resolved with the C loader) are documented in the
`middleware/generator/aiui/ui_bin.py` module docstring.  Summary:

- 48-byte header, `AIUIBIN\0`, version 1, LVGL 9.5.0, CRC32/IEEE with the
  checksum field zeroed, 16-byte section table entries sorted by id.
- All `*_off` fields are **section-relative** payload offsets (`node.style_off`
  -> STYLES, `node.prop_off` -> PROPS, `node.bind_off` -> BINDS,
  `node.event_off` -> EVENTS, `bind.values_off` -> VALUES,
  `prop(points).value` -> POINTS). 0 is a valid first offset; count 0 means the
  offset is written as 0 and ignored.
- PROPS records are 16 bytes (key u16@0, type u8@2, reserved u8@3, value
  u32@4, aux u32@8, reserved u32@12).
- BINDS carries data bindings (kinds from `aiui/lvgl_view.h`); EVENTS carries
  all `cmd`/`event` wiring (`on` 0 click / 1 long_press / 2 value_changed /
  3 checked; kind 0 cmd / 1 event).
- VALUES is flat `u32 count; u32 str_idx[count]`; a TEXT_MAP bind's
  `values_off` is the offset of its first entry (maps contiguous/ascending).
- POINTS is `u32 count; i16 coords[count*2]`; a line prop's `value` is the
  offset of its first `x`, `aux` is the point count.
- Required sections (STRINGS/THEME/CONTRACT/SCREENS/NODES) are always present;
  optional sections (here: ASSETS) are omitted while empty.

The IR uses the shared contract names from
`test_examples/ui-markup/app.ui.xml` plus one extra subject `mode`
(`int`, values `Cool`/`Heat`) so the binary exercises TEXT_MAP/VALUES.  A C
test schema needs `mode` as well.

## Decoded dump

```
AIUI-UI-BIN v1 LVGL 9.5.0 size=2176 sha256=6d127e660e5e808451a0f258ef18c28538a78662cd3b984cae250c9584928991
sections: STRINGS@0xf0(515), THEME@0x2f4(120), CONTRACT@0x36c(64), SCREENS@0x3ac(16),
          NODES@0x3bc(720), PROPS@0x68c(96), STYLES@0x6ec(208), BINDS@0x7bc(100),
          EVENTS@0x820(48), NAV@0x850(20), POINTS@0x864(16), VALUES@0x874(12)
theme: 6 colors, 2 fonts (builtin Montserrat body/title), 1 radius (card=12), 2 spaces (sm=8, md=12)
contract: subjects=[brightness, child_lock, mode, status, target_c]
          commands=[GO_HOME, GO_SETTINGS, TEMP_DOWN, TEMP_UP]
          events=[BRIGHTNESS_SET, CHILD_LOCK_CHANGED, TEMP_SENSOR, TEMP_SET]
screen[0] home root=0
node[0] home_root          obj    abs          parent=NONE children=[1]          w/h=240/240
node[1] home_col           obj    flex-column  parent=0    children=[2,3,4,5,9]   w/h=240/240 gap=12 pad=12
node[2] status_text        label  abs          parent=1    children=[]  props=[text="AURA"]
                                       binds=[TEXT status] styles=[text_font=body,text_color=muted]
node[3] temp_value         label  abs          parent=1    children=[]  binds=[TEXT_INT target_c fmt="%d°C"]
                                       styles=[text_font=title,text_color=text,text_align=center]
node[4] mode_label         label  abs          parent=1    children=[]  binds=[TEXT_MAP mode values=[Cool,Heat]]
node[5] home_row           obj    flex-row     parent=1    children=[6,7,8]     gap=8 align_main=center
node[6] btn_plus           button abs          parent=5    children=[]  props=[text="+"]
                                       events=[click cmd TEMP_UP, long_press cmd TEMP_DOWN]
node[7] temp_slider        slider abs          parent=5    children=[]  x/y/w/h=0/0/96/24
                                       props=[value=21,min=10,max=30] binds=[SLIDER target_c]
                                       events=[value_changed event TEMP_SET] styles=[bg_opa=180]
node[8] child_lock_switch  switch abs          parent=5    children=[]  binds=[CHECKED child_lock]
                                       events=[checked event CHILD_LOCK_CHANGED]
node[9] home_line          line   abs          parent=1    children=[]  props=[points 3 pts]
                                       styles=[opa=200]
nav: GO_HOME->home, GO_SETTINGS->home
points: [[8,8],[24,16],[40,8]]
values: [Cool, Heat]
```
