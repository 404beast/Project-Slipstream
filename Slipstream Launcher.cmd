@echo off
rem Opens the Project Slipstream launcher: first-time setup from your own
rem disc copy, settings, and Play. Python 3.10+ is needed (the repo's .venv
rem is used when present). Extra options go to the launcher, for example:
rem   "Slipstream Launcher.cmd" --browser      open in the default browser
rem   "Slipstream Launcher.cmd" --root D:\GT6  game files in another folder
setlocal
cd /d "%~dp0"
set "SCRIPT=launcher\modern\slipstream_launcher.py"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "%SCRIPT%" %*
    exit /b 0
)
where pyw >nul 2>nul && (
    start "" pyw -3 "%SCRIPT%" %*
    exit /b 0
)
where pythonw >nul 2>nul && (
    start "" pythonw "%SCRIPT%" %*
    exit /b 0
)
echo Python 3.10 or newer is needed to run the launcher.
echo Install it from https://www.python.org/downloads/ and run this again.
pause
exit /b 1
