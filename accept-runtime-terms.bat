@echo off
rem SPDX-License-Identifier: MPL-2.0
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
rem Only the portable distribution includes this Windows runtime.
if not exist "python\python.exe" if not exist "licenses\python-runtime\" exit /b 0
if not exist "WINDOWS-RUNTIME.txt" goto missing
if not exist "licenses\python-runtime\Windows-crtlicense.txt" goto missing
if not exist "python\LICENSE.txt" goto missing
"%SystemRoot%\System32\findstr.exe" /x /c:"accepted-v1" "data\windows-runtime-v1.accepted" >nul 2>nul
if not errorlevel 1 exit /b 0
if /i "%~1"=="--check" (
    echo Windows runtime terms not accepted. Run accept-runtime-terms.bat first. 1>&2
    exit /b 2
)
for /f "tokens=2 delims=:" %%P in ('chcp') do set "oldPage=%%P"
chcp 65001 >nul
type "WINDOWS-RUNTIME.txt"
echo.
"%SystemRoot%\System32\choice.exe" /c YN /n /m "Accept Microsoft runtime terms / 同意并继续 [Y]，退出 [N]？ "
set "decision=%errorlevel%"
if defined oldPage chcp %oldPage% >nul
if not "%decision%"=="1" exit /b 2
if not exist "data\" mkdir "data"
> "data\windows-runtime-v1.accepted" echo accepted-v1
"%SystemRoot%\System32\findstr.exe" /x /c:"accepted-v1" "data\windows-runtime-v1.accepted" >nul 2>nul
if not errorlevel 1 exit /b 0
echo Cannot save acceptance. Extract to a writable folder. 1>&2
exit /b 1
:missing
echo Missing Windows runtime license files. Extract the complete ZIP. 1>&2
exit /b 1
