#!/usr/bin/env bash
# Build the middleware out-of-tree, then build and run KnobDash against the
# installed SDK. Nothing from middleware/ is compiled inside this example.
set -euo pipefail
cd "$(dirname "$0")"

rm -rf build
make all
make test
make demo

echo
echo "frames: $(pwd)/build/shots"
ls -1 build/shots
