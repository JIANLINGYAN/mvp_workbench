# Shared path resolution for the three top-level trees:
#   middleware/  framework (the product)
#   examples/    test apps (not versioned)
#   tools/       engine, scripts, vision, mcp, toolchain
$script:ScriptsDir = $PSScriptRoot
$script:WbRoot     = (Resolve-Path (Join-Path $ScriptsDir "..\..")).Path
$script:ToolsRoot  = (Resolve-Path (Join-Path $WbRoot "tools")).Path
$script:EngineRoot = (Join-Path $ToolsRoot "engine")
$script:Toolchain  = (Join-Path $ToolsRoot "toolchain")

$env:AIDOGUI_WB_ROOT     = $script:WbRoot
$env:AIDOGUI_TOOLS_ROOT  = $script:ToolsRoot
$env:AIDOGUI_ENGINE_ROOT = $script:EngineRoot
$env:AIDOGUI_TOOLCHAIN   = $script:Toolchain

$script:EngineBuild = Join-Path $EngineRoot "build"
$script:LvConf      = Join-Path $EngineRoot "lv_conf.h"

# Win → CMake: paths with \ get eaten by MinGW make/ld. Prefer / for SDL2_DIR.
function ConvertTo-CmakePath([string]$p) {
  if (-not $p) { return $p }
  return ($p -replace '\\', '/')
}

# Load the portable toolchain into this process PATH.
$envBat = Join-Path $Toolchain "env.bat"
if (Test-Path $envBat) {
  $tb = $Toolchain
  $env:PATH = "$tb\mingw64\bin;$tb\cmake\bin;$tb\sdl2\bin;$env:PATH"
}
