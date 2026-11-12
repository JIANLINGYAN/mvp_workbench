<#
.SYNOPSIS
    Build bridge, migrate KnobDash, re-export IR, validate/build, sim, parity.
#>
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

function Step([string]$msg) { Write-Host "`n==== $msg ====" -ForegroundColor Cyan }

Step "1 sync-bridge"
powershell -ExecutionPolicy Bypass -File scripts\sync-bridge.ps1
if ($LASTEXITCODE -ne 0) {
    Write-Host "sync-bridge failed; fallback build-src + robocopy"
    Push-Location (Join-Path $Root "eez-studio")
    npm run build-src
    if ($LASTEXITCODE -ne 0) { throw "build-src failed: $LASTEXITCODE" }
    Pop-Location
    $src = Join-Path $Root "eez-studio\build\mvp-bridge"
    $dst = Join-Path $Root "EEZ-Studio-MVP\resources\app\build\mvp-bridge"
    New-Item -ItemType Directory -Force -Path $dst | Out-Null
    robocopy $src $dst *.* /E /XO /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed: $LASTEXITCODE" }
}
Write-Host "BUILD_SRC_EXIT=0"

Step "2 migrate KnobDash"
node tools\migrate-knobdash-parity.mjs
if ($LASTEXITCODE -ne 0) { throw "migrate failed" }

Step "3 reexport + generate"
node tools\reexport-knobdash.mjs
if ($LASTEXITCODE -ne 0) { throw "reexport failed" }

Step "4 validate / check / build"
python -m core.cli validate KnobDash
if ($LASTEXITCODE -ne 0) { throw "validate failed" }
python -m core.cli check KnobDash
if ($LASTEXITCODE -ne 0) { throw "check failed" }
python -m core.cli build KnobDash
if ($LASTEXITCODE -ne 0) { throw "build failed" }

Step "5 list-tools"
node scripts\mcp-cli.mjs --list-tools
if ($LASTEXITCODE -ne 0) { throw "list-tools failed" }

Step "6 sim scenarios"
node scripts\mcp-cli.mjs --steps projects\KnobDash\mcp-steps\steps-sim.json --out projects\KnobDash\mcp-steps\result-sim.json
if ($LASTEXITCODE -ne 0) { throw "sim failed" }

Step "7 design-parity"
node tools\design-parity.mjs KnobDash
if ($LASTEXITCODE -ne 0) { throw "parity failed" }

Write-Host "`n==== ALL VERIFY STEPS DONE ====" -ForegroundColor Green
