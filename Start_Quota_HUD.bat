@echo off
title Gemini App Quota HUD
cd /d "%~dp0"

set "VENV_PY=%~dp0.venv\Scripts\python.exe"
set "VENV_PYW=%~dp0.venv\Scripts\pythonw.exe"

if exist "%VENV_PY%" goto :check_pkg

echo [Gemini App Quota HUD] Creating local .venv...
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m venv "%~dp0.venv"
    goto :check_venv
)

where python >nul 2>nul
if %errorlevel%==0 (
    python -m venv "%~dp0.venv"
    goto :check_venv
)

if exist "%~dp0..\..\backend\.venv\Scripts\python.exe" (
    "%~dp0..\..\backend\.venv\Scripts\python.exe" -m venv "%~dp0.venv"
    goto :check_venv
)

echo [ERROR] Python 3 not found.
pause
exit /b 1

:check_venv
if not exist "%VENV_PY%" (
    echo [ERROR] Failed to create .venv.
    pause
    exit /b 1
)

:check_pkg
"%VENV_PY%" -c "import webview" >nul 2>nul
if %errorlevel%==0 goto :launch

echo [Gemini App Quota HUD] Installing pywebview (first run only, ~10-30s)...
"%VENV_PY%" -m pip install pywebview
if errorlevel 1 (
    echo.
    echo [ERROR] Failed to install pywebview. Please check network/proxy and retry.
    pause
    exit /b 1
)

:launch
echo [Gemini App Quota HUD] Closing any old instance...
powershell -NoProfile -WindowStyle Hidden -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*quota-hud*app.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>nul
timeout /t 1 /nobreak >nul

echo [Gemini App Quota HUD] Starting HUD...
if exist "%VENV_PYW%" (
    start "" "%VENV_PYW%" "%~dp0app.py" --restart
    exit /b 0
)
start "" "%VENV_PY%" "%~dp0app.py" --restart
exit /b 0
