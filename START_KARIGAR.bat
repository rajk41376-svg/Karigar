@echo off
setlocal
cd /d "%~dp0"
title Karigar Pragati - Local Shop Server
echo Starting Karigar Pragati...
if not exist ".venv\Scripts\python.exe" (
    echo Creating the Python environment. This is needed only once.
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto error
)
".venv\Scripts\python.exe" -c "import starlette, uvicorn, jinja2" >nul 2>nul
if errorlevel 1 (
    echo Installing required packages. Internet access is needed on first run.
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto error
)
set KARIGAR_OPEN_BROWSER=1
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto error
pause
exit /b 0
:error
echo.
echo Setup failed. Install Python 3.10 or newer, check internet access and check port 8000 is free.
echo Keep this window open and read the error above.
pause
exit /b 1
