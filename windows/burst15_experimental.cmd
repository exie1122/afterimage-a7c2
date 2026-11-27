@echo off
rem EXPERIMENTAL, NEVER RUN ON A CAMERA: the burst15 15 fps request (CP code, levels 32/33/34).
rem This is not the open-gate movie kit and it is not part of the apply pipeline.
rem The recommended first step is --inspect (level 34, read only). --apply runs level 34 first
rem and refuses to write unless that exact check reports VERDICT: STOCK.
rem Options: --inspect  --apply  --undo  --dry-run  --selftest
rem Read the release notes and burst\DELIVERY.md before a live run.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "..\burst\apply_burst15.py" %*
if errorlevel 1 (
  echo.
  pause
  exit /b 1
)
echo.
echo The sessions are in windows\camera_private (newest folders). Review these files before sharing.
pause
exit /b 0
