@echo off
rem Double-click to install (first time only) and start YouTube AI Studio.
title YouTube AI Studio
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\launch.ps1" %*
if errorlevel 1 (
  echo.
  echo The app did not start. The reason is shown above.
  pause
  exit /b 1
)
