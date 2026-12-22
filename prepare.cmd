@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=python"
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set "PYTHON=%LocalAppData%\Programs\Python\Python312\python.exe"
"%PYTHON%" -B tools\extract_xdvdfs.py "Bodycount (USA, Europe) (En,Fr,De,Es,It).iso" --output assets/disc/default.xex --all
if errorlevel 1 exit /b 1
"%PYTHON%" -B tools\title_update\prepare.py
if errorlevel 1 exit /b 1
"%PYTHON%" -B tools\mission\prepare.py
if errorlevel 1 exit /b 1
"%PYTHON%" -B tools\menu\extract.py
if errorlevel 1 exit /b 1
"%PYTHON%" -B tools\menu\pc.py
exit /b %errorlevel%
