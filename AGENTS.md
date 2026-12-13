# AGENTS.md — developing the aiui component

This repository is the component itself (runtime SDK + generator + skills +
tooling). For projects that *use* aiui, see
`middleware/generator/aiui/templates/AGENTS.md`.

## Ground rules

- Design-first: the fixed-format HTML prototype is the design truth; C is
  generated from the approved prototype, not hand-written first.
- Never bypass the approval gate. `aiui gen` is supposed to fail when the
  approval hash does not match.
- Keep the generator deterministic: stable ordering, no timestamps in generated
  code, hashes in manifests.
- `test_examples/demo-2s/design/approved/*` and all projection files are
  regression artifacts. Change them only by running the CLI, never by editing.
- Keep the generator's Python standard-library-only (3.10+); the browser is the
  only external runtime dependency of the design stage. The generated C project
  needs gcc/cmake/SDL2/LVGL (`tools/` via
  `middleware/tooling/scripts/bootstrap.sh`).

## Common tasks

```bash
# design loop on the bundled example
./middleware/bin/aiui status --project test_examples/demo-2s --json
./middleware/bin/aiui design check --project test_examples/demo-2s --json   # --render only before re-approval
./middleware/bin/aiui gen --project test_examples/demo-2s --check --json
./middleware/bin/aiui lint --project test_examples/demo-2s --json

# full generation/build/test/verify loop
./middleware/bin/aiui gen --project test_examples/demo-2s --force --json
./middleware/bin/aiui build --project test_examples/demo-2s --clean --json
./middleware/bin/aiui test --project test_examples/demo-2s --json
./middleware/bin/aiui verify --project test_examples/demo-2s --json
./middleware/bin/aiui acceptance package --project test_examples/demo-2s --json
test_examples/demo-2s/acceptance/demo-2s/run.sh
./middleware/bin/aiui panel --project test_examples/demo-2s   # dev only

# incremental generation
./middleware/bin/aiui gen --project test_examples/demo-2s --plan --json
./middleware/bin/aiui gen --project test_examples/demo-2s --json

# tests
python3 -m unittest discover -s middleware/tests/python -v
AIUI_TEST_BROWSER=1 python3 -m unittest discover -s middleware/tests/python -v

# portable toolchain (no root)
./middleware/tooling/scripts/bootstrap.sh
```

## If you add a feature

1. Extend `middleware/docs/PROTO-SPEC.md` / `middleware/docs/WORKFLOW.md` first.
2. Add validation with a stable `SPxxx` code and a repair hint.
3. Add a unit/integration test and run it; browser tests are gated by
   `AIUI_TEST_BROWSER=1`.
4. Regenerate the example through the CLI (`gen`/`build`/`test`/`verify`) and
   include the resulting hashes/report.
5. Update `middleware/skills/` if the agent workflow changes.
