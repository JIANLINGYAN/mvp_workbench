#!/usr/bin/env bash
# Build the generic SDL simulator for one example.
#   ./tools/scripts/build.sh                 # KnobDash
#   SIM_EXAMPLE=AA_device ./tools/scripts/build.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
EXAMPLE="${SIM_EXAMPLE:-KnobDash}"
BUILD="${1:-$ROOT/tools/engine/build}"
JOBS="${JOBS:-$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)}"

cmake -S "$ROOT/tools/engine" -B "$BUILD" \
      -DCMAKE_BUILD_TYPE=Debug -DSIM_EXAMPLE="$EXAMPLE"
cmake --build "$BUILD" -j "$JOBS"

echo
echo "simulator: $BUILD/sim_sdl  (example: $EXAMPLE)"
echo "panel:     python tools/panel/panel.py --example $EXAMPLE"
