@echo off
setlocal
title AutoIXD
cd /d "%~dp0"
echo Dang khoi dong AutoIXD. Dong cua so nay de tat.
set "PY=python"
if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
    goto run
)
rem Prefer the current Python. Try the Windows launcher only if dependencies are missing.
set "CHECK=import importlib.util as u, sys; sys.exit(0 if all(u.find_spec(m) for m in ('openpyxl','jsonschema','xlrd','win32com')) else 1)"
python -I -B -c "%CHECK%" 2>nul
if not errorlevel 1 goto run
py -3 -I -B -c "%CHECK%" 2>nul
if errorlevel 1 goto run
rem Child modules also use python.exe via PATH.
for /f "delims=" %%P in ('py -3 -I -B -c "import sys; print(sys.executable)"') do (
    set "PY=%%P"
    set "PATH=%%~dpP;%PATH%"
)
:run
"%PY%" -I -u -B app\chay.py --mo
pause
