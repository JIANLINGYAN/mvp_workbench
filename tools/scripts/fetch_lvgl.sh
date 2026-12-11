#!/usr/bin/env bash
# Fetch LVGL into tools/engine/vendor/lvgl_versions/<ver> and point the
# relative symlink tools/engine/vendor/lvgl at it.
set -euo pipefail
source "$(cd "$(dirname "$0")" && pwd)/_common.sh"

TAG="${TAG:-v9.3.0}"
VER="${TAG#v}"
URL="https://github.com/lvgl/lvgl/archive/refs/tags/${TAG}.zip"
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT

echo "[fetch_lvgl] ${URL}"
if command -v curl >/dev/null; then
  curl -fsSL -o "${TMP}/lvgl.zip" "${URL}"
elif command -v wget >/dev/null; then
  wget -q -O "${TMP}/lvgl.zip" "${URL}"
else
  echo "ERROR: need curl or wget"
  exit 1
fi

unzip -q "${TMP}/lvgl.zip" -d "${TMP}/out"
SRC_DIR="$(find "${TMP}/out" -maxdepth 1 -type d -name 'lvgl-*' | head -1)"

VENDOR="${AIDOGUI_ENGINE_ROOT}/vendor"
DEST="${VENDOR}/lvgl_versions/${VER}"
mkdir -p "$(dirname "${DEST}")"
rm -rf "${DEST}"
mv "${SRC_DIR}" "${DEST}"

# Relative link so the whole workbench can be moved/copied.
ln -sfn "lvgl_versions/${VER}" "${VENDOR}/lvgl"
echo "${VER}" > "${VENDOR}/lvgl_active.txt"
echo "[fetch_lvgl] ${TAG} -> ${DEST} (vendor/lvgl -> lvgl_versions/${VER})"
test -f "${VENDOR}/lvgl/lvgl.h"
