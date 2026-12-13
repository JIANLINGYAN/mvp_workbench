# AGENTS.md — developing the aiui component

This repository is the component itself (runtime SDK + generator + skills). For
projects that *use* aiui, see `generator/aiui/templates/AGENTS.md`.

## Ground rules

- Design-first: the fixed-format HTML prototype is the design truth; C is
  generated from the approved prototype, not hand-written first.
- Never bypass the approval gate. `aiui gen` is supposed to fail when the
  approval hash does not match.
- Keep the generator deterministic: stable ordering, no timestamps in generated
  code, hashes in manifests.
- `fixtures/demo-2s/design/approved/*` and all projection files are regression
  artifacts. Change them only by running the CLI, never by editing.
- Keep the generator's Python standard-library-only (3.10+); the browser is the
  only external runtime dependency of the design stage. The generated C project
  needs gcc/cmake/SDL2/LVGL (`.tools/` via `tools/scripts/bootstrap.sh`).

## Common tasks

```bash
# design loop on the fixture
./bin/aiui status --project fixtures/demo-2s --json
./bin/aiui design check --project fixtures/demo-2s --json   # --render only before re-approval
./bin/aiui gen --project fixtures/demo-2s --check --json
./bin/aiui lint --project fixtures/demo-2s --json

# full generation/build/test/verify loop
./bin/aiui gen --project fixtures/demo-2s --force --json
./bin/aiui build --project fixtures/demo-2s --clean --json
./bin/aiui test --project fixtures/demo-2s --json
./bin/aiui verify --project fixtures/demo-2s --json
./bin/aiui acceptance package --project fixtures/demo-2s --json
fixtures/demo-2s/acceptance/demo-2s/run.sh
./bin/aiui panel --project fixtures/demo-2s   # dev only

# incremental generation
./bin/aiui gen --project fixtures/demo-2s --plan --json
./bin/aiui gen --project fixtures/demo-2s --json

# tests
python3 -m unittest discover -s tests/generator -v
AIUI_TEST_BROWSER=1 python3 -m unittest discover -s tests/generator -v

# portable toolchain (no root)
./tools/scripts/bootstrap.sh
```

## If you add a feature

1. Extend `docs/PROTO-SPEC.md` / `docs/WORKFLOW.md` first.
2. Add validation with a stable `SPxxx` code and a repair hint.
3. Add a unit/integration test and run it; browser tests are gated by
   `AIUI_TEST_BROWSER=1`.
4. Regenerate the fixture through the CLI (`gen`/`build`/`test`/`verify`) and
   include the resulting hashes/report.
5. Update `skills/` if the agent workflow changes.
