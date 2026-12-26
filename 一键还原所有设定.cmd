@echo off
setlocal EnableExtensions
chcp 65001 >nul
title CMP40HX Reset All
cd /d "%~dp0"

set "IS_DRY="
if /I "%~1"=="--dry-run" set "IS_DRY=1"
set "DRY_ARG="
if defined CMP40HX_RESET_DRY_RUN (
  set "IS_DRY=1"
  set "DRY_ARG=--dry-run"
)

rem Default double-click = full reset. Extra flags must be run directly from an elevated Python terminal.
if not "%~1"=="" if /I not "%~1"=="--dry-run" (
  echo This launcher only supports the default full reset.
  echo For --keep-unlock, run CMP40HX-Reset-All.py directly in an elevated terminal.
  pause
  exit /b 2
)

rem Normal run needs Administrator. --dry-run is read-only and does not request UAC.
fltmc >nul 2>&1
if "%errorlevel%"=="0" goto choose_python
if defined IS_DRY goto choose_python
echo Requesting Administrator privileges via UAC, click Yes...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b

:choose_python
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PY%" goto run_py
set "PY="
for /f "delims=" %%P in ('where python.exe 2^>nul') do if not defined PY set "PY=%%P"
if not defined PY (
  echo Python 3 not found. Install Python 3.12 or add python.exe to PATH.
  if not defined IS_DRY pause
  exit /b 2
)

:run_py
"%PY%" -X utf8 "%~dp0CMP40HX-Reset-All.py" %DRY_ARG% %*
set "RC=%ERRORLEVEL%"
if defined IS_DRY exit /b %RC%
echo.
if "%RC%"=="0" (
  echo [OK] Reset finished. See reset-backups for the log and pre-reset backup.
) else (
  echo [FAILED] Exit code %RC%. See the newest log under reset-backups.
  echo Review it before retrying; the unremoved data directories remain available for recovery.
)
echo.
pause
exit /b %RC%
