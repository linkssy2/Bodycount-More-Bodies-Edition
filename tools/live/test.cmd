@echo off
setlocal
cd /d "%~dp0..\.."
for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if not defined VSDIR exit /b 1
call "%VSDIR%\Common7\Tools\VsDevCmd.bat" -arch=amd64 -host_arch=amd64 >nul || exit /b 1
set "PATH=%VSDIR%\VC\Tools\Llvm\x64\bin;%PATH%"
if not exist out\live mkdir out\live
set "R=third_party/rexliveless"
set "CXX=clang++ -std=c++20 -march=x86-64-v2 -D_CRT_SECURE_NO_WARNINGS -Isdk/runtime"
%CXX% -I%R%/src -I%R%/third_party tools/live/test_offline.cpp %R%/src/server_backend.cpp %R%/src/platform.cpp -o out/live/test_offline.exe || exit /b 1
out\live\test_offline.exe out/live || exit /b 1
%CXX% -I%R%/src tools/live/test_xam_net.cpp %R%/src/http.cpp -lws2_32 -o out/live/test_xam_net.exe || exit /b 1
out\live\test_xam_net.exe || exit /b 1
out\live\test_xam_net.exe 2 other-server || exit /b 1
out\live\test_xam_net.exe 2 || exit /b 1
out\live\test_xam_net.exe 3 || exit /b 1
%CXX% -O1 -Igenerated/game tools/live/test_xapo.cpp -o out/live/test_xapo.exe || exit /b 1
out\live\test_xapo.exe
