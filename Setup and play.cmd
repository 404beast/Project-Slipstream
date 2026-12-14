@echo off
if not exist "%~dp0build\slipstream.exe" (
    echo Build Project Slipstream first:
    echo     scripts\build.cmd -DGT6_TARGET=BCUS98114-v104
    pause
    exit /b 1
)
"%~dp0build\slipstream.exe"
