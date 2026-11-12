<#
.SYNOPSIS
    Build a self-contained, rebuildable AIDOGUI MVP Workbench ZIP.

.DESCRIPTION
    The package contains everything needed on a CLEAN Windows machine:
      * the modified EEZ Studio portable Electron app
      * the Python kernel (core/), build chain (scripts/) and C engine
      * the bundled MinGW/CMake/SDL2 toolchain and the LVGL 9 source tree
      * the compiled front-end / MCP server and its Node dependencies
      * every UI project in projects/ (IR + design + generated C)

    Paths are all relative: the archive can be unpacked to any drive/folder.
    Directory junctions (engine/vendor/lvgl, resources/app/build|node_modules)
    are dereferenced into real directories so the ZIP is portable.

.PARAMETER Out
    Output directory. Defaults to <workbench>/dist.

.PARAMETER NoZip
    Only stage the folder, do not create the ZIP.

.PARAMETER ZipOnly
    Skip staging and only compress an existing staging folder
    (use after a previous -NoZip run).

.PARAMETER Rebuild
    Run `core.cli generate` + `core.cli build` for every project in projects/
    before packing.

.PARAMETER ZipMethod
    auto (7-Zip when available, else bsdtar), 7z, or tar.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\package.ps1
#>
param(
    [string]$Out = "",
    [switch]$NoZip,
    [switch]$ZipOnly,
    [switch]$NoToolchain,
    [switch]$Rebuild,
    [ValidateSet("auto", "7z", "tar")]
    [string]$ZipMethod = "auto"
)

$ErrorActionPreference = "Stop"
$WbRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PkgName = "AIDOGUI-MVP-Workbench"
$Dist = if ($Out) { [System.IO.Path]::GetFullPath($Out) } else { Join-Path $WbRoot "dist" }
$Stage = Join-Path $Dist $PkgName

function Write-Step([string]$msg) { Write-Host "[package] $msg" }

function Assert-Path([string]$p, [string]$what) {
    if (-not (Test-Path -LiteralPath $p)) {
        throw "missing $what : $p"
    }
}

# robocopy exit codes 0..7 are success; >=8 is a real failure.
function Copy-Tree {
    param(
        [Parameter(Mandatory = $true)][string]$Src,
        [Parameter(Mandatory = $true)][string]$Dst,
        [string[]]$ExcludeDirs = @(),
        [string[]]$ExcludeFiles = @()
    )
    Assert-Path $Src "source"
    $a = @($Src, $Dst, "*.*", "/E", "/XJ", "/R:1", "/W:1",
           "/NFL", "/NDL", "/NJH", "/NJS", "/NP")
    if ($ExcludeDirs.Count -gt 0) { $a += "/XD"; $a += $ExcludeDirs }
    if ($ExcludeFiles.Count -gt 0) { $a += "/XF"; $a += $ExcludeFiles }
    & robocopy @a | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE): $Src -> $Dst" }
}

function Copy-One([string]$rel, [string]$dstRel) {
    $src = Join-Path $WbRoot $rel
    Assert-Path $src "file $rel"
    $dst = Join-Path $Stage $dstRel
    New-Item -ItemType Directory -Force -Path (Split-Path $dst -Parent) | Out-Null
    Copy-Item -LiteralPath $src -Destination $dst -Force
}

function New-Archive {
    $stamp = Get-Date -Format "yyyyMMdd"
    $zip = Join-Path $Dist "$PkgName-$stamp.zip"
    if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }

    $sevenZip = @("C:\Program Files\7-Zip\7z.exe", "C:\Program Files (x86)\7-Zip\7z.exe") |
        Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    $tar = Join-Path $env:SystemRoot "System32\tar.exe"

    $method = $ZipMethod
    if ($method -eq "auto") { $method = if ($sevenZip) { "7z" } else { "tar" } }

    if ($method -eq "7z") {
        if (-not $sevenZip) { throw "7-Zip not found; use -ZipMethod tar" }
        Write-Step "compressing with 7-Zip (this takes a few minutes) ..."
        Push-Location $Dist
        try {
            & $sevenZip a "-tzip" "-mx=3" "-mmt=on" "-bso0" "-bsp0" $zip $PkgName | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "7-Zip failed ($LASTEXITCODE)" }
        } finally { Pop-Location }
    } else {
        if (-not (Test-Path -LiteralPath $tar)) { throw "tar.exe not found (Windows 10+ required)" }
        Write-Step "compressing with tar.exe (this takes a few minutes) ..."
        & $tar -a -cf $zip -C $Dist $PkgName
        if ($LASTEXITCODE -ne 0) { throw "tar failed ($LASTEXITCODE)" }
    }

    $zipInfo = Get-Item -LiteralPath $zip
    Write-Step ("OK -> {0} ({1:N1} MB)" -f $zipInfo.FullName, ($zipInfo.Length / 1MB))
}

# ---------------------------------------------------------------- preflight --
Write-Step "preflight"
Assert-Path (Join-Path $WbRoot "core\cli.py") "Python kernel"
Assert-Path (Join-Path $WbRoot "EEZ-Studio-MVP\EEZ Studio.exe") "portable EEZ Studio"
Assert-Path (Join-Path $WbRoot "eez-studio\build\mvp-bridge\mcp-server.js") "MCP server"
Assert-Path (Join-Path $WbRoot "eez-studio\build\home\mcp-guide.js") "in-app MCP guide"
Assert-Path (Join-Path $WbRoot "eez-studio\packages\project-editor\lvgl\lv_img_conv_v9\index.js") "bitmap converter"
Assert-Path (Join-Path $WbRoot "toolchain\mingw64\bin\gcc.exe") "MinGW"
Assert-Path (Join-Path $WbRoot "toolchain\cmake\bin\cmake.exe") "CMake"
Assert-Path (Join-Path $WbRoot "toolchain\sdl2\bin\SDL2.dll") "SDL2"

if ($Rebuild) {
    $projects = Get-ChildItem -LiteralPath (Join-Path $WbRoot "projects") -Directory |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName "project.json") }
    if (-not $projects) {
        Write-Step "no projects with project.json - nothing to rebuild"
    }
    foreach ($p in $projects) {
        Write-Step "regenerate + build $($p.Name)"
        Push-Location $WbRoot
        try {
            & python -X utf8 -m core.cli generate $p.Name | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "generate failed: $($p.Name)" }
            & python -X utf8 -m core.cli build $p.Name --quiet | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "build failed: $($p.Name)" }
        } finally { Pop-Location }
    }
}

Assert-Path (Join-Path $WbRoot "engine\build\sim_sdl.exe") "prebuilt simulator"

if ($ZipOnly) {
    Assert-Path $Stage "staging folder (run without -ZipOnly first)"
    New-Archive
    return
}

# ------------------------------------------------------------------ staging --
New-Item -ItemType Directory -Force -Path $Dist | Out-Null
if (Test-Path -LiteralPath $Stage) {
    Write-Step "clear previous staging folder (robocopy /MIR, handles deep paths)"
    $empty = Join-Path $Dist "_empty"
    if (-not (Test-Path -LiteralPath $empty)) {
        New-Item -ItemType Directory -Force -Path $empty | Out-Null
    }
    & robocopy $empty $Stage "/MIR" "/NFL" "/NDL" "/NJH" "/NJS" "/NP" "/R:1" "/W:1" | Out-Null
    if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force }
    if (Test-Path -LiteralPath $empty) { Remove-Item -LiteralPath $empty -Force }
}
New-Item -ItemType Directory -Force -Path $Stage | Out-Null

Write-Step "root files"
foreach ($rel in @(
    "START-EEZ-MVP.bat",
    "README.md", "ARCHITECTURE.md", "MCP-GUIDE.md", "MCP-TOOLS.md",
    ".gitignore", ".gitattributes"
)) { Copy-One $rel $rel }

Write-Step "core/ and scripts/"
Copy-Tree (Join-Path $WbRoot "core") (Join-Path $Stage "core") `
    -ExcludeDirs @("__pycache__", "tests") -ExcludeFiles @("*.pyc", "*.pyo")
Copy-Tree (Join-Path $WbRoot "scripts") (Join-Path $Stage "scripts") `
    -ExcludeDirs @("__pycache__") -ExcludeFiles @("*.pyc", "*.pyo")

Write-Step "engine/ (sources + dereferenced LVGL + prebuilt simulators)"
foreach ($d in @("app", "host", "port")) {
    Copy-Tree (Join-Path $WbRoot "engine\$d") (Join-Path $Stage "engine\$d")
}
foreach ($f in @("CMakeLists.txt", "lv_conf.h", "README.md")) {
    Copy-One "engine\$f" "engine\$f"
}
Copy-One "engine\ui_import\.active_project" "engine\ui_import\.active_project"
Copy-One "engine\vendor\lvgl_active.txt" "engine\vendor\lvgl_active.txt"
$lvglVersion = (Get-Content (Join-Path $WbRoot "engine\vendor\lvgl_active.txt") -Raw).Trim()
$lvglSrc = Join-Path $WbRoot "engine\vendor\lvgl_versions\$lvglVersion"
Assert-Path $lvglSrc "LVGL $lvglVersion source"
Copy-Tree $lvglSrc (Join-Path $Stage "engine\vendor\lvgl")
foreach ($f in @("sim_sdl.exe", "sim_script.exe", "SDL2.dll")) {
    $p = Join-Path $WbRoot "engine\build\$f"
    if (Test-Path -LiteralPath $p) { Copy-One "engine\build\$f" "engine\build\$f" }
}
if (Test-Path -LiteralPath (Join-Path $WbRoot "engine\build\tests\transitions.csv")) {
    Copy-One "engine\build\tests\transitions.csv" "engine\build\tests\transitions.csv"
}

Write-Step "projects/ (IR + design + generated C + user hooks)"
Copy-Tree (Join-Path $WbRoot "projects") (Join-Path $Stage "projects") `
    -ExcludeDirs @("__pycache__", "build")

if (-not $NoToolchain) {
    Write-Step "toolchain/ (gcc / cmake / SDL2)"
    Copy-Tree (Join-Path $WbRoot "toolchain") (Join-Path $Stage "toolchain")
} else {
    Write-Step "toolchain/ skipped (-NoToolchain): copy toolchain/ in manually, see README"
}

Write-Step "EEZ-Studio-MVP/ (portable Electron + bundled MCP server, junctions dereferenced)"
Copy-Tree (Join-Path $WbRoot "EEZ-Studio-MVP") (Join-Path $Stage "EEZ-Studio-MVP") `
    -ExcludeDirs @("build", "node_modules")
Copy-Tree (Join-Path $WbRoot "eez-studio\build") `
          (Join-Path $Stage "EEZ-Studio-MVP\resources\app\build")
Copy-Tree (Join-Path $WbRoot "eez-studio\node_modules") `
          (Join-Path $Stage "EEZ-Studio-MVP\resources\app\node_modules")
Copy-Tree (Join-Path $WbRoot "eez-studio\packages\project-editor\lvgl\lv_img_conv_v9") `
          (Join-Path $Stage "EEZ-Studio-MVP\resources\app\packages\project-editor\lvgl\lv_img_conv_v9")

# ------------------------------------------------------- generated extras ----
Write-Step "MCP config example + manifest"
$example = @"
{
  "mcpServers": {
    "eez-mvp": {
      "command": "node",
      "args": ["<UNPACK_DIR>/EEZ-Studio-MVP/resources/app/build/mvp-bridge/mcp-server.js"],
      "env": { "MVP_WORKBENCH_ROOT": "<UNPACK_DIR>" }
    }
  }
}
"@
[System.IO.File]::WriteAllText(
    (Join-Path $Stage "MCP-CONFIG.example.json"),
    $example.Replace("`r`n", "`n"),
    (New-Object System.Text.UTF8Encoding($false)))

$files = Get-ChildItem -LiteralPath $Stage -Recurse -File
$total = ($files | Measure-Object -Property Length -Sum).Sum
$projectCount = @(
    Get-ChildItem -LiteralPath (Join-Path $WbRoot "projects") -Directory |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName "project.json") }
).Count
$manifest = @(
    "AIDOGUI MVP Workbench - full rebuildable package",
    "generated : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')",
    "projects  : $projectCount",
    "files     : $($files.Count)",
    ("size      : {0:N1} MB" -f ($total / 1MB)),
    "",
    "First steps",
    "  1. Unpack the WHOLE archive (keep the folder structure).",
    "  2. Double-click START-EEZ-MVP.bat -> EEZ Studio opens (LVGL 9.3 default).",
    "  3. Create a project in Studio, or add one through MCP, then Export MVP C.",
    "  4. python -m core.cli generate <name>; python -m core.cli build <name>",
    "  5. For AI/MCP: see MCP-GUIDE.md, MCP-TOOLS.md and MCP-CONFIG.example.json.",
    "",
    "Requires Windows 10/11 x64, Python 3.10+ (python on PATH), Node.js 18+.",
    "The MinGW/CMake/SDL2 toolchain and LVGL 9.3 are bundled; no download needed."
) -join "`r`n"
[System.IO.File]::WriteAllText((Join-Path $Stage "PACKAGE-MANIFEST.txt"), $manifest,
    (New-Object System.Text.UTF8Encoding($false)))

Write-Step ("staged {0} files, {1:N1} MB -> {2}" -f $files.Count, ($total / 1MB), $Stage)

if ($NoZip) { Write-Step "done (no ZIP)"; return }

New-Archive
