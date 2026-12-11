#!/usr/bin/env bash
# Build the SDL simulator (LVGL + SDL2 + the KnobDash example + aiui SDK).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BUILD="${1:-$ROOT/tools/engine/build}"
JOBS="${JOBS:-$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)}"

cmake -S "$ROOT/tools/engine" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release
cmake --build "$BUILD" -j "$JOBS"

echo
echo "simulator: $BUILD/sim_sdl"
echo "run it:    $BUILD/sim_sdl"
