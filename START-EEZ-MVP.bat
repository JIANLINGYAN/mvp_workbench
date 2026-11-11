@echo off
rem ---------------------------------------------------------------------------
rem AIDOGUI MVP Workbench - launch EEZ Studio with the NADIR-9 MINI design.
rem
rem EEZ Studio only opens *.eez-project files; project.json is our neutral IR
rem and is NOT a design file. Passing the design on the command line makes the
rem demo open on the first launch instead of showing an empty "Open Recent".
rem All paths are relative to this .bat, so moving the package is safe.
rem ---------------------------------------------------------------------------
setlocal
set "WB=%~dp0"
set "MVP_WORKBENCH_ROOT=%WB:~0,-1%"
set "MVP_DESIGN=%WB%projects\nadir9_mini\nadir9_mini.eez-project"

if not exist "%WB%EEZ-Studio-MVP\EEZ Studio.exe" (
    echo [ERROR] EEZ-Studio-MVP\EEZ Studio.exe not found.
    echo         Unpack the whole archive, do not copy this .bat alone.
    pause
    exit /b 1
)
if not exist "%MVP_DESIGN%" (
    echo [ERROR] design file not found: %MVP_DESIGN%
    pause
    exit /b 1
)

rem MVP_WORKBENCH_ROOT lets the portable bridge find core/cli.py, otherwise
rem Export MVP / F7 / MCP tools report "MVP kernel not found".
start "" "%WB%EEZ-Studio-MVP\EEZ Studio.exe" "%MVP_DESIGN%"
endlocal
