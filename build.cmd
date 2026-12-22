@echo off
setlocal
cd /d "%~dp0"
for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
if not defined VSDIR exit /b 1
call "%VSDIR%\Common7\Tools\VsDevCmd.bat" -arch=amd64 -host_arch=amd64 >nul
if errorlevel 1 exit /b 1
set "PATH=%VSDIR%\VC\Tools\Llvm\x64\bin;%PATH%"
set "CACHE=%CD%/../Crackdown/out/build/release/_deps"
set "MEDIA=%CD%/../Condemned 2/.deps"
set "LOCAL="
if exist "%CACHE%/sdl3-src/CMakeLists.txt" set LOCAL="-DFETCHCONTENT_SOURCE_DIR_SDL3=%CACHE%/sdl3-src"
if exist "%CACHE%/imgui-src/imgui.cpp" set LOCAL=%LOCAL% "-DFETCHCONTENT_SOURCE_DIR_IMGUI=%CACHE%/imgui-src"
if exist "%CACHE%/vulkan_headers-src/CMakeLists.txt" set LOCAL=%LOCAL% "-DFETCHCONTENT_SOURCE_DIR_VULKAN_HEADERS=%CACHE%/vulkan_headers-src"
if exist "%MEDIA%/tomlplusplus/CMakeLists.txt" set LOCAL=%LOCAL% "-DFETCHCONTENT_SOURCE_DIR_TOMLPLUSPLUS=%MEDIA%/tomlplusplus"
if exist "%MEDIA%/ffmpeg/ffmpeg-n8.1-latest-win64-lgpl-shared-8.1/include/libavcodec/avcodec.h" set LOCAL=%LOCAL% "-DFETCHCONTENT_SOURCE_DIR_FFMPEG=%MEDIA%/ffmpeg/ffmpeg-n8.1-latest-win64-lgpl-shared-8.1"
if exist "%MEDIA%/dxc-1.8.2505.1/bin/x64/dxcompiler.dll" set LOCAL=%LOCAL% "-DFETCHCONTENT_SOURCE_DIR_DXC=%MEDIA%/dxc-1.8.2505.1"
if /i "%~1"=="--shipping" (
    cmake --preset release -B out/build/shipping %LOCAL% -DBODYCOUNT_SHIPPING=ON
    if errorlevel 1 exit /b 1
    cmake --build out/build/shipping --parallel 8 --target Bodycount
    if errorlevel 1 exit /b 1
    exit /b 0
)
cmake --preset release %LOCAL%
if errorlevel 1 exit /b 1
cmake --build out/build/release --parallel 12 %*
if errorlevel 1 exit /b 1
if "%~1"=="" (
    call :prepare_work
    if errorlevel 1 exit /b 1
)
if not exist out\build\release\settings.toml copy /-y config\windows-defaults.txt out\build\release\settings.toml >nul
exit /b %errorlevel%

:prepare_work
set "PYTHON=python"
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set "PYTHON=%LocalAppData%\Programs\Python\Python312\python.exe"
"%PYTHON%" -B tools\prepare_work.py
exit /b %errorlevel%
