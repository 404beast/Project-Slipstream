@echo off
rem Runs the online server on this PC. Close the window to stop it.
rem Options go to the server, for example:  host.cmd --public-address 203.0.113.9
setlocal
cd /d "%~dp0.."
set "PY="
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY if exist "build-tools\python\python.exe" set "PY=build-tools\python\python.exe"
if not defined PY where py >nul 2>nul && set "PY=py"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo The server needs Python 3.10 or newer: https://www.python.org/downloads/
    pause
    exit /b 1
)
title Slipstream online server
echo Players reach this PC at one of these addresses:
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do echo    %%a
echo From outside your home they need your internet address, and your router must
echo forward TCP 36100, UDP 36100 and TCP 36180 to this PC.
echo.
"%PY%" server\slipstream_server.py %*
pause
