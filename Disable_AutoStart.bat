@echo off
title Disable Gemini App Quota HUD AutoStart

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "TARGET_VBS=%STARTUP_DIR%\GeminiQuotaHUD_Watcher.vbs"

echo Stopping running watcher processes...
powershell -NoProfile -WindowStyle Hidden -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*watch_gemini.pyw*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" >nul 2>nul

if exist "%TARGET_VBS%" (
    del /f /q "%TARGET_VBS%"
    echo [OK] Removed Gemini App Quota HUD watcher from Windows Startup folder.
) else (
    echo [INFO] Auto-start watcher was not installed.
)
pause
