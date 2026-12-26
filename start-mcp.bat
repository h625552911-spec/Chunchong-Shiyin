@echo off
rem SPDX-License-Identifier: MPL-2.0
setlocal
pushd "%~dp0" || exit /b 1
call accept-runtime-terms.bat --check
set "termsResult=%errorlevel%"
popd
if not "%termsResult%"=="0" exit /b %termsResult%
"%~dp0python\python.exe" -B -s -X utf8 "%~dp0src\ocs.py" mcp
exit /b %errorlevel%
