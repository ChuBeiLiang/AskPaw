@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist "runtime\python.exe" (
  "runtime\python.exe" main.py
) else (
  python main.py
)
if errorlevel 1 (
  echo.
  echo AskPaw could not start. Please copy the error above for troubleshooting.
  pause
)
