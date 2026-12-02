@echo off
rem Runs start.ps1 for this folder without changing the machine ExecutionPolicy (no admin needed).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
exit /b %errorlevel%
