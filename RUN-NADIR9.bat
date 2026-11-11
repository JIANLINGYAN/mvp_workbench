@echo off
rem ---------------------------------------------------------------------------
rem Regenerate IR -> C, rebuild and launch the NADIR-9 MINI SDL simulator.
rem Requires Python 3.10+ on PATH; the bundled toolchain/LVGL is used.
rem ---------------------------------------------------------------------------
setlocal
set "WB=%~dp0"
set "MVP_WORKBENCH_ROOT=%WB:~0,-1%"
cd /d "%WB%"

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10+ must be installed and on PATH.
    echo         See README.md - "Environment".
    pause
    exit /b 1
)

echo [1/3] generate: project.json -^> C skeleton
python -X utf8 -m core.cli generate nadir9_mini
if errorlevel 1 goto :fail

echo [2/3] build: CMake + SDL2
python -X utf8 -m core.cli build nadir9_mini
if errorlevel 1 goto :fail

echo [3/3] run: sim_sdl.exe
pushd "%WB%engine\build"
start "" "sim_sdl.exe"
popd
goto :eof

:fail
echo [FAILED] see the log above.
pause
exit /b 1
