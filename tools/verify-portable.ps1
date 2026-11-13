<#
.SYNOPSIS
  Export KnobDash in portable mode, build against engine/vendor/lvgl (no SDL),
  run the headless example with the sim-equivalent CMD script, assert 9 transitions.
#>
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

function Step([string]$msg) { Write-Host "`n==== $msg ====" -ForegroundColor Cyan }
function Fail([string]$msg) { Write-Host "FAIL: $msg" -ForegroundColor Red; exit 1 }
function Pass([string]$msg) { Write-Host "PASS: $msg" -ForegroundColor Green }

# MinGW / cmake from workbench detect script when present.
$detect = Join-Path $Root "scripts\detect_env.ps1"
if (Test-Path $detect) {
  & $detect
}

$OutRoot = Join-Path $Root "dist\portable-check"
$Bundle = Join-Path $OutRoot "KnobDash-mvp"
$LvglDir = Join-Path $Root "engine\vendor\lvgl"
$Script = Join-Path $Root "tools\portable-knobdash-script.txt"

if (-not (Test-Path (Join-Path $LvglDir "lvgl.h"))) {
  Fail "LVGL vendor missing at $LvglDir (run scripts/fetch_lvgl first)"
}

Step "1 export KnobDash --portable"
python -m core.cli export KnobDash --portable --out $OutRoot
if ($LASTEXITCODE -ne 0) { Fail "export failed ($LASTEXITCODE)" }
if (-not (Test-Path (Join-Path $Bundle "mvp\mvp_app.h"))) {
  Fail "missing mvp/mvp_app.h in $Bundle"
}

Step "2 refuse PC-shaped leakage"
$leakPatterns = @("port/sdl", "port\sdl", "host/", "host\", "engine/", "engine\")
Get-ChildItem -Path $Bundle -Recurse -File | ForEach-Object {
  $rel = $_.FullName.Substring($Bundle.Length).TrimStart("\", "/")
  foreach ($p in $leakPatterns) {
    if ($rel -like "*$p*") { Fail "portable tree contains forbidden path: $rel" }
  }
  if ($_.Extension -match '\.(c|h|txt|md|cmake)$') {
    $text = Get-Content -LiteralPath $_.FullName -Raw -ErrorAction SilentlyContinue
    if ($text -match 'SDL2/SDL\.h|port_sdl|#include\s*[<"]SDL') {
      Fail "portable file references SDL: $rel"
    }
  }
}
if (Test-Path (Join-Path $Bundle "lvgl")) { Fail "portable tree must not copy lvgl/" }
if (Test-Path (Join-Path $Bundle "port")) { Fail "portable tree must not contain port/" }
if (Test-Path (Join-Path $Bundle "host")) { Fail "portable tree must not contain host/" }
Pass "no SDL / host / bundled lvgl"

Step "3 cmake configure + build (LVGL_DIR only, no SDL)"
$BuildDir = Join-Path $Bundle "build"
function ConvertTo-CmakePath([string]$p) { return ($p -replace '\\', '/') }
$lvglCmake = ConvertTo-CmakePath $LvglDir
$bundleCmake = ConvertTo-CmakePath $Bundle
$buildCmake = ConvertTo-CmakePath $BuildDir

$genArgs = @()
if ($env:CMAKE_GENERATOR) { $genArgs += @("-G", $env:CMAKE_GENERATOR) }

# LVGL core is ~450 translation units; a serial build takes 15+ minutes.
# LVGL is C only and its objects are independent, so parallel is safe here.
$jobs = [Environment]::ProcessorCount
if ($env:MVP_JOBS) { $jobs = [int]$env:MVP_JOBS }
if ($jobs -lt 1) { $jobs = 1 }
Write-Host "  building with -j $jobs"

& cmake -S $bundleCmake -B $buildCmake @genArgs "-DLVGL_DIR=$lvglCmake" -DCMAKE_BUILD_TYPE=Release
if ($LASTEXITCODE -ne 0) { Fail "cmake configure failed" }
& cmake --build $buildCmake --config Release --parallel $jobs
if ($LASTEXITCODE -ne 0) { Fail "cmake build failed" }

$exe = Join-Path $BuildDir "KnobDash_portable_example.exe"
if (-not (Test-Path $exe)) {
  $exe = Join-Path $BuildDir "KnobDash_portable_example"
}
if (-not (Test-Path $exe)) {
  $cand = Get-ChildItem -Path $BuildDir -Recurse -Filter "KnobDash_portable_example*" -File -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if ($cand) { $exe = $cand.FullName }
}
if (-not (Test-Path $exe)) { Fail "portable example binary not found under $BuildDir" }

Step "4 run headless scripted transitions"
$outLog = Join-Path $BuildDir "portable-run.log"
# Native stderr (the presenter's own log) must not abort the script under
# $ErrorActionPreference = "Stop"; capture every stream to the log instead.
$prev = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $exe $Script *> $outLog
$rc = $LASTEXITCODE
$ErrorActionPreference = $prev
Get-Content -LiteralPath $outLog | Out-Host
if ($rc -ne 0) { Fail "portable example exited $rc" }

$states = @()
Get-Content -LiteralPath $outLog | ForEach-Object {
  if ($_ -match '^STATE\s+') { $states += $_ }
}
if ($states.Count -lt 10) {
  Fail "expected >=10 STATE lines (boot + 9 cmds), got $($states.Count)"
}

function Get-Field([string]$line, [string]$name) {
  if ($line -match ("(?:^|\s)" + [regex]::Escape($name) + "=([^\s]+)")) {
    return $Matches[1]
  }
  return $null
}

# 9 transitions mirroring projects/KnobDash/mcp-steps/steps-sim.json asserts
$checks = @(
  @{ i = 0; screen = "RIDE" },
  @{ i = 1; screen = "TRIP" },
  @{ i = 2; screen = "SETTINGS"; focus_settings = "0"; adjust_settings = "0" },
  @{ i = 3; focus_settings = "1" },
  @{ i = 4; adjust_settings = "1" },
  @{ i = 5; units = "1" },
  @{ i = 6; screen = "RIDE"; units = "1" },
  @{ i = 8; adjust_settings = "1"; focus_settings = "0" },
  @{ i = 9; backlight = "70" }
)

$n = 0
foreach ($c in $checks) {
  $n++
  $line = $states[$c.i]
  foreach ($key in $c.Keys) {
    if ($key -eq "i") { continue }
    $got = Get-Field $line $key
    if ($got -ne $c[$key]) {
      Fail "transition #$n ($key): want $($c[$key]) got '$got' in: $line"
    }
  }
  Pass "transition #$n ok"
}

Write-Host ""
Pass "portable KnobDash: 9/9 transitions"
exit 0
