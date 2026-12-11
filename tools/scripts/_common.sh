#!/usr/bin/env bash
# Resolve the three top-level trees:
#   middleware/  framework (the product)
#   examples/    test apps (not versioned)
#   tools/       engine, scripts, vision, mcp, toolchain
set -euo pipefail
SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export AIDOGUI_WB_ROOT="$(cd "${SCRIPTS_DIR}/../.." && pwd)"
export AIDOGUI_TOOLS_ROOT="${AIDOGUI_WB_ROOT}/tools"
export AIDOGUI_ENGINE_ROOT="${AIDOGUI_TOOLS_ROOT}/engine"
export AIDOGUI_TOOLCHAIN="${AIDOGUI_TOOLS_ROOT}/toolchain"
export LV_CONF_PATH="${AIDOGUI_ENGINE_ROOT}/lv_conf.h"
export ENGINE_BUILD="${AIDOGUI_ENGINE_ROOT}/build"
