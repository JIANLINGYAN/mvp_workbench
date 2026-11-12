@echo off
rem ---------------------------------------------------------------------------
rem AIDOGUI MVP Workbench - launch the portable EEZ Studio.
rem
rem EEZ Studio only opens *.eez-project files; project.json is our neutral IR
rem and is NOT a design file. Pass a design file as the first argument (or drag
rem one onto this .bat) to open it immediately; otherwise Studio opens empty and
rem you can create/open a project from its Home screen.
rem All paths are relative to this .bat, so moving the package is safe.
rem ---------------------------------------------------------------------------
setlocal
set "WB=%~dp0"
set "MVP_WORKBENCH_ROOT=%WB:~0,-1%"
set "MVP_DESIGN=%~1"

if not exist "%WB%EEZ-Studio-MVP\EEZ Studio.exe" (
    echo [ERROR] EEZ-Studio-MVP\EEZ Studio.exe not found.
    echo         Unpack the whole archive, do not copy this .bat alone.
    pause
    exit /b 1
)

rem MVP_WORKBENCH_ROOT lets the portable bridge find core/cli.py, otherwise
rem Export MVP / F7 / MCP tools report "MVP kernel not found".
if defined MVP_DESIGN (
    if exist "%MVP_DESIGN%" (
        start "" "%WB%EEZ-Studio-MVP\EEZ Studio.exe" "%MVP_DESIGN%"
    ) else (
        echo [WARN] design file not found: %MVP_DESIGN%
        echo        opening EEZ Studio without a project.
        start "" "%WB%EEZ-Studio-MVP\EEZ Studio.exe"
    )
) else (
    start "" "%WB%EEZ-Studio-MVP\EEZ Studio.exe"
)
endlocal
