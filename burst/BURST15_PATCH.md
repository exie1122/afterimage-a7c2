# Burst 15: change record

This file records the work done on the 15 fps still-burst request for the
Sony A7C II (ILCE-7CM2, firmware 2.01). It describes commits `527ac00` and
`f4adf76` on branch `research/burst15`, the review corrections that followed,
and the limits of what the work proves.

## In one paragraph

The camera's capture processor decides the burst interval in an interval
selector at CP virtual address `0x4a0340`. On the stock image the instruction
there is `ldrb r1, [r1]`, which loads a per-request fps byte, and the selector
computes `1000 / fps`. A zero byte skips the division and keeps the period
that was preloaded before the site: 100 ms for electronic Hi+ on the path the
audit fixture exercises. (The site's other entry path preloads 0, so a zero
byte there leaves 0 rather than 100.) Replacing the load with `movs r1, #15`
makes the division request 66 ms on both entry paths whenever the Hi+ drive
branch is taken. This was verified in the research harness against the pinned
stock image. It has not been run on a camera, and it does not by itself prove
that the camera can produce 15 distinct RAW frames per second.

## The patch

| Field | Value |
| --- | --- |
| Body / firmware | ILCE-7CM2 / 2.01 |
| Image | `cpapp-b.bin` |
| Image SHA-256 | `f5a477588698ef965748903b8959a39ce4f59ffd4aee4d4234ef1670f56a1428` |
| Patched image SHA-256 | `c7750b75208412316cb401c95ac198bec8d83452bf44041109ff2c33b4f84a54` |
| Virtual address | `0x4a0340` |
| File offset | `0x398340` |
| Stock bytes | `0978` (`ldrb r1, [r1]`) |
| Patched bytes | `0f21` (`movs r1, #15`) |
| Drive selectors affected | 2 (stock electronic Hi+) and 4 |
| Drive selectors unchanged | 0 and 1 |
| Nominal request, stock | 100 ms |
| Nominal request, patched | 66 ms |

The selector computes `1000 / 15 = 66` (integer division). The ideal period
for 15 fps is 66.6667 ms; 66 ms is the request, not a measured deadline.

## Evidence

`burst/verify_unlock.py` loads the pinned stock image, patches two bytes in
memory, and reads the nominal period that the firmware's own interval selector
stores. It asserts that the patched image differs from stock in exactly two
bytes, and that the result matches the pinned patched-image digest. It also
runs the audit's full timer stage at an fps=15 request on the patched image;
every assertion passes and the result is identical to stock (timer period,
extension, CA report and write set). Result against the pinned image:

| Crop | Drive | fps input | Stock nominal | Patched nominal |
| ---: | ---: | ---: | ---: | ---: |
| 1 (APS-C) | 2 (Hi+) | 0 | 100 | 66 |
| 1 (APS-C) | 2 (Hi+) | 15 | 66 | 66 |
| 1 (APS-C) | 4 | 0 | 100 | 66 |
| 1 (APS-C) | 4 | 15 | 66 | 66 |
| 1 (APS-C) | 0, 1 | 0 or 15 | 100 | 100 |
| 0 (full frame) | 2, 4 | 0 | 100 | 66 |
| 0 (full frame) | 0, 1 | 0 or 15 | 100 | 100 |

## What this does not establish

- **Physical cadence.** The audit's timer replay still returns 77 ms at 20 ms
  of elapsed work and 107 ms at 50 ms, even with the 66 ms request.
- **Sensor headroom.** The APS-C readout term is 47.699 ms, leaving about
  19 ms to the ideal 66.67 ms period. Full-frame readout is 70.828 ms, already
  above 66 ms, so the same patch cannot produce 15 fps full frame. In the
  verifier's full timer stage at an fps=15 request the stored period is
  66.199 ms for APS-C but 89.328 ms for full frame (10 ms elapsed).
- **Compression, buffering, storage.** Compressor completion, buffer lifetime
  under backpressure, and card throughput are unmeasured.
- **Recovery.** Cold-boot recovery of a still-capture change is unverified.
- **Hardware.** No camera has run this patch.

## Why it is not wired into the open-gate apply pipeline

The movie kit's write levels target data records, CP RAM words, and the AV
image. Its CP site generator rejects spans below `0xB11000`, and this site is
CP code at `0x4a0340`. Applying it would need a new CP code-write level, a
pinned library build, and a hardware trial. The design record
`burst/designs/burst15_c2_v1.json` is marked `"deployable": false` on purpose.

## Independent review

A read-only audit on a separate model checked the address math, the capstone
encodings, harness fidelity, fail-closed behaviour and the limitation write-up
against the pinned image and the research venv. It returned PASS on the six
technical checks and found no material bugs or overclaims in the seventh. Its
four minor corrections were applied in the follow-up commit: the patched image
is now pinned by digest, `describe()` uses an explicit 100 ms constant, the
verifier asserts the mode/readout words, and this record notes the
preloaded-period nuance and the full timer-stage result.

## Files added or changed

| File | Change |
| --- | --- |
| `burst/unlock.py` | New. Patch definition, fail-closed stock-image checker, pinned patched-image checker, `describe()` and `--verify` CLI. |
| `burst/verify_unlock.py` | New. Reproduces the patch in the research harness; measures nominal period and re-runs the full timer stage at fps=15. |
| `burst/test_unlock.py` | New. 5 tests: site arithmetic, description, exact two-byte change, fail-closed rejection of patched/tampered/truncated stock and patched images. |
| `burst/designs/burst15_c2_v1.json` | New. Traceable design record; `"deployable": false` with the blocker stated. |
| `burst/README.md` | Added "The scheduler-rate patch site" section with evidence and limits. |
| `README.md` | Updated the burst paragraph to say the request patch is emulator-verified but not deployable. |

## How to reproduce

Unit tests (stdlib only for the definition tests; the pinned-image tests need
the sibling research checkout):

```sh
python3 -B -m unittest discover -s burst -p 'test_unlock.py' -v
```

Full burst suite with the research environment:

```sh
../sony-a7cii-research-15fps-audit/.venv/bin/python -B -m unittest discover -s burst -v
```

Emulator verification:

```sh
../sony-a7cii-research-15fps-audit/.venv/bin/python -B burst/verify_unlock.py \
    ../sony-a7cii-research-15fps-audit
```

After these corrections the full suite reports 9 tests passing.

## Next step

The CP code-write level now exists: levels 32 (apply) and 33 (put back), plus a
read-only inspection build 34 whose ELF has no write path, a standalone header
generator, a freestanding guarded-line core with host tests, build-script
entries and an offline design/header/image check. See `burst/DELIVERY.md`. All
three are built (Zig 0.13.0, the toolchain that reproduces every other pin),
pinned, and pass the Unicorn harness `helper_c2/emu_code_write.py`; they have not
run on a camera.

The next step is the read-only level 34 first contact, then the
write-observe-restore probe and a hardware trial on one body, measured with
`burst/measure.py` against the 9.994 fps stock baseline. The
v0.1.0-experimental release bundles that sequence as a manual entry point
(`burst/apply_burst15.py` and the `burst15_experimental` launchers); `--apply`
runs the level 34 check first and refuses to write unless it reports
`VERDICT: STOCK`. The design record stays `"deployable": false`, and no
open-gate movie step calls it. Every helper is staged through a file on the
`nflasha6` service partition, so a power loss during that write or delete is the
one risk no read-only build removes; that is a decision for the body's owner.
Both remaining steps require the camera, so the work stops at the hardware
boundary.
