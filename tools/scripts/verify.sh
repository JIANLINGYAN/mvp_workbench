#!/usr/bin/env bash
# One-command local verification for the design-first milestone.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

echo "== python tests =="
python3 -m unittest discover -s tests/generator -v

if [[ "${AIUI_TEST_BROWSER:-0}" == "1" ]]; then
  echo "== browser tests =="
  AIUI_TEST_BROWSER=1 python3 -m unittest discover -s tests/generator -v
fi

echo "== vision selftest =="
python3 -m tools.vision.cli selftest

echo "== design checks on a temp copy (frozen shots; no re-render) =="
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cp -R fixtures/demo-2s "$TMP/demo-2s"
./bin/aiui design check --project "$TMP/demo-2s" --json >/dev/null
./bin/aiui gen --project "$TMP/demo-2s" --force --json >/dev/null
./bin/aiui lint --project "$TMP/demo-2s" --json >/dev/null

if ./tools/scripts/bootstrap.sh --check >/dev/null 2>&1; then
  echo "== generated C pipeline =="
  ./bin/aiui build --project "$TMP/demo-2s" --clean --json >/dev/null
  ./bin/aiui test --project "$TMP/demo-2s" --json >/dev/null
  ./bin/aiui verify --project "$TMP/demo-2s" --no-build --json >/dev/null
else
  echo "== C toolchain missing; skipped build/test/verify =="
fi

echo "OK"
