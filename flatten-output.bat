@echo off
rem SPDX-License-Identifier: MPL-2.0
setlocal
cd /d "%~dp0"
call accept-runtime-terms.bat
if errorlevel 1 exit /b %errorlevel%
set "PATH=%~dp0bin;%PATH%"
set "PYTHONNOUSERSITE=1"
set "KERAS_HOME=%~dp0python\.keras"

if not exist "%~dp0python\python.exe" (
    echo Bundled Python was not found: "%~dp0python\python.exe"
    pause
    exit /b 1
)

"%~dp0python\python.exe" -m src.flatten_bilisegment_output %*
set "EXITCODE=%ERRORLEVEL%"
pause
exit /b %EXITCODE%
