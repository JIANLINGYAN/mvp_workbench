# TymphanyPA - Tymphany PA / mixer LCD (160x128)

Replica of the reference HTML demo (`docs/_tymphany_lcd_source_trimmed.html`,
"Tymphany PA · LCD 160×128"): a PA / mixer LCD UI with 3 channel encoders, a
master encoder and a Back button.

**All pages of the reference are here**, not a subset. The reference registers
**104 pages** (one of them, `knobSnake`, is hidden from its own page index), and
this project carries all 104: arc 2, egg 1, list 70, overlay 28, static 3.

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
| `startup` | arc | - | - | implemented (knob turns the level; dB readout + arc) |
| `mainMenu` | list | - | startup | implemented (menu: 7 rows/nav) |
| `lock` | static | - | - | visual only (the reference drives it from special input) |
| `channelVolume` | arc | - | startup | implemented (knob turns the level; dB readout + arc) |
| `input` | list | Main Menu / Input | mainMenu | implemented (menu: 6 rows/nav) |
| `inputCH12` | list | - | input | implemented (menu: 8 rows/nav+toggle+value) |
| `inputCHOthers` | list | - | input | implemented (menu: 5 rows/nav+value) |
| `channelEQ` | list | - | inputCH12 | implemented (menu: 6 rows/nav+toggle) |
| `eqTone` | list | EQ / TONE | channelEQ | implemented (menu: 3 rows/value) |
| `eqPEQ` | list | EQ / PEQ | channelEQ | implemented (menu: 4 rows/nav) |
| `peqBand` | list | - | eqPEQ | implemented (menu: 3 rows/value) |
| `eqHPF` | list | EQ / HPF | channelEQ | implemented (menu: 2 rows/value) |
| `channelEQPresets` | list | EQ / Presets | channelEQ | implemented (menu: 3 rows/nav) |
| `channelEQLoad` | list | Presets / Load Preset | channelEQPresets | implemented (menu: 10 rows/plain) |
| `channelEQSave` | list | Presets / Save Preset | channelEQPresets | implemented (menu: 4 rows/plain) |
| `channelEQDelete` | list | Presets / Delete Preset | channelEQPresets | implemented (menu: 4 rows/plain) |
| `channelFX` | list | - | inputCH12 | implemented (menu: 5 rows/nav) |
| `channelFXSub` | list | - | channelFX | implemented (menu: 2 rows/toggle+value) |
| `channelGate` | list | - | inputCH12 | implemented (menu: 8 rows/nav+toggle+value) |
| `gatePresets` | list | Gate / Presets | channelGate | implemented (menu: 3 rows/nav) |
| `gateLoad` | list | Presets / Load Preset | gatePresets | implemented (menu: 10 rows/plain) |
| `gateSave` | list | Presets / Save Preset | gatePresets | implemented (menu: 4 rows/plain) |
| `gateDelete` | list | Presets / Delete Preset | gatePresets | implemented (menu: 4 rows/plain) |
| `channelCompressor` | list | - | inputCH12 | implemented (menu: 10 rows/nav+toggle+value) |
| `compPresets` | list | Compressor / Presets | channelCompressor | implemented (menu: 3 rows/nav) |
| `compLoad` | list | Presets / Load Preset | compPresets | implemented (menu: 10 rows/plain) |
| `compSave` | list | Presets / Save Preset | compPresets | implemented (menu: 4 rows/plain) |
| `compDelete` | list | Presets / Delete Preset | compPresets | implemented (menu: 4 rows/plain) |
| `ducking` | list | Main Menu / Ducking | mainMenu | implemented (menu: 5 rows/nav+toggle+value) |
| `duckingSensor` | list | Ducking  /  Sensor | ducking | implemented (menu: 5 rows/toggle) |
| `duckingThreshold` | list | Ducking / Threshold | ducking | implemented (menu: 5 rows/value) |
| `output` | list | Main Menu / Output | mainMenu | implemented (menu: 2 rows/nav+toggle) |
| `outputEQ` | list | Output / EQ | output | implemented (menu: 4 rows/nav+toggle) |
| `outputBandSelect` | list | Output EQ / Band select | outputEQ | implemented (menu: 8 rows/nav) |
| `outputEQBand` | list | - | outputBandSelect | implemented (menu: 3 rows/value) |
| `outputEQPresets` | list | EQ / Presets | outputEQ | implemented (menu: 3 rows/nav) |
| `outputEQLoad` | list | Presets / Load Preset | outputEQPresets | implemented (menu: 10 rows/plain) |
| `outputEQSave` | list | Presets / Save Preset | outputEQPresets | implemented (menu: 4 rows/plain) |
| `outputEQDelete` | list | Presets / Delete Preset | outputEQPresets | implemented (menu: 4 rows/plain) |
| `limiter` | list | Main Menu /  Limiter | mainMenu | implemented (menu: 9 rows/nav+toggle+value) |
| `limiterPresets` | list | Limiter / Presets | limiter | implemented (menu: 3 rows/nav) |
| `limiterLoad` | list | Presets / Load Preset | limiterPresets | implemented (menu: 10 rows/plain) |
| `limiterSave` | list | Presets / Save Preset | limiterPresets | implemented (menu: 4 rows/plain) |
| `limiterDelete` | list | Presets / Delete Preset | limiterPresets | implemented (menu: 4 rows/plain) |
| `mixout` | list | Main Menu / Mixout | mainMenu | implemented (menu: 8 rows/toggle+value) |
| `fx` | list | Main Menu / FX | mainMenu | implemented (menu: 8 rows/nav+toggle+value) |
| `fxReturns` | list | FX /  Returns | fx | implemented (menu: 5 rows/value) |
| `fxReverb` | list | FX /  Reverb | fx | implemented (menu: 8 rows/nav+toggle+value) |
| `fxChorus` | list | FX /  Chorus | fx | implemented (menu: 7 rows/nav+toggle+value) |
| `fxDelay` | list | FX /  Delay | fx | implemented (menu: 9 rows/nav+toggle+value) |
| `fxSubsynth` | list | FX /  Subsynth | fx | implemented (menu: 2 rows/toggle+value) |
| `fxEcho` | list | FX /  Echo | fx | implemented (menu: 2 rows/toggle+value) |
| `fxReverbPresets` | list | Reverb / Presets | fxReverb | implemented (menu: 3 rows/nav) |
| `fxReverbLoad` | list | Presets / Load Preset | fxReverbPresets | implemented (menu: 10 rows/plain) |
| `fxReverbSave` | list | Presets / Save Preset | fxReverbPresets | implemented (menu: 4 rows/plain) |
| `fxReverbDelete` | list | Presets / Delete Preset | fxReverbPresets | implemented (menu: 4 rows/plain) |
| `fxChorusPresets` | list | Chorus / Presets | fxChorus | implemented (menu: 3 rows/nav) |
| `fxChorusLoad` | list | Presets / Load Preset | fxChorusPresets | implemented (menu: 10 rows/plain) |
| `fxChorusSave` | list | Presets / Save Preset | fxChorusPresets | implemented (menu: 4 rows/plain) |
| `fxChorusDelete` | list | Presets / Delete Preset | fxChorusPresets | implemented (menu: 4 rows/plain) |
| `fxDelayPresets` | list | Delay / Presets | fxDelay | implemented (menu: 3 rows/nav) |
| `fxDelayLoad` | list | Presets / Load Preset | fxDelayPresets | implemented (menu: 10 rows/plain) |
| `fxDelaySave` | list | Presets / Save Preset | fxDelayPresets | implemented (menu: 4 rows/plain) |
| `fxDelayDelete` | list | Presets / Delete Preset | fxDelayPresets | implemented (menu: 4 rows/plain) |
| `settings` | list | Main Menu / Settings | mainMenu | implemented (menu: 14 rows/nav+toggle) |
| `settingsTWS` | list | Settings / TWS Pairing | settings | implemented (menu: 4 rows/plain) |
| `settingsNFC` | list | Settings / NFC | settings | implemented (menu: 3 rows/toggle) |
| `settingsEnergy` | list | Settings / Energy Management | settings | implemented (menu: 5 rows/toggle+value) |
| `settingsScreen` | list | Settings /  Screen Settings | settings | implemented (menu: 2 rows/nav+value) |
| `settingsPbSource` | list | Settings / Playback Source | settings | implemented (menu: 2 rows/plain) |
| `settingsWireless` | list | Settings / Wireless Devices | settings | implemented (menu: 3 rows/plain) |
| `wirelessStatus1` | list | Wireless / W1 | settingsWireless | implemented (menu: 5 rows/nav) |
| `wirelessStatus2` | list | Wireless / W2 | settingsWireless | implemented (menu: 5 rows/nav) |
| `soundcheck` | static | - | startup | visual only (the reference drives it from special input) |
| `soundcheckSum` | static | - | startup | visual only (the reference drives it from special input) |
| `popupRoadieDetect` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupRoadiePop` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupBTAudio` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupBTControl` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupLookForDevice` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupTWSPair` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupWirelessFound` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupWirelessPairing` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupBTPin` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupFactoryReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupSleepModeWarning` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupSleepTimeWarning` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupChannelEQReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupChannelEQPreset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupOutputEQReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupOutputEQPreset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupLimiterReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupLimiterPreset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupGateReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupGatePreset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupCompReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupCompPreset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupFxReverbReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupFxReverbPreset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupFxChorusReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupFxChorusPreset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupFxDelayReset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `popupFxDelayPreset` | overlay | - | - | implemented (overlay on lv_layer_top; the page underneath stays mounted) |
| `knobSnake` | egg | - | startup | deliberate deviation: placeholder screen, the snake game is not modelled |

## Pixel parity with the reference (how it is measured)

The acceptance criterion is "does it look like `Tymphany-LCD-160x128.html`", so
the project ships a real pixel-diff loop instead of screenshots that only a
human can judge:

```
tools/tymphany-refs.mjs          turn the prototype into one query-driven 160x128 harness
  (shots/reference-src/ref-flat.html;  the prototype draws its LCD at 3x inside a
   desk mockup, the harness pins it to 1x and hides the desk)
MCP render_reference { queries } one call renders shots/reference/<page>.png from
                                 ref-flat.html?page=<page> - no per-page HTML files
MCP render_frames                LVGL software snapshot of every screen
  -> shots/sdl/<page>.png        the current side, exactly 160x128
MCP compare_screens              per-page diff ratio, region hints, widget attribution
  -> shots/diff/<page>.json      and shots/summary-sdl.json
```

Four things had to become true for that comparison to mean anything:

1. **The LCD is 160x128, like the reference.** The prototype's `ROTATE: ...`
   hint line lives *under* the LCD, in the device chrome, not on the glass, so
   the 12 px strip this project used to draw at y=128..139 was removed together
   with the display resize. Every page is now exactly the reference's size.
2. **The prototype's own typeface is used.** Its two TTFs are embedded in the
   HTML; `tools/tymphany-extract-fonts.py` pulls them out and
   `tools/tymphany-fonts.py` converts Titillium Web 600 to LVGL fonts with
   `lv_font_conv` (10/12/14/16/24 px, ASCII + `°` `—` `•`). The converter's
   output lives in `ui/fonts/`, the IR lists it as `kind: "file"`, and
   `assets.h` declares it. That removed the "everything is 10 % wider than the
   reference" class of diff that LVGL's built-in Montserrat caused.
3. **The backlight filter is modelled.** The prototype renders the whole panel
   with `filter: brightness(0.675)` (`lcdContrast = 50`). The view hook draws
   one 32 % black layer over `lv_layer_top()`, which reproduces the dimmed
   palette (background 32/40/48 -> 22/27/32, white -> 172) and keeps the design
   colours semantic.
4. **`SNAP` captures what the user sees.** The HUD, the dim layer and the
   popup overlay live on `lv_layer_top()`, which the old snapshot skipped
   entirely. `engine/host/main_sdl.c` now snapshots the screen and composites
   the top layer over it (source-over), and refreshes the view first so a frame
   taken right after `GOTO` is not the previous page's HUD.

Result on the 76 non-overlay pages (all 76 render at 160x128):

| run | mean diff ratio | worst page | median |
|---|---|---|---|
| before (160x140, Montserrat, no HUD in the frame) | 17.2 % | 26.5 % (`settingsEnergy`) | 16.6 % |
| after | **8.4 %** | 18.1 % (`fxDelayLoad`, marquee) | 7.8 % |

`startup` is down to 4.1 %, the plain `*Delete` preset pages to ~5.1 %,
`mainMenu` to 6.3 %, `channelEQ` to 8.4 %, `settingsScreen` to 10.7 %.

Two things are *not* expected to reach zero:

* **Text rasterisation.** Chromium draws light-on-dark text with its hinting
  engine and gamma-corrected grayscale AA; opentype.js (what `lv_font_conv`
  uses) produces lighter stems for the same glyph bounds, advance and colour.
  `tools/tymphany-font-gamma.py` applies a mild (gamma 0.5) alpha boost to the
  4 bpp glyph bitmaps to close part of that gap, but the region hints still say
  "font rasterisation / antialiasing" on text-heavy pages.
* **The prototype's marquee.** When the focused row's caption measures wider
  than 100 px, the HTML duplicates the string inside a `<span>` and animates it
  leftwards over 4 s (`@keyframes marquee`). A screenshot catches it at an
  arbitrary phase, so the reference row shows the caption twice (e.g.
  `Simple Quarters  Simple Quarters`) while the LVGL row shows it once and
  clips. Long first rows (`fxDelayLoad`, `settings`, `ducking`) are the pages
  where this dominates the ratio; reproducing an animation frame is not
  meaningful, so it is left alone.

## Deliberate deviations (and why)

1. **The reference's hint line is not part of the LCD.** In the prototype it is
   the row of key hints under the device (`ROTATE: ... ENTER: ... ESC: ...`).
   The old 160x140 canvas drew it inside the glass; that is gone. The text now
   only lives in the overlay/README documentation, not on the LCD.
2. **The status bar is a view-layer HUD.** The reference repeats it on every
   page; here it is drawn once on `lv_layer_top()` from `user/app_view_hooks.c`
   instead of 76 copies of the same widgets: 10x10 speaker bitmap at x=66, the
   level number at 78, the Bluetooth glyph at 105, the 16x10 battery bitmap at
   115 and `78%` at 132, all 10 px - the reference's geometry.
3. **The row/nav arrows are hand-drawn bitmaps.** The prototype's `▸` (U+25B8)
   is missing from both embedded TTFs and from Montserrat's built-in glyph set,
   so the browser fell back to a system symbol font. Both arrows are therefore
   traced pixel for pixel from the reference PNG (`assets/arrow_nav.png` 5x4,
   `assets/arrow_row.png` 6x5, pure white). The nav arrow is an `image` widget;
   each list row's arrow is an `image` widget named `rN_a`, and
   `core/generator.py` moves/hides it together with its row (`rN_v` stays as the
   menu's value widget but is an invisible 1 px stub). That keeps the scroll
   window, the hide-on-scroll rule and the exact triangle.
4. **Row values are the reference's initial strings.** `0 dB`, `OFF` are baked
   from the reference's first state. Adjusting a `value` row moves the Model
   field (and `STATE` shows it), but the widget text does not reformat itself
   yet - that needs a value formatter in the display-bind layer.
5. **Overlay titles for the preset confirms are generic** (`Load Preset?`).
   The reference builds them from the current preset name; the overlay table
   carries a static title per overlay id. The confirm box itself is the
   reference's: 136x104 at (12,12), 2 px white border, 14 px centred title,
   68x21 buttons with a 2 px border and the accent fill on the selected one.
6. **`ESC` while adjusting.** The runtime menu consumes `BACK` only for its own
   adjust session; a device BACK therefore leaves adjust mode *and* would also
   navigate, so the menu is declared without `back_command` and BACK always
   navigates. `PUSH` leaves adjust mode, like ENTER:OK in the reference.
7. **`lock`** is visual only: the 64x64 padlock (`assets/lock_big.png`, traced
   from the reference SVG and colour-matched to within 0.8/255) and the three
   text lines at y=69/85/101 are there, but holding knob 1 + 3 for three
   seconds is not modelled (no long-press gesture in the IR).
8. **`soundcheck` / `soundcheckSum`** show the reference's static text at its
   real sizes (24 px dB readout, 14 px gain line, split left/right rows); the
   live level meter is not modelled.
9. **`knobSnake`** (the hidden easter egg) reproduces the reference's "ready"
   splash (HUD bar, 24 px SNAKE title, two 12 px prompt lines) but not the
   game itself - the snake needs a 1-D playing field and its own input mapping,
   which does not fit the menu/arc architecture cheaply.
10. **Popups are confirm-only.** Message popups (wide 140x108 box) and the PIN
    popup are drawn as the confirm box with their title; the reference has
    three more variants (message, pin, roadie-detect dots). They are overlays,
    so they are outside the 76-page pixel batch.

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

Two more probes were added for the pixel work: `tools/tymphany-nav-probe.mjs`
runs the prototype's own script against a DOM stub and resolves every page's
`title()` (the older scrape recorded an empty nav bar for the ten channel pages
whose title is a function), and `tools/tymphany-refs.mjs --emit .ref-harness`
writes one 1:1 HTML file per page because `render_reference` takes a file path
and cannot carry `?page=`.

The layout itself is now a single declarative patch rather than 1 000 widget
calls: `tools/tymphany-layout-patch.py` reads the spec + the resolved titles +
the reference PNGs (it measures where the prototype actually put the nav arrow
and sub text) and emits `mcp-steps/_layout-patch.xml`, which
`apply_layout_xml` applies to the whole design in one call. The typeface chain
is `tools/tymphany-extract-fonts.py` (the two TTFs embedded in the HTML) ->
`tools/tymphany-fonts.py` (lv_font_conv -> `ui/fonts/ui_font_TITILLIUM_*.c`) ->
`tools/tymphany-font-gamma.py` (a mild alpha gamma, because opentype.js
rasterises lighter than the browser's hinted text; metrics are untouched).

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
python -m core.cli check    TymphanyPA   # valid: true (layer direction enforced)
python -m core.cli build    TymphanyPA   # ok: true (sim_sdl.exe ~1.45 MB text)
node tools/design-parity.mjs TymphanyPA  # 3996 geometry/style checks, 224 edges, 73 commands
node scripts/mcp-cli.mjs --steps projects/TymphanyPA/mcp-steps/steps-sim.json
```

Pixel parity (the acceptance loop; ~3 min for all 76 pages):

```
node tools/tymphany-refs.mjs                    # shots/reference-src/ref-flat.html (query-driven)
python tools/tymphany-ref-steps.py              # -> mcp-steps/_refs.json (ONE query batch)
node scripts/mcp-cli.mjs --steps projects/TymphanyPA/mcp-steps/_refs.json
python -m core.cli frames TymphanyPA            # -> shots/sdl/*.png (76 exact frames)
python -m core.cli pixel-compare TymphanyPA     # -> shots/diff/*, shots/summary-sdl.json
```

`render_reference` now takes the page selector directly (`query: "page=mainMenu"`,
or a whole `queries: [...]` batch), so the reference side no longer needs one
generated HTML file per page. `render_frames` returns only screen/path/size per
frame unless `include_state` is asked for, which keeps a 76-page run's JSON at
tens of KB instead of megabytes.

Re-running after a design edit: `tools/tymphany-layout-patch.py` ->
`tools/tymphany-patch-steps.py` -> `mcp-cli _patch-only.json` -> `core.cli build`
-> `python -m core.cli frames TymphanyPA` -> `python -m core.cli pixel-compare
TymphanyPA`. Writing the 2.9 MB design file is atomic and retried inside the
bridge now (it used to fail intermittently with `UNKNOWN: open ...` when another
process held the file).

For large edits prefer the file form of the layout tools: `get_layout_xml
{ out_file }` writes the markup, edit that file, then `apply_layout_xml { file }`;
a 100-page document is ~220 KB and does not belong in a tool argument.

`capture_editor_canvas` renders 76/76 pages through EEZ Studio's own LVGL
canvas (`shots/canvas/`), which doubles as the "the design file still opens and
builds in Studio" check after the font/bitmap/style changes.

The sim script walks startup -> mainMenu -> input -> inputCH12 -> channelEQ,
opens and closes an overlay (the EQ reset confirm), and walks BACK to the start,
capturing `shots/01..12*.png` on the way.
