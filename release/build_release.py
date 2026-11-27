#!/usr/bin/env python3
"""Run the offline release gates and build the public prerelease archives.

    python3 -B release/build_release.py --check
    python3 -B release/build_release.py --build

`--check` runs the pins, the unit tests, the helper host tests, the ELF
read-only check, the emulator (unless --skip-emulator) and the simulated
dry-run/self-test paths. `--build` adds the deterministic payload zip, the
`git archive` source zip, SHA256SUMS and the release notes with the hashes.

Nothing here touches a camera. Set A7C2_PYTHON to choose the interpreter used
for the subprocess gates (default: this interpreter). The full suite needs
rawpy, capstone, pyelftools, unicorn and gcc; use the research virtualenv.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VERSION = (REPO / "VERSION").read_text(encoding="utf8").strip()
CT6 = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
HELPER_C2 = CT6 / "helper_c2"
HELPER = CT6 / "helper"
DIST = REPO / "release" / "dist"
PAYLOAD = "afterimage-a7c2-%s-payload" % VERSION
SOURCE = "afterimage-a7c2-%s-source" % VERSION
RESEARCH = Path(os.environ.get("A7C2_RESEARCH", str(REPO.parent / "sony-a7cii-research-15fps-audit")))
PY = os.environ.get("A7C2_PYTHON", sys.executable)

FAILURES: list[str] = []
SKIPS: list[str] = []


def say(text=""):
    print(text, flush=True)


def run(name, cmd, cwd=REPO, env=None):
    say("-- %s" % name)
    merged = dict(os.environ)
    merged.update(env or {})
    try:
        p = subprocess.run([str(x) for x in cmd], cwd=str(cwd), env=merged, capture_output=True,
                           text=True, encoding="utf8", errors="replace", timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as exc:
        FAILURES.append(name)
        say("   FAIL (%s)" % exc)
        return False
    if p.returncode == 0:
        say("   PASS")
        return True
    FAILURES.append(name)
    say("   FAIL (exit %d)" % p.returncode)
    for stream in (p.stdout, p.stderr):
        tail = (stream or "").strip().splitlines()[-25:]
        for line in tail:
            say("   | " + line[:300])
    return False


def have(module):
    return subprocess.run([PY, "-c", "import %s" % module], capture_output=True).returncode == 0


def check_version():
    say("-- version and release text")
    if not VERSION or "/" in VERSION:
        FAILURES.append("version")
        say("   FAIL: VERSION is empty or contains '/'")
        return
    notes = REPO / "release" / "RELEASE_NOTES.md"
    text = notes.read_text(encoding="utf8") if notes.is_file() else ""
    if ("v" + VERSION) not in text:
        FAILURES.append("release notes")
        say("   FAIL: release/RELEASE_NOTES.md does not name v%s" % VERSION)
        return
    say("   PASS (%s)" % VERSION)


def check_pins():
    code = """
import hashlib, sys
from pathlib import Path
sys.path.insert(0, %r)
import c2_level_run as P
bad = []
for (level, design), sha in sorted(P.PINS.items()):
    path = P.library_file(level, design)
    got = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    if got != sha:
        bad.append((level, design, got))
print("pins checked:", len(P.PINS))
if bad:
    print("MISMATCH:", bad)
    sys.exit(1)
""" % str(CT6)
    run("pinned libraries match c2_level_run.PINS", [PY, "-I", "-B", "-c", code])


def check_burst_suite():
    common = ["-B", "-m", "unittest", "burst.test_apply_burst15", "burst.test_delivery", "burst.test_unlock", "-v"]
    run("burst delivery/unlock/session gates", [PY] + common,
        env={"BURST15_STRICT_ELF_CHECK": "1"})
    if have("rawpy"):
        run("burst cadence and measurement tests", [PY, "-B", "-m", "unittest", "burst.test_burst", "-v"])
    else:
        SKIPS.append("burst.test_burst (rawpy is not importable by %s)" % PY)
        say("-- burst cadence and measurement tests")
        say("   SKIP: rawpy is not importable by this interpreter")


def check_cleanup():
    run("desktop step-boundary tests", [PY, "-B", "-m", "unittest", "test_cleanup", "-v"], cwd=CT6)


def check_native():
    gcc = shutil.which("gcc")
    if not gcc:
        FAILURES.append("native helper tests")
        say("-- native helper tests")
        say("   FAIL: gcc is not installed")
        return
    temp = Path(tempfile.mkdtemp(prefix="afterimage-release-"))
    try:
        run("guarded-line core host test",
            [gcc, "-O2", "-Wall", "-Wextra", "-Werror", "-I.", "-I../helper", "test_code_write_core.c",
             "-o", str(temp / "t")], cwd=HELPER_C2)
        run("run guarded-line core host test", [temp / "t"])
        run("read-only core host test",
            [gcc, "-O2", "-Wall", "-Wextra", "-Werror", "-I.", "-I../helper", "test_inspect_core.c",
             "-o", str(temp / "ti")], cwd=HELPER_C2)
        run("run read-only core host test", [temp / "ti"])
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    for level in (32, 33, 34):
        run("helper source syntax, level %d" % level,
            [gcc, "-fsyntax-only", "-std=gnu11", "-ffreestanding", "-Wall", "-Wextra", "-Werror",
             "-DLEVEL=%d" % level, '-DCODE_H="expected_code_burst15_c2_v1.h"', "-I.", "-I../helper_c2", "readcheck.c"],
            cwd=HELPER)


def check_offline_apply():
    cases = [
        ("4K NTSC dry run", ["--dry-run", "--ntsc"]),
        ("4K NTSC self-test", ["--selftest", "--ntsc"]),
        ("4K PAL dry run", ["--dry-run", "--pal"]),
        ("4K PAL self-test", ["--selftest", "--pal"]),
        ("5.7K NTSC dry run", ["--dry-run", "--ntsc", "--real57"]),
        ("5.7K NTSC self-test", ["--selftest", "--ntsc", "--real57"]),
        ("5.7K PAL dry run", ["--dry-run", "--pal", "--real57"]),
        ("5.7K PAL self-test", ["--selftest", "--pal", "--real57"]),
    ]
    for name, args in cases:
        run("open-gate %s" % name, [PY, "-I", "-B", "open_gate_apply_c2.py"] + args, cwd=CT6)


def check_offline_burst():
    run("burst15 trial dry run", [PY, "-I", "-B", "burst/apply_burst15.py", "--dry-run"])
    run("burst15 trial self-test", [PY, "-I", "-B", "burst/apply_burst15.py", "--selftest"])


def check_elf():
    run("ELF: level 34 has no CP write call",
        [PY, "-I", "-B", "check_no_cp_write.py", "libJit_c2_level34_burst15_c2_v1.so"], cwd=HELPER_C2)
    run("ELF: level 32 has both transfer directions",
        [PY, "-I", "-B", "check_no_cp_write.py", "--expect", "write", "libJit_c2_level32_burst15_c2_v1.so"],
        cwd=HELPER_C2)


def check_emulator():
    if not have("unicorn"):
        SKIPS.append("helper_c2/emu_code_write.py (unicorn is not importable by %s)" % PY)
        say("-- burst15 emulator harness")
        say("   SKIP: unicorn is not importable by this interpreter")
        return
    run("burst15 emulator harness (levels 32/33/34)",
        [PY, "-I", "-B", "emu_code_write.py", "libJit_c2_level32_burst15_c2_v1.so",
         "libJit_c2_level33_burst15_c2_v1.so", "libJit_c2_level34_burst15_c2_v1.so"], cwd=HELPER_C2)


def check_verify_unlock():
    image = RESEARCH / "artifacts" / "bin" / "cpapp-b.bin"
    if not image.is_file():
        SKIPS.append("burst/verify_unlock.py (no %s)" % image)
        say("-- burst15 pinned-image verifier")
        say("   SKIP: %s is not present" % image)
        return
    run("burst15 pinned-image verifier", [PY, "-B", "burst/verify_unlock.py", str(RESEARCH)])


def excluded(rel):
    parts = rel.split("/")
    if any(part in {".git", ".venv", "__pycache__", "camera_private", "dist"} for part in parts):
        return True
    if Path(rel).suffix in {".pyc", ".log", ".tmp", ".zip"}:
        return True
    if Path(rel).name in {".DS_Store", "Thumbs.db", "desktop.ini"}:
        return True
    return rel == "android/A7CII-OpenGate.apk"       # source archive only; 31 MB, not camera payload


def git(*args):
    return subprocess.run(["git"] + list(args), cwd=str(REPO), capture_output=True, text=True)


def tracked_files():
    p = git("ls-files", "-z")
    if p.returncode != 0:
        raise SystemExit("STOP: git ls-files failed: %s" % p.stderr.strip())
    return [name for name in p.stdout.split("\0") if name]


def check_line_endings():
    files = [rel for rel in tracked_files() if rel.endswith((".cmd", ".sh", ".command"))]
    say("-- line endings (.cmd CRLF, .sh/.command LF)")
    bad = []
    for rel in files:
        data = (REPO / rel).read_bytes()
        if rel.endswith(".cmd"):
            if b"\r\n" not in data or data.replace(b"\r\n", b"").count(b"\n"):
                bad.append((rel, "must be CRLF-only"))
        elif b"\r\n" in data:
            bad.append((rel, "must be LF-only"))
    if bad:
        FAILURES.append("line endings")
        for rel, why in bad:
            say("   FAIL: %s: %s" % (rel, why))
    else:
        say("   PASS (%d files)" % len(files))


def payload_files():
    return [rel for rel in tracked_files() if not excluded(rel)]


def build_payload(root, out, files):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in files:
            src = root / rel
            if not src.is_file():
                raise SystemExit("STOP: %s is missing from the HEAD archive" % rel)
            info = zipfile.ZipInfo("%s/%s" % (PAYLOAD, rel), date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            # Suffix-based modes, not os.access: the zip is identical on Windows and Unix.
            mode = 0o755 if src.suffix in {".sh", ".command"} else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            z.writestr(info, src.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return files


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify_zip(path, required):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        bad = [n for n in names if any(part in {".git", ".venv", "__pycache__", "camera_private"} for part in n.split("/"))]
        missing = [r for r in required if r not in names]
        if bad or missing:
            raise SystemExit("STOP: %s has forbidden paths %s or missing %s" % (path.name, bad[:5], missing))
        if z.testzip() is not None:
            raise SystemExit("STOP: %s is corrupt" % path.name)


def require_clean():
    dirty = git("status", "--porcelain")
    if dirty.returncode != 0:
        raise SystemExit("STOP: git status failed: %s" % dirty.stderr.strip())
    if dirty.stdout.strip():
        raise SystemExit("STOP: the working tree is not clean; commit before --build:\n%s" % dirty.stdout)


def build(args):
    # The tree check runs before the first write: a failed build must leave the
    # previous dist, including its SHA256SUMS, consistent and untouched.
    require_clean()
    if FAILURES:
        raise SystemExit("STOP: %d gate(s) failed; no archives were written." % len(FAILURES))
    if SKIPS and not args.allow_skips:
        raise SystemExit("STOP: %d gate(s) skipped; a public build needs the full suite "
                         "(pass --allow-skips only for a private build)." % len(SKIPS))
    DIST.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix="afterimage-build-"))
    temps = []
    try:
        head = temp / "head.zip"
        p = git("archive", "--format=zip", "-o", str(head), "HEAD")
        if p.returncode != 0:
            raise SystemExit("STOP: git archive failed: %s" % p.stderr.strip())
        root = temp / "src"
        with zipfile.ZipFile(head) as z:
            z.extractall(root)
        files = payload_files()
        payload_tmp = DIST / (".%s.tmp.zip" % PAYLOAD)
        source_tmp = DIST / (".%s.tmp.zip" % SOURCE)
        sums_tmp = DIST / ".SHA256SUMS.tmp"
        contents_tmp = DIST / ".PAYLOAD_CONTENTS.tmp"
        notes_tmp = DIST / ".RELEASE_NOTES.tmp"
        temps = [payload_tmp, source_tmp, sums_tmp, contents_tmp, notes_tmp]

        say()
        say("-- payload archive")
        build_payload(root, payload_tmp, files)
        verify_zip(payload_tmp, [
            "%s/README.md" % PAYLOAD,
            "%s/LICENSE" % PAYLOAD,
            "%s/windows/tools/camera_tests/CT6_memory_read_check/open_gate_apply_c2.py" % PAYLOAD,
            "%s/windows/tools/camera_tests/CT6_memory_read_check/helper_c2/libJit_c2_level34_burst15_c2_v1.so" % PAYLOAD,
            "%s/windows/tools/reference/a7iv_602/0700_part_image/dev/nflasha15/share/pmbp/DeviceInfo.xml" % PAYLOAD,
            "%s/linux/run.sh" % PAYLOAD,
            "%s/macos/run.sh" % PAYLOAD,
            "%s/burst/apply_burst15.py" % PAYLOAD,
        ])
        say("   %s (%d files)" % (payload_tmp.name, len(files)))

        say("-- source archive")
        p = git("archive", "--format=zip", "--prefix=%s/" % SOURCE, "-o", str(source_tmp), "HEAD")
        if p.returncode != 0:
            raise SystemExit("STOP: git archive failed: %s" % p.stderr.strip())
        verify_zip(source_tmp, ["%s/README.md" % SOURCE, "%s/android/A7CII-OpenGate.apk" % SOURCE])
        say("   %s" % source_tmp.name)

        sums = "".join("%s  %s.zip\n" % (sha256(path), name)
                       for path, name in ((payload_tmp, PAYLOAD), (source_tmp, SOURCE)))
        sums_tmp.write_text(sums, encoding="utf8")
        contents_tmp.write_text("".join("%s  %s\n" % (sha256(root / rel), rel) for rel in files), encoding="utf8")
        notes = (REPO / "release" / "RELEASE_NOTES.md").read_text(encoding="utf8").rstrip()
        notes += "\n\n## SHA-256 of this release's archives\n\n```\n" + sums + "```\n"
        notes_tmp.write_text(notes, encoding="utf8")

        # Every artifact exists and has been verified. Invalidate the old sums
        # first, then replace in one pass, so new files are never paired with
        # old sums.
        old_sums = DIST / "SHA256SUMS"
        if old_sums.exists():
            old_sums.unlink()
        os.replace(payload_tmp, DIST / ("%s.zip" % PAYLOAD))
        os.replace(source_tmp, DIST / ("%s.zip" % SOURCE))
        os.replace(contents_tmp, DIST / "PAYLOAD_CONTENTS.txt")
        os.replace(notes_tmp, DIST / "RELEASE_NOTES.md")
        os.replace(sums_tmp, DIST / "SHA256SUMS")
    finally:
        shutil.rmtree(temp, ignore_errors=True)
        for path in temps:
            try:
                path.unlink()
            except OSError:
                pass

    say()
    say("Wrote:")
    for path in sorted(DIST.iterdir()):
        if path.is_file():
            say("  %s  %d bytes" % (path.name, path.stat().st_size))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="run the offline gates only")
    ap.add_argument("--build", action="store_true", help="run the gates and write the release archives")
    ap.add_argument("--skip-emulator", action="store_true", help="skip the Unicorn harness (the rest still runs)")
    ap.add_argument("--allow-skips", action="store_true",
                    help="with --build: allow skipped gates (a public release needs the full suite)")
    args = ap.parse_args()
    if not (args.check or args.build):
        ap.error("choose --check or --build")
    if args.build:
        require_clean()                     # before the gates and before any write
    say("Afterimage release %s" % VERSION)
    say("Python: %s" % PY)
    check_version()
    check_line_endings()
    check_pins()
    check_burst_suite()
    check_cleanup()
    check_native()
    check_offline_apply()
    check_offline_burst()
    check_elf()
    check_verify_unlock()
    if not args.skip_emulator:
        check_emulator()
    say()
    if SKIPS:
        say("Skipped:")
        for item in SKIPS:
            say("  - " + item)
    if FAILURES:
        say()
        say("FAILED %d gate(s): %s" % (len(FAILURES), ", ".join(FAILURES)))
        raise SystemExit(1)
    say("All offline gates passed.")
    if args.build:
        build(args)


if __name__ == "__main__":
    main()
