@echo off
setlocal
cd /d "%~dp0..\.." || exit /b 1
for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if not defined VSDIR exit /b 1
call "%VSDIR%\Common7\Tools\VsDevCmd.bat" -arch=amd64 -host_arch=amd64 >nul || exit /b 1
set "B=out\build\release"
set "OUT=evidence\rex-chime"
set "SDL="
for /f "tokens=1,* delims==" %%a in ('findstr /b /c:"SDL3_SOURCE_DIR:STATIC=" "%B%\CMakeCache.txt"') do set "SDL=%%b"
if not defined SDL exit /b 1
if not exist "%OUT%" mkdir "%OUT%" || exit /b 1
"%VSDIR%\VC\Tools\Llvm\x64\bin\clang++.exe" -std=c++20 -march=x86-64-v2 -O2 -fms-runtime-lib=dll -fuse-ld=lld -nostartfiles -nostdlib -Ithird_party/rexliveless/src -I"%SDL%/include" tools/live/test_chime.cpp "%B%\bodycount_guide.lib" "%B%\_deps\sdl3-build\SDL3-static.lib" -lmsvcrt -loldnames -lkernel32 -luser32 -lgdi32 -lwinmm -limm32 -loleaut32 -lversion -luuid -ladvapi32 -lsetupapi -lshell32 -ldinput8 -lcomdlg32 -lole32 -lwinhttp -lws2_32 -o "%OUT%\test_chime.exe" || exit /b 1
cd /d "%OUT%" || exit /b 1
test_chime.exe
