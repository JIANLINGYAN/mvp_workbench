#!/usr/bin/env bash
# Component CI gate — the runnable definition behind .github/workflows/ci.yml.
# See middleware/docs/CI.md. Host packages (gcc/cmake/SDL2/Node) are provisioned
# by the platform workflow before this script runs; the portable tools/ tree is
# optional (system compilers + the fetched LVGL vendor tree are enough).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$ROOT"
PROJECT="${AIUI_CI_PROJECT:-test_examples/demo-2s}"
PY="${AIUI_PYTHON:-python3}"

# 1. Default Python suite.  Includes test_gate.py (receipt gate, no real sim)
#    plus markup/binary/loader/live/draft tests.  Browser tests stay optional
#    (AIUI_TEST_BROWSER=1) and are never forced here.
"$PY" -m unittest discover -s middleware/tests/python -v

# 2. Vision self-test.
"$PY" -m middleware.tooling.vision.cli selftest

# 3. Pinned LVGL 9.5.0 source for the fixture, then the vocabulary drift gate
#    when the source tree is present (the committed manifest must be current).
./middleware/bin/aiui fetch-lvgl --project "$PROJECT" --version 9.5.0 --json
LVGL_SOURCE=""
for candidate in tools/opt/lvgl-9.5.0 "$PROJECT/.aiui/vendor/lvgl/9.5.0"; do
  if [ -f "$candidate/lvgl.h" ]; then LVGL_SOURCE="$candidate"; break; fi
done
if [ -n "$LVGL_SOURCE" ]; then
  "$PY" middleware/tooling/scripts/gen_lvgl_vocab.py --lvgl-dir "$LVGL_SOURCE" --check
else
  echo "[ci] LVGL source not found; skipping gen_lvgl_vocab.py --check" >&2
fi

# 4. Headless live acceptance smoke: temp project from the ui-markup fixture ->
#    aiui live --sim real -> scenarios/inspect/apply -> console approve -> receipt
#    -> extract/lint/gen --check.  Needs gcc + cmake + SDL2 + LVGL; skipped with
#    a note when absent.  It never touches demo-2s.
if { [ -x tools/bin/gcc ] || command -v gcc >/dev/null 2>&1; } \
   && { [ -x tools/bin/cmake ] || command -v cmake >/dev/null 2>&1; } \
   && [ -n "$LVGL_SOURCE" ]; then
  "$PY" middleware/tooling/scripts/live_smoke.py
else
  echo "[ci] no gcc/cmake/LVGL; skipping live_smoke.py (run bootstrap.sh to enable)" >&2
fi

# 5. Legacy HTML fixture regression.  demo-2s is the frozen legacy fixture: the
#    GATE_LEGACY warning is expected and does not fail the gate.  gen --force
#    rewrites only what changed; never hand-edit the fixture or its manifest.
./middleware/bin/aiui gen --project "$PROJECT" --force --json
./middleware/bin/aiui build --project "$PROJECT" --clean --json
./middleware/bin/aiui test --project "$PROJECT" --json
./middleware/bin/aiui verify --project "$PROJECT" --no-build --json

# 6. Real-sim gate tests (receipt + build-hash chain over the sandbox sim).  They
#    key on the portable tools/ tree (tools/bin/gcc, tools/bin/cmake,
#    tools/opt/lvgl-9.5.0) and self-skip otherwise.  The non-real gate tests
#    already ran in step 1, hence the -k filter.
if [ -x tools/bin/gcc ] && [ -x tools/bin/cmake ] && [ -f tools/opt/lvgl-9.5.0/lvgl.h ]; then
  AIUI_TEST_TOOLCHAIN=1 "$PY" -m unittest discover -s middleware/tests/python \
    -p 'test_gate.py' -k RealSim -v
else
  echo "[ci] portable tools/ not bootstrapped; real-sim gate test self-skips (bootstrap.sh + AIUI_TEST_TOOLCHAIN=1 to run)" >&2
fi
