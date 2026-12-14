# AGENTS.md — developing the aiui component

This repository is the component itself (runtime SDK + generator + skills +
tooling). For projects that *use* aiui, see
`middleware/generator/aiui/templates/AGENTS.md`.

## Ground rules

- **Live markup is the design truth (default):** `design/*.ui.xml` (UI-MARKUP v1,
  pinned to LVGL 9.5.0) is compiled to `ui.bin` and rendered by the real LVGL
  loader in `aiui live`. C is generated from that design, never hand-written
  first.
- **Legacy HTML is frozen:** `test_examples/demo-2s` keeps the old
  `prototype.spec.json` → `prototype.html` path for compatibility only. It is
  accepted with `GATE_LEGACY` warnings (`lint` `L009`); do not create new HTML
  approvals and do not hand-edit legacy artifacts.
- **Never bypass the approval gate:** `design approve` only accepts
  `--receipt <file>` from a human-in-the-console live session. `--confirmation`
  alone is rejected; MCP has no approve tool. `gen`/`extract`/`lint` verify the
  receipt, the deterministic build and the coverage/audit.
- **No raw UI code in new designs:** do not write HTML/CSS/JS, `rules_js`, or
  free-form C in `design/*.ui.xml`. Complex logic belongs in the C M side
  (`app/src/user_*.c`) with scenarios/traces.
- **LVGL is pinned to 9.5.0.** The allowed vocabulary is curated in
  `middleware/generator/aiui/ui_vocab.py` and grounded in
  `lvgl95_vocab.json`, generated from the vendored 9.5.0 source by
  `middleware/tooling/scripts/gen_lvgl_vocab.py`. Do not hand-edit the
  manifest; do not add 9.6/LVGL-Pro-XML features.
- **Keep the generator deterministic:** stable ordering, no timestamps in
  generated code, hashes in manifests.
- `test_examples/demo-2s/design/approved/*` and all projection files are
  regression artifacts. Change them only by running the CLI, never by editing.
- **Python standard library only** (3.10+). The live/legacy C path needs
  gcc/cmake/SDL2/LVGL 9.5.0 (`tools/` via
  `middleware/tooling/scripts/bootstrap.sh`); the live path needs no browser
  for the console, and Chrome/Edge is only required for legacy HTML shots.

## Common tasks

```bash
# live acceptance (real LVGL sim -> scenarios -> inspect/apply -> console
# approval -> receipt -> extract/lint/gen --check); runs on a temp project
python3 middleware/tooling/scripts/live_smoke.py
python3 middleware/tooling/scripts/bench_live.py

# live session on a project that has design/app.ui.xml (console on :8787)
./middleware/bin/aiui live --project <dir> --sim real
./middleware/bin/aiui live status --project <dir> --json
./middleware/bin/aiui live scenario --project <dir> --name <scenario> --json

# receipt approval + frozen artifacts (human console first; never --confirmation)
./middleware/bin/aiui design approve --project <dir> --receipt design/approved/receipt.json --json
./middleware/bin/aiui gen --project <dir> --check --json
./middleware/bin/aiui lint --project <dir> --json

# legacy frozen fixture: full generation/build/test/verify loop
./middleware/bin/aiui gen --project test_examples/demo-2s --force --json
./middleware/bin/aiui build --project test_examples/demo-2s --clean --json
./middleware/bin/aiui test --project test_examples/demo-2s --json
./middleware/bin/aiui verify --project test_examples/demo-2s --json
./middleware/bin/aiui panel --project test_examples/demo-2s   # dev only

# tests / CI
python3 -m unittest discover -s middleware/tests/python -v                        # default; real-sim tests skip
AIUI_TEST_TOOLCHAIN=1 python3 -m unittest discover -s middleware/tests/python -v  # includes real sandbox sim
AIUI_TEST_BROWSER=1 python3 -m unittest discover -s middleware/tests/python -v    # optional legacy browser tests
python3 middleware/tooling/scripts/gen_lvgl_vocab.py --check                      # vocab drift (needs LVGL source)
./middleware/tooling/scripts/ci.sh                                                # full component gate
make -C middleware test                                                           # C runtime + UI loader

# portable toolchain (no root)
./middleware/tooling/scripts/bootstrap.sh
```

## If you add a feature

1. Extend the relevant contract first: `middleware/docs/UI-MARKUP.md`,
   `UI-BIN.md`, `LIVE-API.md`, or `WORKFLOW.md` (legacy: `PROTO-SPEC.md`).
2. Add validation with a stable code (`UIxxx` / `DRAFTxxx` / `GATE_*` / `L0xx` /
   `SPxxx`) and a repair hint; keep pinning to LVGL 9.5.0.
3. Add a unit/integration test and run it; toolchain tests are gated by
   `AIUI_TEST_TOOLCHAIN=1`, browser tests by `AIUI_TEST_BROWSER=1`.
4. Regenerate examples through the CLI (live: `live_smoke.py`; legacy:
   `gen`/`build`/`test`/`verify`) and include hashes/report evidence.
5. Update `middleware/skills/` and `middleware/docs/` if the agent workflow
   changes; keep `README.md`/`AGENTS.md` live-first.
