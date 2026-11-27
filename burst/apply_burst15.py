"""Manual, experimental entry point for the burst15 CP code patch (levels 32/33/34).

This is the only orchestrated entry point in the public kit for the burst15
two-byte CP code change. It is deliberately separate from
`open_gate_apply_c2.py`: the design record stays `"deployable": false`, and no
movie step calls it. The underlying runner can also be invoked directly as an
expert path (`c2_level_run.py --level 32`), which skips this orchestrator's
level 34 precondition; the on-camera guarded-line core still refuses non-stock
bytes.

The patch has never run on a camera. What is proven is that the pinned stock
image, the generated guard header and the three built libraries agree, and that
the libraries behave as designed against a model camera (Unicorn). Physical
15 fps exposure cadence, compressor completion, buffer lifetime, card
throughput, CP code write protection and instruction-cache coherence are all
unmeasured. Full-frame readout is already slower than a 66 ms period; the
target is APS-C only.

The commands are deliberately small:

    --inspect   level 34, read only. It must report VERDICT: STOCK.
    --apply     level 34 first, then (only if that exact stock verdict passes)
                level 32, the guarded two-byte write.
    --undo      level 33, the guarded put-back.
    --dry-run   the runner's simulated dry run for all three levels. Nothing sent.
    --selftest  the runner's full offline self-test for all three levels. Nothing sent.

A live apply is one power-on only: the CP loads the stock image again on a cold
boot. Do not power the camera off between --apply and the measured burst. Every
helper is still staged as /tmp/jiritsu/libJit.so on the nflasha6 service
partition, so a power loss or USB disconnect during the create or delete is the
one risk no read-only build removes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
TOOLS = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
sys.path.insert(0, str(TOOLS))

import c2_level_run as P  # noqa: E402
import open_gate_apply_c2 as OG  # noqa: E402

DESIGN = "burst15_c2_v1"
FIRMWARE = P.FIRMWARE
SITE = 0x4A0340
RUNNER = TOOLS / "c2_level_run.py"
LEVELS = {34: "inspect (read only)", 32: "apply", 33: "put back"}
PINS = {level: P.PINS[(level, DESIGN)] for level in LEVELS}


def say(text=""):
    print(text, flush=True)


def check_pins():
    """Every burst15 library is on this PC and is the file whose hash is pinned."""
    for level in sorted(LEVELS):
        path = P.library_file(level, DESIGN)
        if not path.is_file():
            raise SystemExit("STOP: %s is missing. Nothing was sent." % path)
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        if got != PINS[level]:
            raise SystemExit("STOP: %s is not the pinned file (SHA-256 %s). Nothing was sent." % (path.name, got))
    say("The three burst15 libraries are present and have the pinned hashes.")


def outcome(folder, level, library_sha):
    """The exact, fail-closed reading of one burst15 session.

    Levels 32/33 complete with a successful result only when the guarded core
    says DONE or NOTHING TO DO and did not roll back. Level 34 must be the one
    exact stock confirmation the runner defines, not merely a completed session.
    """
    man = None
    try:
        man = json.loads((Path(folder) / "manifest.json").read_text(encoding="utf8"))
        ct6 = man["results"]["ct6"]
    except (OSError, KeyError, TypeError, ValueError) as e:
        why = man.get("error") if isinstance(man, dict) else None
        if why:
            return False, "the run stopped before the step began (%s)" % why, None
        return False, "the session's record could not be read (%s)" % e, None
    if man.get("status") != "completed":
        return False, "the run did not complete (%s)" % (man.get("error") or man.get("status")), None
    if not isinstance(ct6, dict) or ct6.get("library_on_camera_after") is not False:
        return False, "helper removal was not confirmed; inspect this session before any further run", None
    identity = man["results"]
    if (identity.get("level") != level or identity.get("design") != DESIGN
            or ct6.get("library_sha256") != library_sha or ct6.get("library_sent") is not True):
        return False, "the session does not match the requested step and helper", None
    if type(ct6.get("write_status")) is not int or ct6["write_status"] != 0:
        return False, "the helper write was not acknowledged as successful", None
    res = ct6.get("result")
    if (not isinstance(res, dict) or ct6.get("result_found") is not True
            or res.get("header_ok") is not True or res.get("complete") is not True):
        return False, "the camera gave no complete result", None
    sha = OG.saved_result_sha(folder, res.get("sha256"))
    if sha is None:
        return False, "the saved result is missing or its hash differs from the session record", None
    if level == 34:
        f = res.get("level34")
        if not isinstance(f, dict):
            return False, "the camera gave no level 34 result", sha
        if f.get("passed") is not True or f.get("verdict") != "STOCK":
            return False, "the read-only check did not confirm the stock line (verdict %s)" % f.get("verdict"), sha
        if f.get("read_only") is not True or f.get("checks_passed") is not True:
            return False, "the read-only check's guard or read-only marker did not pass", sha
        return True, "stock line confirmed, nothing was written", sha
    f = res.get("level3233")
    if not isinstance(f, dict):
        return False, "the camera gave no level 32/33 result", sha
    if f.get("undo_incomplete") is not False:
        return False, "THE STEP FAILED AND ITS UNDO DID NOT COMPLETE; cold boot the camera", sha
    if f.get("undone") is True or f.get("refused") or f.get("problems"):
        return False, "the step reported rollback, refusal or errors", sha
    if f.get("done") is True and f.get("nothing_to_do") is True:
        return False, "conflicting step results", sha
    if f.get("done") is True:
        return True, "done", sha
    if f.get("nothing_to_do") is True:
        return True, "already in place, nothing to do", sha
    return False, "the step did not record a successful result", sha


def run_step(n, total, level, what, firmware, clear):
    say()
    say("=" * 78)
    say("Step %d of %d: level %d, %s: %s" % (n, total, level, DESIGN, what))
    say("=" * 78)
    cmd = [sys.executable, "-I", "-B", str(RUNNER), "--go", "--level", str(level), "--design", DESIGN,
           "--firmware-shown", firmware, "--library-sha256", PINS[level]]
    if clear:
        cmd += ["--clear-result", clear]
    folder = None
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf8", errors="replace", cwd=str(TOOLS.parent),
                         env={**os.environ, "PYTHONIOENCODING": "utf8"})
    for line in p.stdout:
        line = line.rstrip("\n")
        say("  " + line)
        m = re.match(r"Session folder: (.+)$", line)
        if m:
            folder = m.group(1).strip()
    p.wait()
    if folder is None:
        return False, "the run ended before a session was saved (exit code %d)" % p.returncode, None
    ok, text, got = outcome(folder, level, PINS[level])
    if p.returncode != 0 and ok:
        ok, text = False, "the run ended with exit code %d" % p.returncode
    return ok, text, got


def require_ready(first):
    try:
        return OG.wait_for_drive(first=first), False
    except KeyboardInterrupt:
        return False, True


def live_inspect(firmware, clear):
    return run_step(1, 1, 34, LEVELS[34], firmware, clear)


def live_apply(firmware, clear):
    # The read-only check is not optional: the write is refused unless that
    # exact verdict is STOCK. A fresh level 34 result is cleared before level 32.
    ok, text, got = run_step(1, 2, 34, LEVELS[34], firmware, clear)
    if not ok:
        say()
        say("STOPPED before any write: %s." % text)
        return False
    if input("Type APPLY BURST15 to write the pinned two-byte CP code change: ").strip() != "APPLY BURST15":
        say("Not confirmed. The read-only check wrote nothing and no code write was sent.")
        return False
    ready, interrupted = require_ready(first=False)
    if interrupted or not ready:
        say()
        say("STOPPED before the write: the camera did not show as a USB drive. Nothing of level 32 was sent.")
        return False
    ok, text, _ = run_step(2, 2, 32, LEVELS[32], firmware, got)
    if not ok:
        say()
        say("STOPPED at the write: %s." % text)
        say("Follow the UNDO INCOMPLETE instruction if it was printed; otherwise cold boot the camera.")
        return False
    say()
    say("=" * 78)
    say("THE BURST15 CODE CHANGE IS IN THIS POWER-ON ONLY.")
    say("=" * 78)
    say("Do NOT power the camera off and do NOT cold boot: either reloads the stock code.")
    say("Take one short measured burst now, then put the camera back with --undo.")
    say()
    say("Settings: Hi+, electronic shutter, APS-C, compressed RAW only. Keep the burst short.")
    say("Copy every original ARW from the burst into one directory and run:")
    say("  python3 burst/measure.py /path/to/one-burst")
    say("  (needs rawpy and the exiftool binary; use the launcher's Python environment)")
    say("Compare with the 9.994 fps stock baseline in burst/README.md. A nominal 66 ms request")
    say("is not 15 fps; the measurement decides. If the camera powers off, the run is void.")
    say()
    say("After measuring: run this launcher with --undo (or cold boot after saving the files).")
    return True


def live_undo(firmware, clear):
    ok, text, _ = run_step(1, 1, 33, LEVELS[33], firmware, clear)
    if ok:
        say()
        say("The put-back completed. Run --inspect to confirm the stock line read-only, then")
        say("cold boot before leaving the camera. Save the session folder for diagnosis.")
    return ok


def offline(mode):
    check_pins()
    failures = 0
    for level in (34, 32, 33):
        say()
        say("--- level %d: %s (%s) ---" % (level, LEVELS[level], mode))
        r = subprocess.run([sys.executable, "-I", "-B", str(RUNNER), mode, "--level", str(level),
                            "--design", DESIGN], capture_output=True, text=True,
                           encoding="utf8", errors="replace", cwd=str(TOOLS))
        lines = r.stdout.strip().splitlines()
        for line in lines[-6:] if mode == "--selftest" else lines[:3] + ["  ..."] + lines[-2:]:
            say("  " + line[:200])
        if r.returncode != 0:
            failures += 1
            say("  FAILED (exit %d): %s" % (r.returncode, (r.stderr or r.stdout)[-500:]))
    if failures:
        raise SystemExit("STOP: %d offline burst15 checks failed. Nothing was sent." % failures)
    say()
    say("All three burst15 levels passed their %s. Nothing was sent to any device." % mode.lstrip("-"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--inspect", action="store_true", help="level 34: read the CP line and require VERDICT: STOCK (nothing is written)")
    g.add_argument("--apply", action="store_true", help="level 34 first, then level 32: write the two-byte CP code change")
    g.add_argument("--undo", action="store_true", help="level 33: guarded put-back of the two-byte CP code change")
    g.add_argument("--dry-run", action="store_true", help="simulated dry run for levels 34, 32 and 33; nothing is sent")
    g.add_argument("--selftest", action="store_true", help="full offline self-test for levels 34, 32 and 33; nothing is sent")
    args = ap.parse_args()
    if not any((args.inspect, args.apply, args.undo, args.dry_run, args.selftest)):
        ap.error("choose --inspect, --apply, --undo, --dry-run or --selftest")
    if args.dry_run or args.selftest:
        return offline("--dry-run" if args.dry_run else "--selftest")

    check_pins()
    say()
    say("EXPERIMENTAL: the burst15 change has NEVER run on a camera.")
    say("It is a volatile CP code write, not a firmware update. A cold boot reloads stock.")
    say("The A7C II is the only body this targets: %s firmware %s." % (P.MODEL, FIRMWARE))
    say("The helper is staged on service flash (nflasha6) and deleted afterwards; a power loss")
    say("or USB disconnect during that create or delete is not provably recoverable.")
    say()
    shown = input("Type the firmware version the camera shows (Menu > Setup > Version): ").strip()
    if shown != FIRMWARE:
        raise SystemExit("This is only for A7C II firmware %s. Nothing was sent." % FIRMWARE)
    if input("Type YES to continue: ").strip() != "YES":
        raise SystemExit("Not confirmed. Nothing was sent.")

    clear = OG.last_result_sha()
    if not require_ready(first=True)[0]:
        say()
        say("STOPPED: the camera did not show as a USB drive. Nothing was sent.")
        return 1
    if args.inspect:
        ok, text, _ = live_inspect(shown, clear)
        say()
        say("INSPECTION PASSED: %s." % text if ok else "INSPECTION DID NOT PASS: %s." % text)
        return 0 if ok else 1
    if args.apply:
        return 0 if live_apply(shown, clear) else 1
    return 0 if live_undo(shown, clear) else 1


if __name__ == "__main__":
    raise SystemExit(main())
