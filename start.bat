@echo off
REM Starts the API (port 8000) and the UI (port 5173) in two windows and opens the browser.
REM Double-click this file, or run it from any terminal. Close the two windows to stop.
setlocal
cd /d "%~dp0"

set "PY=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo backend\.venv not found. Run setup.ps1 first.
    pause
    exit /b 1
)
if not exist "frontend\node_modules" (
    echo frontend\node_modules not found. Run setup.ps1 first.
    pause
    exit /b 1
)

echo Starting backend on http://127.0.0.1:8000 ...
start "Options Dashboard - API" cmd /k ""%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --app-dir backend"

echo Starting frontend on http://localhost:5173 ...
start "Options Dashboard - UI" cmd /k "npm --prefix frontend run dev"

timeout /t 4 /nobreak >nul
start "" http://localhost:5173
endlocal
