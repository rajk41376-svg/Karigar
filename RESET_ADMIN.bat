@echo off
setlocal
cd /d "%~dp0"
title Shivansh Trades - Private Admin Password Reset
if not exist ".venv\Scripts\python.exe" (
    echo Run START_SHIVANSH.bat first.
    pause
    exit /b 1
)
echo IMPORTANT: Stop START_SHIVANSH server first. Resetting only changes the admin password.
set KARIGAR_HOST=127.0.0.1
set KARIGAR_OPEN_BROWSER=1
".venv\Scripts\python.exe" app.py reset-admin-web
pause
