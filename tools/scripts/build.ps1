$ErrorActionPreference = "Stop"

# Detect / inject PATH + SDL2_DIR before _common.
$detect = Join-Path $PSScriptRoot "detect_env.ps1"
& $detect
if ($LASTEXITCODE -ne 0) {
  throw "Environment check failed. See tools\toolchain\INSTALL_TOOLCHAIN_WIN.txt"
}

. "$PSScriptRoot\_common.ps1"

function ConvertTo-CmakePath([string]$p) {
  if (-not $p) { return $p }
  return ($p -replace '\\', '/')
}

Write-Host "[build] engine=$EngineRoot"
if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) {
  throw "cmake not found after detect"
}
if (-not (Get-Command gcc -ErrorAction SilentlyContinue)) {
  throw "gcc not found after detect"
}

$Example = if ($env:SIM_EXAMPLE) { $env:SIM_EXAMPLE } else { "KnobDash" }
$buildDir = Join-Path $EngineRoot "build"
$cmakeArgs = @("-S", $EngineRoot, "-B", $buildDir, "-DCMAKE_BUILD_TYPE=Debug", "-DSIM_EXAMPLE=$Example")
if ($env:CMAKE_GENERATOR) {
  $cmakeArgs += @("-G", $env:CMAKE_GENERATOR)
}

$sdlDirNative = $null
if ($env:SDL2_DIR) {
  $sdlDirNative = $env:SDL2_DIR
} elseif (Test-Path (Join-Path $WbRoot "tools\toolchain\sdl2\include\SDL2\SDL.h")) {
  $sdlDirNative = (Resolve-Path (Join-Path $WbRoot "tools\toolchain\sdl2")).Path
}
if ($sdlDirNative) {
  $sdlCmake = ConvertTo-CmakePath $sdlDirNative
  $env:SDL2_DIR = $sdlCmake
  $cmakeArgs += "-DSDL2_DIR=$sdlCmake"
  Write-Host "[build] SDL2_DIR=$sdlCmake"
}

& cmake @cmakeArgs
if ($LASTEXITCODE -ne 0) { throw "cmake configure failed" }

& cmake --build $buildDir
if ($LASTEXITCODE -ne 0) { throw "cmake build failed" }

Write-Host ""
Write-Host "simulator: $(Join-Path $buildDir 'sim_sdl.exe')"
