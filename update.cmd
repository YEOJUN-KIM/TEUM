@echo off
rem Runs update.ps1 for this folder without changing the machine ExecutionPolicy (no admin needed).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update.ps1" %*
exit /b %errorlevel%
