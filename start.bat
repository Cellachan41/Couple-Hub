@echo off
title Couple Hub
cd /d "%~dp0"
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Couple Hub. This happens once and needs the internet...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo.
    echo Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/ and try again.
    pause
    exit /b 1
  )
)
rem One line on purpose: an update may replace this file while it is running.
(".venv\Scripts\python.exe" run.py %* || pause) & exit /b
