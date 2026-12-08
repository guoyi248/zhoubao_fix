@echo off
setlocal
cd /d "%~dp0\.."

rem Prefer the project's Python environment. Use the configured database if one is supplied.
if exist "venv\Scripts\python.exe" set "PATH=%CD%\venv\Scripts;%PATH%"
if exist ".venv\Scripts\python.exe" set "PATH=%CD%\.venv\Scripts;%PATH%"
if not exist "backend\.env" copy /Y "backend\.env.example" "backend\.env" >nul

python -c "import django,rest_framework,celery,fitz,omml2latex,ziamath" >nul 2>&1
if errorlevel 1 (
    python -m pip install -e ".[dev]"
    if errorlevel 1 exit /b 1
)

python backend\manage.py migrate --noinput
if errorlevel 1 exit /b 1

if not exist "frontend\node_modules\vite\bin\vite.js" (
    pushd frontend
    call npm ci
    if errorlevel 1 exit /b 1
    popd
)

set "WEEKLY_WEB_PORT=0"
set "WEEKLY_API_PORT=0"
for /f "tokens=1,2" %%A in ('python -c "import socket; exec('def free(p):\n try:\n  with socket.socket() as s: s.bind((\"127.0.0.1\",p)); return True\n except OSError: return False\nw=next((p for p in (5173,5174) if free(p)),0)\na=next((p for p in (8000,8001) if free(p)),0)\nprint(w,a)')"') do (
    set "WEEKLY_WEB_PORT=%%A"
    set "WEEKLY_API_PORT=%%B"
)
if "%WEEKLY_WEB_PORT%"=="0" (
    echo Both preview ports 5173 and 5174 are in use.
    exit /b 1
)
if "%WEEKLY_API_PORT%"=="0" (
    echo Both API ports 8000 and 8001 are in use.
    exit /b 1
)
set "VITE_PROXY_TARGET=http://127.0.0.1:%WEEKLY_API_PORT%"
echo Weekly report workspace: http://127.0.0.1:%WEEKLY_WEB_PORT%
start "Weekly-Report-Backend-%WEEKLY_API_PORT%" /min cmd /c "python backend\manage.py runserver 127.0.0.1:%WEEKLY_API_PORT%"
start "Weekly-Report-Jobs-%WEEKLY_WEB_PORT%" /min cmd /c "python backend\manage.py run_weekly_jobs --watch"
start "Weekly-Report-Frontend-%WEEKLY_WEB_PORT%" /min /d frontend cmd /c "npm run dev -- --host 127.0.0.1 --port %WEEKLY_WEB_PORT% --strictPort"

echo Press any key to stop this local workspace.
pause >nul
taskkill /FI "WINDOWTITLE eq Weekly-Report-Backend-%WEEKLY_API_PORT%*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Weekly-Report-Jobs-%WEEKLY_WEB_PORT%*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq Weekly-Report-Frontend-%WEEKLY_WEB_PORT%*" /T /F >nul 2>&1

exit /b 0
