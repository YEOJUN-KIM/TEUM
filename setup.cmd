@echo off
rem Runs setup.ps1 for this folder without changing the machine ExecutionPolicy (no admin needed).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1" %*
exit /b %errorlevel%
