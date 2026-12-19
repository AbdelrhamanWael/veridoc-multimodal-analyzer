@echo off
rem Double-click to start Veridoc and open it in the browser. Extra arguments are passed on, e.g.  start.bat -Port 8010
rem ExecutionPolicy Bypass applies to this one process only; it changes no system setting.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
if errorlevel 1 (
  echo.
  echo Veridoc did not start. See the message above.
  pause
)
