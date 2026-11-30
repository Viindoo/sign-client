@echo off
REM Viindoo Sign Client - Windows installer for the zip package.
REM Python is found or installed automatically; all the work is done by windows.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows.ps1" %*
if errorlevel 1 (
    echo.
    echo Installation failed.
    pause
    exit /b 1
)
echo.
pause
