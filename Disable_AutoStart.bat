@echo off
title Disable Gemini Quota HUD AutoStart

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "TARGET_VBS=%STARTUP_DIR%\GeminiQuotaHUD_Watcher.vbs"

if exist "%TARGET_VBS%" (
    del /f /q "%TARGET_VBS%"
    echo [OK] Removed Gemini Quota HUD watcher from Windows Startup folder.
) else (
    echo [INFO] Auto-start watcher was not installed.
)
pause
