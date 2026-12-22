@echo off
setlocal
cd /d "%~dp0out\build\release" || goto missing
if not exist Bodycount.exe goto missing
if not exist Bodycount.dll goto missing
start "" "Bodycount.exe"
exit /b %errorlevel%

:missing
echo Run prepare.cmd and build.cmd from the Bodycount folder first.
pause
exit /b 1
