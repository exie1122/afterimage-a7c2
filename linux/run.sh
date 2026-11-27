#!/bin/bash
# Shared by the .sh launchers: runs the Windows kit's own tools (open_gate_apply_c2.py) with this
# folder's Python.
#   run.sh apply <open_gate_apply_c2.py arguments>
#   run.sh burst15 <apply_burst15.py arguments>
# Linux keeps its own usb-storage driver on the camera's memory card, and both unmounting the card
# and taking that driver over need root rights, so a live run goes through sudo. --dry-run and
# --selftest send nothing and run without it.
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
# NixOS and Nix, as setup.sh: re-exec this script inside this folder's nix shell (shell.nix),
# which Python needs to find libusb (no ldconfig cache there). IN_NIX_SHELL stops a second entry.
if [ -z "$IN_NIX_SHELL" ] && [ -e /nix/store ] && command -v nix-shell >/dev/null 2>&1; then
  exec nix-shell "$PWD/shell.nix" --run "$(printf '%q ' "$PWD/$(basename "$0")" "$@")"
fi
case "$1" in
  apply) SCRIPT="$TOOLS/open_gate_apply_c2.py" ;;
  burst15) SCRIPT="$PWD/../burst/apply_burst15.py" ;;
  *) echo "run.sh: first argument must be apply or burst15"; close 2 ;;
esac
shift
if [ ! -x "$PY" ]; then
  echo "Python environment missing: run setup.sh first."
  close 1
fi
case " $* " in
  *" --dry-run "*|*" --selftest "*|*" --help "*|*" -h "*) "$PY" -I -B "$SCRIPT" "$@"; close $? ;;
esac
echo "Linux asks for your password: unmounting the camera's memory card and taking its usb-storage"
echo "driver over need admin rights."
# The Nix shell identifies one libusb output. Never pass the caller's loader search path to root.
ASROOT=()
if [ -n "${A7CII_NIX_LIBUSB:-}" ]; then
  if [[ ! "$A7CII_NIX_LIBUSB" =~ ^/nix/store/[0-9a-z]{32}-libusb-[0-9][0-9.]*(-lib)?/lib$ ]] ||
     [ "$(realpath -e -- "$A7CII_NIX_LIBUSB")" != "$A7CII_NIX_LIBUSB" ] ||
     [ ! -f "$A7CII_NIX_LIBUSB/libusb-1.0.so" ]; then
    echo "Could not verify the Nix libusb directory." >&2
    close 1
  fi
  ASROOT=(/usr/bin/env "LD_LIBRARY_PATH=$A7CII_NIX_LIBUSB")
fi
# Create the private parent as the desktop user. Each runner gives back only its own new files.
(umask 077 && mkdir -p "$PRIVATE") || close 1
sudo "${ASROOT[@]}" "$PY" -I -B "$SCRIPT" "$@"
close $?
