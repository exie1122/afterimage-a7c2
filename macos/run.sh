#!/bin/bash
# Shared by the .command launchers: runs the Windows kit's own tools (open_gate_apply_c2.py) with this folder's Python.
#   run.sh apply <open_gate_apply_c2.py arguments>
#   run.sh burst15 <apply_burst15.py arguments>
# macOS keeps its own mass-storage driver on the camera, and only root may take the camera over from it, so a live
# run goes through sudo. --dry-run and --selftest send nothing and run without it.
cd "$(dirname "$0")" || exit 1
PY="$PWD/.venv/bin/python"
TOOLS="$PWD/../windows/tools/camera_tests/CT6_memory_read_check"
PRIVATE="$PWD/../windows/camera_private"
close() {
  if [ "$1" -eq 0 ] && [ -t 0 ]; then
    read -r -p "Press Return to close. "
  fi
  exit "$1"
}
case "$1" in
  apply) SCRIPT="$TOOLS/open_gate_apply_c2.py" ;;
  burst15) SCRIPT="$PWD/../burst/apply_burst15.py" ;;
  *) echo "run.sh: first argument must be apply or burst15"; close 2 ;;
esac
shift
if [ ! -x "$PY" ]; then
  echo "Python environment missing: run setup.command first."
  close 1
fi
case " $* " in
  *" --dry-run "*|*" --selftest "*|*" --help "*|*" -h "*) "$PY" -I -B "$SCRIPT" "$@"; close $? ;;
esac
echo "macOS asks for your password: taking the camera over from its own USB driver needs admin rights."
# Create the private parent as the desktop user. Each runner gives back only its own new files.
(umask 077 && mkdir -p "$PRIVATE") || close 1
sudo "$PY" -I -B "$SCRIPT" "$@"
close $?
