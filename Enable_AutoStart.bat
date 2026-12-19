@echo off
title Enable Gemini Quota HUD AutoStart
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

(
    echo Set WshShell = CreateObject^("WScript.Shell"^)
    echo WshShell.Run """%PYW%"" ""%WATCHER%""", 0, False
) > "%TARGET_VBS%"

echo [OK] Installed auto-start watcher to Windows Startup folder.
echo Starting watcher now...
wscript.exe "%TARGET_VBS%"
echo Done! Gemini Quota HUD will now launch automatically whenever Gemini desktop app opens.
pause
