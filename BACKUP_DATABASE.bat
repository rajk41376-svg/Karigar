@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run START_KARIGAR.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" backup.py
pause
