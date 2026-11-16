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
