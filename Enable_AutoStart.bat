@echo off
title Enable Gemini App Quota HUD AutoStart
cd /d "%~dp0"

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "TARGET_VBS=%STARTUP_DIR%\GeminiQuotaHUD_Watcher.vbs"
set "PYW=%~dp0.venv\Scripts\pythonw.exe"
set "WATCHER=%~dp0watch_gemini.pyw"

if not exist "%PYW%" (
    echo [ERROR] Please run Start_Quota_HUD.bat once first to initialize .venv.
    pause
    exit /b 1
)

echo Stopping any existing watcher and HUD instances...
powershell -NoProfile -WindowStyle Hidden -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*watch_gemini.pyw*' -or $_.CommandLine -like '*quota-hud*app.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>nul
timeout /t 1 /nobreak >nul

(
    echo Set WshShell = CreateObject^("WScript.Shell"^)
    echo WshShell.Run """%PYW%"" ""%WATCHER%""", 0, False
) > "%TARGET_VBS%"

echo [OK] Installed auto-start watcher to Windows Startup folder.
echo Starting watcher now...
wscript.exe "%TARGET_VBS%"
echo Done! Gemini App Quota HUD will now launch automatically whenever Gemini desktop app opens.
pause
