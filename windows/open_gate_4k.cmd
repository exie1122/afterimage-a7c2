@echo off
rem Sony A7C II (firmware 2.01): 4K open gate: 3840x2560 (XAVC HS 4K or XAVC S 4K, 24p; PAL: XAVC S 4K 25p), rear screen 3:2 with focus frames, C2 de-squeeze preview.
rem Each desktop step checks removal of its helper from service flash.
rem Asks whether the camera is set to NTSC (24p) or PAL (25p). Extra options are passed on, e.g.  --ntsc  --pal  --dry-run  --selftest  --no-cycle  --no-lcd32  --rate100  --no-meta
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\open_gate_apply_c2.py"  %*
if errorlevel 1 exit /b %errorlevel%
echo.
echo The sessions are in windows\camera_private (newest folders). Review these files before sharing.
pause
exit /b 0
