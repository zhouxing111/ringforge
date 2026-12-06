@echo off
set "RF_PROJECT_DIR=%~dp0"
if not exist "%RF_PROJECT_DIR%.venv\Scripts\pythonw.exe" (
  echo First install: py -m venv .venv
  echo Then run: .venv\Scripts\python.exe -m pip install -e .
  pause
  exit /b 1
)
start "RingForge" "%RF_PROJECT_DIR%.venv\Scripts\pythonw.exe" -m ringforge.desktop --workspace "%RF_PROJECT_DIR%."
