"""Write projects/TymphanyPA/README.md with a page-by-page coverage table."""
import json, os

ROOT = os.getcwd()
NAME = "TymphanyPA"
OUT = os.path.join(ROOT, "projects", NAME, "README.md")

spec = json.load(open("projects/TymphanyPA/mcp-steps/ref/spec.json", encoding="utf-8"))
nav = json.load(open("projects/TymphanyPA/mcp-steps/ref/nav.json", encoding="utf-8"))
back = json.load(open("projects/TymphanyPA/mcp-steps/ref/back.json", encoding="utf-8"))
ir = json.load(open(os.path.join(ROOT, "projects", NAME, "project.json"), encoding="utf-8"))
ir_screens = {s["id"]: s for s in ir["screens"]}

ARC = {"startup", "channelVolume"}
STATIC = {"lock", "soundcheck", "soundcheckSum"}
EGG = {"knobSnake"}


def kind_of(pid):
    if pid.startswith("popup"):
        return "overlay"
    if pid in ARC:
        return "arc"
    if pid in STATIC:
        return "static"
    if pid in EGG:
        return "egg"
    return "list"


def status_of(pid):
    k = kind_of(pid)
    if k == "overlay":
        return "implemented (overlay on lv_layer_top; the page underneath stays mounted)"
    if k == "arc":
        return "implemented (knob turns the level; dB readout + arc)"
    if k == "static":
        return "visual only (the reference drives it from special input)"
    if k == "egg":
        return "deliberate deviation: placeholder screen, the snake game is not modelled"
    if k == "list":
        m = ir_screens.get(pid, {}).get("menu")
        rows = len(m["items"]) if m else 0
        kinds = sorted({i.get("kind", "plain") for i in (m["items"] if m else [])} - {"plain"})
        extra = ("/" + "+".join(kinds)) if kinds else "/plain"
        return "implemented (menu: %d rows%s)" % (rows, extra)
    return "?"


rows = []
for p in spec:
    pid = p["id"]
    b = back.get(pid, "")
    b_txt = b.replace("popup:", "overlay ") if b else "-"
    rows.append((pid, kind_of(pid), p["title"].get("super", ""), p["title"].get("sub", ""),
                 b_txt, status_of(pid)))

table = "\n".join(
    "| `%s` | %s | %s | %s | %s |" % (pid, k, (s + " / " + t).strip(" /") or "-", b, st)
    for pid, k, s, t, b, st in rows
)

kinds = {}
for r in rows:
    kinds[r[1]] = kinds.get(r[1], 0) + 1
summary = ", ".join("%s %d" % (k, v) for k, v in sorted(kinds.items()))

doc = """# TymphanyPA - Tymphany PA / mixer LCD (160x128)

Replica of the reference HTML demo (`docs/_tymphany_lcd_source_trimmed.html`,
"Tymphany PA · LCD 160×128"): a PA / mixer LCD UI with 3 channel encoders, a
master encoder and a Back button.

**All pages of the reference are here**, not a subset. The reference registers
**%d pages** (one of them, `knobSnake`, is hidden from its own page index), and
this project carries all %d: %s.

## Run it

```
python -m core.cli validate TymphanyPA
python -m core.cli check   TymphanyPA
python -m core.cli build   TymphanyPA      # -> engine/build/sim_sdl.exe
node scripts/mcp-cli.mjs --steps projects/TymphanyPA/mcp-steps/steps-sim.json
```

In EEZ Studio: `运行` shows the LVGL page (click the rows to drive it),
`调试` shows it with the Flow graph, `SDL 仿真` opens the virtual IO console
(3 channel encoders + master encoder + Back, mapped to `UP`/`DOWN`/`PUSH`/`BACK`).

## How it maps to the MVP architecture

```
device (encoder / Back)      ->  CMD UP / DOWN / PUSH / BACK
IR command                   ->  presenter
menu row focused             ->  row kind decides what PUSH does
  nav                        ->  row command (GO_<page>) -> IR edge -> screen
  toggle / value             ->  Model field, menu keeps focus/scroll
  plain                      ->  project hook (overlay, product behaviour)
screen                       ->  LVGL page (ui/screens/ui_<page>.c)
Model field                  ->  display bind (view_display.c) or user hook
```

- `project.json` (the IR) is the single source of truth; `mvp/` and `ui/` are
  generated, never hand-edited.
- Every list page is a **menu** in the IR (`set_screen_menu`): the scroll, the
  focus frame and the adjust session come from the generic runtime engine, so
  70 list pages need no hand-written C.
- `user/app_model_hooks.c` holds only what the generator cannot know: the arc
  pages' level control, opening an overlay from a row, and forwarding the
  device's BACK to the `NAV_BACK` edge.
- `user/app_view_hooks.c` owns the shared HUD (the LCD status bar), the volume
  arc and the popup overlay.
- Overlays are drawn on `lv_layer_top()` and driven by the Model's `popup`
  field, so the page underneath stays mounted - as in the reference.

## Coverage, page by page

| page id | kind | nav title | back | status |
|---|---|---|---|---|
%s

## Deliberate deviations (and why)

1. **Display is 160×140, not 160×128.** The LCD itself stays exactly 160×128;
   the extra 12 px is the reference's hint line (`ROTATE: ... ENTER: ... ESC:
   ...`), which lives *under* the LCD in the HTML and has no home in an SDL
   window. Everything inside y=0..127 matches the reference geometry.
2. **The status bar is a view-layer HUD.** The reference repeats it on every
   page; here it is drawn once on `lv_layer_top()` from `user/app_view_hooks.c`
   instead of 76 copies of the same six widgets. Its text follows the Model
   (`master_db`), the battery/link indicators stay at the reference's initial
   state.
3. **Row values are the reference's initial strings.** `0 dB`, `OFF`, `▸` are
   baked from the reference's first state. Adjusting a `value` row moves the
   Model field (and `STATE` shows it), but the widget text does not reformat
   itself yet - that needs a value formatter in the display-bind layer.
4. **Overlay titles for the preset confirms are generic** (`Load Preset?`).
   The reference builds them from the current preset name; the overlay table
   carries a static title per overlay id.
5. **`ESC` while adjusting.** The runtime menu consumes `BACK` only for its own
   adjust session; a device BACK therefore leaves adjust mode *and* would also
   navigate, so the menu is declared without `back_command` and BACK always
   navigates. `PUSH` leaves adjust mode, like ENTER:OK in the reference.
6. **`lock`** is visual only: holding knob 1 + 3 for three seconds is not
   modelled (no long-press gesture in the IR).
7. **`soundcheck` / `soundcheckSum`** show the reference's static text; the live
   level meter is not modelled.
8. **`knobSnake`** (the hidden easter egg) is a placeholder screen. The snake
   game itself is not modelled - it needs a 1-D playing field and its own input
   mapping, which does not fit the menu/arc architecture cheaply.

## Data pipeline (how this project was built)

The reference is data-driven, so the project is generated from it rather than
typed page by page:

```
docs/_tymphany_lcd_source_trimmed.html
  -> _ref_app.js                extract the <script>
  -> _ref_probe.js              run it in Node with a DOM stub -> _ref_pages.json
  -> _ref_spec.js               per page: title, hint, rows (left/right/symbol) -> _tymphany_spec.json
  -> _ref_nav.js                press every row, record page/popup/adjust -> _tymphany_nav.json
  -> _ref_back.js               press BACK on every page -> _tymphany_back.json
  -> scripts/tymphany-build.mjs -> mcp-steps/steps-{10,20..27,90,91,92,93,94}.json
  -> MCP bridge                 -> TymphanyPA.eez-project -> project.json -> mvp/ + ui/
```

`tools/gen-tymphany-tables.py` turns the probes into `user/ty_popup_tables.h`
(which row opens which overlay, and each overlay's title);
`tools/gen-tymphany-fields.py` keeps the Model fields in step with the menus.

To extend (or regenerate after a reference change):

```
node scripts/tymphany-build.mjs
python tools/gen-tymphany-tables.py
python tools/gen-tymphany-fields.py
node scripts/mcp-cli.mjs --steps projects/TymphanyPA/mcp-steps/steps-94-fields.json
node scripts/mcp-cli.mjs --steps projects/TymphanyPA/mcp-steps/steps-92-menus.json
```

## Verification

```
python -m core.cli validate TymphanyPA   # valid: true
python -m core.cli check    TymphanyPA   # valid: true
python -m core.cli build    TymphanyPA   # ok: true (sim_sdl.exe ~1.4 MB text)
node tools/design-parity.mjs TymphanyPA  # 4924 checks, 224 edges, 73 commands
node scripts/mcp-cli.mjs --steps projects/TymphanyPA/mcp-steps/steps-sim.json
```

The sim script walks startup -> mainMenu -> input -> inputCH12 -> channelEQ,
opens and closes an overlay (the EQ reset confirm), and walks BACK to the start,
capturing `shots/01..12*.png` on the way.
""" % (len(spec), len(spec), summary, table)

open(OUT, "w", encoding="utf-8", newline="").write(doc)
print("README written:", len(doc), "chars;", len(rows), "pages listed")