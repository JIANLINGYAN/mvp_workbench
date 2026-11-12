<#
.SYNOPSIS
    Rebuild mvp-bridge TypeScript and sync the prebuilt JS into the portable Studio.

.DESCRIPTION
    The portable Electron app loads MCP tools from
    EEZ-Studio-MVP/resources/app/build/mvp-bridge/*.js, while sources live in
    eez-studio/packages/mvp-bridge/*.ts. After editing the bridge:

        powershell -ExecutionPolicy Bypass -File scripts\sync-bridge.ps1

    This runs `npm run build-src` in eez-studio and copies build/mvp-bridge into
    the portable resources tree (and the eez-studio build folder stays the
    canonical compile output).
#>
param(
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$WbRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$EezStudio = Join-Path $WbRoot "eez-studio"
$SrcBuild = Join-Path $EezStudio "build\mvp-bridge"
$DstBuild = Join-Path $WbRoot "EEZ-Studio-MVP\resources\app\build\mvp-bridge"

function Write-Step([string]$msg) { Write-Host "[sync-bridge] $msg" }

if (-not $SkipBuild) {
    Write-Step "npm run build-src"
    Push-Location $EezStudio
    try {
        npm run build-src
        if ($LASTEXITCODE -ne 0) { throw "build-src failed with exit $LASTEXITCODE" }
    } finally {
        Pop-Location
    }
}

if (-not (Test-Path -LiteralPath (Join-Path $SrcBuild "mcp-server.js"))) {
    throw "missing compiled bridge: $SrcBuild\mcp-server.js"
}

Write-Step "sync $SrcBuild -> $DstBuild"
New-Item -ItemType Directory -Force -Path $DstBuild | Out-Null
$args = @(
    $SrcBuild, $DstBuild, "*.*", "/E", "/XO", "/R:1", "/W:1",
    "/NFL", "/NDL", "/NJH", "/NJS", "/NP"
)
& robocopy @args | Out-Null
if ($LASTEXITCODE -ge 8) {
    throw "robocopy failed ($LASTEXITCODE): $SrcBuild -> $DstBuild"
}

Write-Step "ok"
Write-Host "  source : $SrcBuild"
Write-Host "  portable: $DstBuild"
