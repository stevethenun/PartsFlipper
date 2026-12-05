@echo off
cd /d "%~dp0"
where py >nul 2>&1
if not errorlevel 1 (
  start "" http://127.0.0.1:8765
  py -3 app.py
) else (
  where python >nul 2>&1
  if errorlevel 1 (
    echo Install Python 3.10 or newer from https://www.python.org/downloads/ and try again.
    pause
    exit /b 1
  )
  start "" http://127.0.0.1:8765
  python app.py
)
pause
