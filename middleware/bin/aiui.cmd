@echo off
setlocal
set "ROOT=%~dp0..\.."
set "PYTHONPATH=%ROOT%\middleware\generator;%ROOT%;%PYTHONPATH%"
if "%AIUI_PYTHON%"=="" (set "AIUI_PYTHON=python") else (set "AIUI_PYTHON=%AIUI_PYTHON%")
"%AIUI_PYTHON%" -m aiui %*
