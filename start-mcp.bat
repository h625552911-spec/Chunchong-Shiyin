@echo off
rem SPDX-License-Identifier: MPL-2.0
setlocal
"%~dp0python\python.exe" -B -s -X utf8 "%~dp0src\ocs.py" mcp
exit /b %errorlevel%
