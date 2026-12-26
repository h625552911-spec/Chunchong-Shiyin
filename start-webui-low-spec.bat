@echo off
rem SPDX-License-Identifier: MPL-2.0
setlocal
cd /d "%~dp0"
call accept-runtime-terms.bat
if errorlevel 1 exit /b %errorlevel%
set "PATH=%~dp0bin;%PATH%"
set "PYTHONNOUSERSITE=1"
set "KERAS_HOME=%~dp0python\.keras"

if not exist "%~dp0python\pythonw.exe" (
    echo Bundled Python was not found: "%~dp0python\pythonw.exe"
    pause
    exit /b 1
)

start "" "%~dp0python\pythonw.exe" -B -X utf8 -m src.webui_tray --low-spec-preview %*
if errorlevel 1 (
    echo Could not start Chunchong Shiyin.
    pause
    exit /b 1
)
