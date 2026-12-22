@echo off
setlocal
cd /d "%~dp0..\.."
for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if not defined VSDIR exit /b 1
call "%VSDIR%\Common7\Tools\VsDevCmd.bat" -arch=amd64 -host_arch=amd64 >nul || exit /b 1
set "PATH=%VSDIR%\VC\Tools\Llvm\x64\bin;%PATH%"
if not exist out\live mkdir out\live
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $src=[IO.File]::ReadAllText('generated/game/ppc_recomp.126.cpp'); $start=$src.IndexOf('PPC_FUNC(__imp__sub_82F12810)'); $end=$src.IndexOf('#undef PPC_SPILL',$start); [IO.File]::WriteAllText('out/live/overlap.inc',$src.Substring($start,$end-$start))" || exit /b 1
clang++ -std=c++20 -march=x86-64-v2 -D_CRT_SECURE_NO_WARNINGS -Isdk/runtime -Isdk/tools/recomp -Iout/live tools/audio/test_overlap.cpp sdk/tools/recomp/ppc_decode.cpp -o out/live/test_overlap.exe || exit /b 1
out\live\test_overlap.exe
