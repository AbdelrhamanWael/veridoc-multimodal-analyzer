@echo off
rem Starts the public demo from this computer (separate empty backend + free localhost.run tunnel + Vercel interface).
rem Run "start-demo.bat -Stop" to stop it. See the header of start-demo.ps1 for what it exposes.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-demo.ps1" %*
echo.
pause
