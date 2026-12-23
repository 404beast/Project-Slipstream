@echo off
REM Configure + build with clang-cl + Ninja inside a VS x64 environment.
REM Usage: scripts\build.cmd [extra cmake args]
set "CLANGCL=C:/Program Files/LLVM/bin/clang-cl.exe"
if not "%SLIPSTREAM_BUILD_TOOLS%"=="" goto private
set "PATH=C:\Program Files (x86)\Microsoft Visual Studio\Installer;%PATH%"
REM Community at its default path, else any VS 2022 with the C++ tools (Build Tools).
set "VSDIR=C:\Program Files\Microsoft Visual Studio\2022\Community"
if exist "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" goto havevs
for /f "usebackq delims=" %%I in (`vswhere.exe -products * -latest -version "[17.0,18.0)" -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%I"
:havevs
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
goto ready
:private
REM The folder scripts\player\get_build_tools.py fills: nothing installed is used.
set "T=%SLIPSTREAM_BUILD_TOOLS%"
if not exist "%T%\llvm\bin\clang-cl.exe" echo No build tools in "%T%" & exit /b 1
set "PATH=%T%\llvm\bin;%T%\cmake\bin;%T%\ninja;%T%\sdk\bin;%T%\python;%SystemRoot%\System32;%SystemRoot%"
set "INCLUDE=%T%\msvc\include;%T%\sdk\include\ucrt;%T%\sdk\include\shared;%T%\sdk\include\um;%T%\sdk\include\winrt"
set "LIB=%T%\msvc\lib;%T%\sdk\lib\ucrt;%T%\sdk\lib\um"
REM clang-cl reads this version from cl.exe, which is not among them.
set "CL=-fms-compatibility-version=19.44.35230"
set "CLANGCL=%T:\=/%/llvm/bin/clang-cl.exe"
:ready
REM PS3RECOMP_DIR defaults to a checkout used only by this port. Building
REM against a copy keeps a half-finished edit in a shared ps3recomp tree from
REM breaking this build, and vice versa.
if "%PS3RECOMP_DIR%"=="" set PS3RECOMP_DIR=%~dp0..\..\ps3recomp-slipstream
cmake -S "%~dp0.." -B "%~dp0..\build" -G Ninja ^
  -DPS3RECOMP_DIR="%PS3RECOMP_DIR:\=/%" ^
  -DCMAKE_BUILD_TYPE=Release ^
  -DGT6_PGO_AUTO=ON ^
  -DCMAKE_C_COMPILER="%CLANGCL%" ^
  -DCMAKE_CXX_COMPILER="%CLANGCL%" %* || exit /b 1
cmake --build "%~dp0..\build" || exit /b 1
