# Afterimage v0.1.0-experimental

**Status: EXPERIMENTAL PRERELEASE.** This is not a supported firmware update,
not a stable release, and not a warranty. It is research tooling for one body
and one firmware version, published so the work can be inspected and repeated.

Afterimage is an unofficial, open-source field kit for the **Sony A7C II
(ILCE-7CM2), firmware 2.01**. It builds on Arcane Lantern's open-gate field kit
and the Linux port. This first release packages two payloads with very different
levels of evidence:

| Payload | What it changes | Evidence |
| --- | --- | --- |
| **Open-gate RAM kit** (`open_gate_4k`, `open_gate_5.7k`) | Movie settings in camera RAM: 3840x2560 or 5760x3840 3:2 recording, rear screen and C2 preview | Field runs on real A7C II bodies; see `README.md` |
| **burst15 experimental** (`burst15_experimental`, `burst/apply_burst15.py`) | Two bytes of capture-processor **code**: the Hi+ interval selector's fps input becomes 15, so the nominal request is 100 ms -> 66 ms | **Emulator-verified only. It has never run on a camera.** |

The burst15 payload is bundled because the fork now contains it. Bundling it is
not a claim that it works. The design record stays `"deployable": false`, it is
not wired into `open_gate_apply_c2.py`, and the only orchestrated live entry
point is a separate manual launcher that runs the read-only level 34 check
first. The underlying runner can also be invoked directly as an expert path
(`c2_level_run.py --level 32`); that skips the orchestrator's level 34
precondition, so the documented launcher sequence is the one to follow.

## Read this before running anything

- **Target:** A7C II (ILCE-7CM2), firmware **2.01** only. The helpers check the
  camera's bytes and refuse to write on any other body or firmware. They do not
  turn a different camera into a supported one.
- **The movie changes target RAM.** A cold boot (power off, battery out for 10
  seconds) reloads the stock settings. A stop can leave earlier steps active, so
  do not record in an incomplete state.
- **Every helper is staged on service flash.** Each desktop step writes
  `/tmp/jiritsu/libJit.so` to the `nflasha6` service partition and deletes it
  afterwards. A power loss or USB disconnect during that create or delete is
  not provably recoverable from the host, and this kit has no documented
  recovery for an unmountable `nflasha6`. The read-only level 34 build removes
  the coprocessor write path; it cannot remove this risk.
- **In-camera playback of open-gate clips is unsupported.** A PAL 4K owner
  reported a freeze when playing a recorded clip on the camera. The archive ends
  before playback and contains neither the clip nor a trace. Review recordings
  on a computer. See the playback-freeze and codec-level sections in `README.md`.
- **The 15 fps burst is not established.** A nominal 66 ms request is not a
  measured 15 fps cadence. Physical exposure cadence, compressor completion,
  buffer lifetime, card throughput, CP code write protection and instruction-
  cache coherence are all unmeasured. Full-frame readout is already above the
  66 ms period; the target is APS-C compressed RAW.
- **A cold boot clears the burst15 patch too.** Do not power the camera off
  between apply and measurement. If it powers off, the run is void.

## What is in the payload archive

The `afterimage-a7c2-0.1.0-experimental-payload.zip` asset is the runtime kit.
It contains the launchers, setup scripts, the pinned helper libraries, the
known-answer `DeviceInfo.xml`, the designs and the research records. It does not
contain the inherited Android APK or any local virtual environment.

```
windows/   open_gate_4k.cmd, open_gate_5.7k.cmd, both putback .cmd,
           burst15_experimental.cmd, setup.cmd
macos/     the same five launchers as .command, plus setup.command and run.sh
linux/     the same five launchers as .sh, plus setup.sh, run.sh and the Nix files
burst/     the burst15 records, measure.py, and apply_burst15.py
windows/tools/camera_tests/CT6_memory_read_check/
           the apply runner and the 31 pinned .so libraries
```

The full source archive (`-source.zip`) adds the inherited Android APK and
everything else tracked in the repository at the tag.

## Quick start

Follow the platform section in `README.md`. In short:

```sh
# Windows: run windows/setup.cmd once, install the libusb-win32 driver with Zadig, then a launcher.
# macOS:   double-click macos/setup.command once, then a launcher (it asks for your password).
# Linux:   run linux/setup.sh once, then a launcher (it asks for your password).
```

Before an open-gate run: firmware 2.01, File Format XAVC HS 4K or XAVC S 4K,
24p (NTSC) or 25p with XAVC S 4K (PAL), full frame, not S&Q, cold boot, switch
on **stills**, USB Connection Mode: Mass Storage. After a cold boot, do not power
the camera off between steps; re-select Mass Storage when it returns.

### Open-gate RAM kit

```sh
windows/open_gate_4k.cmd       # or open_gate_5.7k.cmd; putback variants exist
macos/open_gate_4k.command
linux/open_gate_4k.sh
```

Options: `--ntsc`, `--pal`, `--no-cycle`, `--no-lcd32`, `--rate100`, `--no-meta`,
`--dry-run`, `--selftest`. `--dry-run` and `--selftest` send nothing.

### burst15 experimental trial

```sh
# Read-only first contact: level 34, no write path in the ELF.
linux/burst15_experimental.sh --inspect
macos/burst15_experimental.command --inspect
windows/burst15_experimental.cmd --inspect

# The write: level 34 must pass, then level 32 applies one guarded 64-byte line.
linux/burst15_experimental.sh --apply
# Put back: level 33.
linux/burst15_experimental.sh --undo
```

`--apply` refuses to write unless the level 34 result is exactly
`VERDICT: STOCK` for the pinned address. After the write, take one short Hi+,
electronic-shutter, APS-C, compressed-RAW burst, copy every ARW into one
directory, and run `burst/measure.py` against the 9.994 fps stock baseline.
The measurement tool needs `rawpy` and the `exiftool` binary; use the same
Python environment as the launchers. Then `--undo`. Do not cold boot between
apply and measurement.

The direct script is `burst/apply_burst15.py`; `--dry-run` and `--selftest` send
nothing.

## What this release does not prove

- That the burst15 write lands on a real camera, that the CP accepts it, or that
  it executes the new instruction.
- That a camera produces 15 distinct RAW frames per second, or that the
  compressor, buffer and card keep up if it does.
- That cold-boot recovery of a still-capture change works on a real body.
- That 4K or 5.7K open-gate clips play back in the camera. They are not expected
  to on firmware 2.01; review them on a computer.
- That the inherited Android APK has the desktop cleanup checks. It does not.

## Verify the download

The release assets include `SHA256SUMS`. Verify the archives before running
them:

```sh
sha256sum -c SHA256SUMS
```

Most offline checks run from the source archive:

```sh
python3 -B release/build_release.py --check
```

Use a Python with `rawpy`, `capstone`, `pyelftools` and `unicorn` for the full
suite (the burst tests and the emulator need them), plus `gcc` for the helper
host tests. The pinned-image verifier and the image-dependent tests need
`cpapp-b.bin` from the private research checkout; that Sony firmware is not in
this archive and is not redistributed, so those checks skip without it. The
release build used the complete set, with zero skips; `--build` refuses to write
archives when a gate was skipped. The exact pinned toolchain for rebuilding the
libraries is Zig 0.13.0 (`ziglang==0.13.0.post1`, clang/LLD 18.1.6); any other
version changes the pinned bytes and the runner refuses.

## License and provenance

GPL-3.0; see `LICENSE`. Afterimage is not affiliated with Sony. It builds on
Arcane Lantern's open-gate work, the Linux port, and the `sony-pmca-re` code
vendored under `windows/tools/third_party/` (see its `LICENSE.txt` and
`PINNED.json`). The 15 fps patch and its delivery levels are Afterimage work;
the limit statements above are part of the record, not boilerplate.
