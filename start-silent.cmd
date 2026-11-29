@echo off
setlocal DisableDelayedExpansion
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-silent.ps1" %*
set "XCPC_START_EXIT=%errorlevel%"
if not "%XCPC_START_EXIT%"=="0" (
    echo.
    echo Startup failed. The error above was kept visible for troubleshooting.
    pause
)
exit /b %XCPC_START_EXIT%
