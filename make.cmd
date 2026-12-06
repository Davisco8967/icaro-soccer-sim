@echo off
rem Windows version of "make": make build, make test, make unit, make clean.
rem In cmd type "make build"; in PowerShell ".\make build".
rem It runs the Makefile with the make, sh and g++ that ship with Webots R2025a (its msys64
rem folder), so the only other thing to install is Python 3 from python.org, with
rem "Add python.exe to PATH" ticked (Webots needs it too, for the referee).
setlocal
rem The single package (scripts/package.py) has its own Webots and Python: they come first.
if exist "%~dp0webots\msys64\usr\bin\make.exe" set "WEBOTS_HOME=%~dp0webots"
if exist "%~dp0python\python.exe" set "PATH=%~dp0python;%PATH%"
if not defined WEBOTS_HOME if exist "%ProgramFiles%\Webots\msys64\usr\bin\make.exe" set "WEBOTS_HOME=%ProgramFiles%\Webots"
if not defined WEBOTS_HOME if exist "%LOCALAPPDATA%\Programs\Webots\msys64\usr\bin\make.exe" set "WEBOTS_HOME=%LOCALAPPDATA%\Programs\Webots"
if not exist "%WEBOTS_HOME%\msys64\usr\bin\make.exe" (
  echo Webots R2025a not found: install it, or set WEBOTS_HOME to its folder.
  exit /b 1
)
rem Without Python, "python" is a Microsoft Store shortcut that fails with exit code 9009.
python -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if errorlevel 1 (
  echo Python 3.8 or newer not found: install it from python.org with "Add python.exe to PATH".
  exit /b 1
)
rem The installer puts the runtime DLLs of g++ (libwinpthread-1, libgcc_s_seh-1, libstdc++-6)
rem in mingw64\bin\cpp, not next to g++.exe: without that folder g++ fails with exit code 127.
set "PATH=%WEBOTS_HOME%\msys64\mingw64\bin\cpp;%WEBOTS_HOME%\msys64\mingw64\bin;%WEBOTS_HOME%\msys64\usr\bin;%PATH%"
make.exe %*
exit /b %ERRORLEVEL%
