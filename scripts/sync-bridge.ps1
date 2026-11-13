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
$SrcBridge = Join-Path $EezStudio "build\mvp-bridge"
$DstBridge = Join-Path $WbRoot "EEZ-Studio-MVP\resources\app\build\mvp-bridge"
$SrcIoWindow = Join-Path $EezStudio "build\io-window"
$DstIoWindow = Join-Path $WbRoot "EEZ-Studio-MVP\resources\app\build\io-window"
# Studio UI (ProjectEditor / layout-models / main) also lands under build/;
# sync the whole tree so portable EEZ Studio picks up non-bridge changes.
$SrcBuildRoot = Join-Path $EezStudio "build"
$DstBuildRoot = Join-Path $WbRoot "EEZ-Studio-MVP\resources\app\build"

function Write-Step([string]$msg) { Write-Host "[sync-bridge] $msg" }

function Sync-Tree([string]$Src, [string]$Dst) {
    if (-not (Test-Path -LiteralPath $Src)) {
        throw "missing sync source: $Src"
    }
    New-Item -ItemType Directory -Force -Path $Dst | Out-Null
    $rcArgs = @(
        $Src, $Dst, "*.*", "/E", "/XO", "/R:1", "/W:1",
        "/NFL", "/NDL", "/NJH", "/NJS", "/NP"
    )
    & robocopy @rcArgs | Out-Null
    if ($LASTEXITCODE -ge 8) {
        throw "robocopy failed ($LASTEXITCODE): $Src -> $Dst"
    }
}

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

if (-not (Test-Path -LiteralPath (Join-Path $SrcBridge "mcp-server.js"))) {
    throw "missing compiled bridge: $SrcBridge\mcp-server.js"
}

Write-Step "sync $SrcBuildRoot -> $DstBuildRoot (bridge + io-window + Studio UI)"
Sync-Tree $SrcBuildRoot $DstBuildRoot

# Explicit checks so a missing gulp copy of io-window fails loudly.
if (-not (Test-Path -LiteralPath (Join-Path $SrcIoWindow "index.html"))) {
    throw "missing io-window build: $SrcIoWindow\index.html (gulp copy should land packages/io-window)"
}
if (-not (Test-Path -LiteralPath (Join-Path $DstIoWindow "index.html"))) {
    throw "io-window not synced to portable: $DstIoWindow\index.html"
}

Write-Step "ok"
Write-Host "  source : $SrcBridge"
Write-Host "  portable: $DstBridge"
Write-Host "  io-window: $DstIoWindow"
