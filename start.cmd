@echo off
rem One-click launcher: starts the local app, opens the browser when it is ready (or just opens it if already running).
rem Runs scripts\start.ps1 without changing the machine ExecutionPolicy (no admin needed). Stop with Q or Ctrl+C in this window.
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" %*
set "RC=%errorlevel%"
if not "%RC%"=="0" echo %cmdcmdline% | find /i " /c " >nul && pause
exit /b %RC%
