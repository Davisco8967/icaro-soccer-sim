@echo off
rem Windows: double click to open the I.C.A.RO Sim app in the browser (app\icaro_app.py).
rem Needs Python 3 from python.org with "Add python.exe to PATH" ticked, and Webots R2025a.
rem Leave this window open while using the app; close it to quit.
setlocal
cd /d "%~dp0"
title ICARO Sim
rem Without Python, "python" is a Microsoft Store shortcut that fails with exit code 9009.
python -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>nul
if errorlevel 1 (
  echo Serve Python 3.8 o piu recente: installalo da python.org spuntando "Add python.exe to PATH".
  pause
  exit /b 1
)
python app\icaro_app.py %*
if errorlevel 1 pause
