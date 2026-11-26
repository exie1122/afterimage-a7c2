@echo off
rem Sony A7C II (firmware 2.01): put the 5.7K state back to stock step by step (press C2 in movie mode until the screen is at 3:2 first; a cold boot does the same).
rem Each desktop step checks removal of its helper from service flash.
rem Asks whether the camera is set to NTSC (24p) or PAL (25p). Extra options are passed on, e.g.  --ntsc  --pal  --dry-run  --selftest  --no-cycle  --no-lcd32  --rate100  --no-meta
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\open_gate_apply_c2.py" --real57 --putback %*
if errorlevel 1 exit /b %errorlevel%
echo.
echo The sessions are in windows\camera_private (newest folders). Review these files before sharing.
pause
exit /b 0
