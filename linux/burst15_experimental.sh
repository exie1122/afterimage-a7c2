#!/bin/bash
# EXPERIMENTAL, NEVER RUN ON A CAMERA: the burst15 15 fps request (CP code, levels 32/33/34).
# This is not the open-gate movie kit and it is not part of the apply pipeline.
# The recommended first step is --inspect (level 34, read only). --apply runs level 34 first
# and refuses to write unless that exact check reports VERDICT: STOCK.
# Options: --inspect  --apply  --undo  --dry-run  --selftest
# Read the release notes and burst/DELIVERY.md before a live run.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" burst15 "$@"
