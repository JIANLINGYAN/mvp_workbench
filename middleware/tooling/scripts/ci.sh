#!/usr/bin/env bash
# Component CI gate — the runnable definition behind .github/workflows/ci.yml.
# See middleware/docs/CI.md. Host packages (gcc/cmake/SDL2/Node) are provisioned
# by the platform workflow before this script runs.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$ROOT"
PROJECT="${AIUI_CI_PROJECT:-test_examples/demo-2s}"

python3 -m unittest discover -s middleware/tests/python -v
python3 -m middleware.tooling.vision.cli selftest

./middleware/bin/aiui fetch-lvgl --project "$PROJECT" --version 9.5.0 --json
./middleware/bin/aiui gen --project "$PROJECT" --force --json
./middleware/bin/aiui build --project "$PROJECT" --clean --json
./middleware/bin/aiui test --project "$PROJECT" --json
./middleware/bin/aiui verify --project "$PROJECT" --no-build --json
