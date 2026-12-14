# Live data-driven sandbox (`middleware/generator/aiui/live.py`)

This directory holds the C side of the **live** backend: the data-driven
simulator that loads `ui.bin` through the C loader (`middleware/src/ui_data.c`)
instead of linking generated `ui_screens.c`.  The Python side
(`middleware/generator/aiui/live.py`) compiles the markup and owns the sandbox.

## Pipeline

```
design/*.ui.xml  --A(ui_markup)-->  canonical IR  --B(ui_bin)-->  ui.bin
                                                                   |
 .aiui/live/contract/gen/aiui/contract_gen.{h,c}   (schema, ids, min/max)
 .aiui/live/app/src/{app_model,presenter}.c        (M side: rules, nav)
 .aiui/live/sim/{ui_fonts_live.c,live_meta.h}      (builtin fonts, cmd keys)
                         |
                         v
  host/sim_main.c + engine/live/ui_data_runtime.c + engine/live/sim_app_data.c
  + src/ui_data.c + src/lvgl_view.c + LVGL 9.5.0 + SDL2
                         |
                         v
               .aiui/live/build/aiui_live_sim
```

Everything the sandbox writes stays under `<project>/.aiui/live/`; shots go to
`design/shots/` and traces to `design/traces/`.  The official projections
(`contract/`, `ui/`, `design/approved/`, `reference/`) are never touched.

## Files

| file | purpose |
|---|---|
| `ui_data_runtime.[ch]` | `ui_runtime.h`-equivalent surface on top of `aiui_ui_view_create`; `aiui_ui_reload_from_file()` hot swap (keeps old db/view on a bad bin, preserves subjects + current screen by name) |
| `sim_app_data.c` | the data-driven `sim_app_t`: init/tick via generated presenter + `aiui_ui_create/pump`, pipe hooks (CMD/EVENT/TAP/SET/STATE/TREE?/PERF?/WIDGETS?/SCREEN), and the weak `aiui_live_sim_reload` used by the `RELOAD` pipe command |
| `../../host/sim_main.c` | generic host, unchanged except the additive `RELOAD` command (weak hook: generated-C sims answer `ERR reload unsupported`) |

## Hot reload

Given `markup edit -> ui.bin`:

1. recompute A/B; the new `ui.bin` is written atomically (the old file stays
   valid until the compile succeeds — bad markup keeps the last good UI);
2. if only UI data changed, send `RELOAD`:
   `aiui_ui_reload()` swaps the db, the old `aiui_view` is destroyed and a new
   one is built (LVGL observers/subjects live in the view), then the current
   screen is restored by name and every cached subject value is re-published;
3. if the edit changes something compiled into C (schema/contract, rules, nav,
   theme fonts, display, screen ids), the sandbox sources are regenerated, the
   sim is rebuilt incrementally and restarted with the subject/screen state
   replayed through `STATE` (the generated presenter is extended with
   `aiui_live_subject_replay()` so the M-side model stays in sync).

Measured on this desktop (240x240 fixture, headless SDL dummy, warm sandbox):

| step | ms |
|---|---|
| cold configure+build of the sandbox (LVGL included) | ~13-16 s |
| attribute-only markup edit -> visible UI (full A+B+RELOAD) | ~15-25 ms |
| schema/presenter change -> rebuild + restart + state replay | ~1.1 s |
| 10x reload loop | heap delta < 1 KB, no leak |

## Tests / CI headless path

`middleware/tests/python/test_live.py` builds and drives the real sim headless
(`SDL_VIDEODRIVER=dummy`, `--pipe`).  It is gated because it needs the portable
toolchain:

```bash
export PATH="$PWD/tools/bin:$PATH"
AIUI_TEST_TOOLCHAIN=1 python3 -m unittest middleware.tests.python.test_live -v
```

The suite covers: sandbox build, compile->bin determinism, CMD/EVENT/TAP/SET
against the real LVGL widgets, real PNG frames under `design/shots/`, an
attribute edit hot reload (<100 ms, subject + screen preserved), bad markup
keeping the old UI, a reload loop with a flat LVGL heap, a schema change
rebuild, the polling watcher, and "no writes outside `.aiui/live/`/`design/shots`".

## Wiring for the console (E/F/G/J)

`live.py` exposes Python functions, no CLI/devpanel imports:

```python
from aiui import live

runner = live.start(project)                  # start/status/reload/send/shot
runner.start_watch()                          # polling watcher + debounce
opts = live.live_session_options(project)     # {"transport_factory": ...}
server = live.start_server(project, port=0)   # E's LIVE-API v1 console + real sim
live.serve(project, port=8787)                # blocking, for `aiui live --sim real`
```

* `LiveSimTransport` implements E's injectable `Transport`
  (`state/tree/perf/frame_png/send/sim_info/load_model/close`) over the real
  sim; E's `LiveSession.reload()`/`spec_apply()` therefore hot-swap the real UI.
* `live.hash_provider()` feeds E's `hash_provider` (spec / `ui.bin` / sim
  binary sha256).  `live_api.start()` does not forward `hash_provider`, so use
  `live.start_server()`/`live.serve()` when the real build hash matters.
* `LiveRunner.reload()` returns `{"ok", "reload": {"last_ms", "ok", "count"},
  "ui_bin_sha256", "contract_sha256", "sources_changed", "compile_ms",
  "build_ms", ...}` — the shape `GET /api/status`'s `reload` object and
  `POST /api/reload` need.
