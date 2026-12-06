@echo off
rem Windows: double click to open the I.C.A.RO Sim app in the browser (app\icaro_app.py).
rem Needs Python 3 from python.org with "Add python.exe to PATH" ticked, and Webots R2025a;
rem the single package (scripts/package.py) has both inside, in python\ and webots\.
rem Leave this window open while using the app; close it to quit.
setlocal
cd /d "%~dp0"
title ICARO Sim
rem The Python and the Webots of the package come first, for the app, make.cmd and the
rem referee (Webots starts it with the "python" it finds on PATH).
if exist "%~dp0python\python.exe" set "PATH=%~dp0python;%PATH%"
if exist "%~dp0webots\msys64\mingw64\bin\webots.exe" set "WEBOTS_HOME=%~dp0webots"
rem Without Python, "python" is a Microsoft Store shortcut that fails with exit code 9009.
python -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if errorlevel 1 (
  echo Serve Python 3.8 o piu recente: installalo da python.org spuntando "Add python.exe to PATH".
  pause
  exit /b 1
)
python app\icaro_app.py %*
rem Its exit code goes back to whoever started it (the package workflow runs --selftest).
set "status=%ERRORLEVEL%"
if not "%status%"=="0" pause
exit /b %status%
