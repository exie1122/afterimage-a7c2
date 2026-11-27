# Burst 15: change record

This file records the work done on the 15 fps still-burst request for the
Sony A7C II (ILCE-7CM2, firmware 2.01). It is a summary of commit `527ac00`
on branch `research/burst15`, plus the limits of what that commit proves.

## In one paragraph

The camera's capture processor decides the burst interval in an interval
selector at CP virtual address `0x4a0340`. On the stock image the instruction
there is `ldrb r1, [r1]`, which loads a per-request fps byte; a zero byte falls
through to 100 ms, which is the stock electronic Hi+ period. The selector then
computes `1000 / fps`. Replacing the load with `movs r1, #15` makes the same
arithmetic request 66 ms whenever the Hi+ drive branch is taken. This was
verified in the research harness against the pinned stock image. It has not
been run on a camera, and it does not by itself prove that the camera can
produce 15 distinct RAW frames per second.

## The patch

| Field | Value |
| --- | --- |
| Body / firmware | ILCE-7CM2 / 2.01 |
| Image | `cpapp-b.bin` |
| Image SHA-256 | `f5a477588698ef965748903b8959a39ce4f59ffd4aee4d4234ef1670f56a1428` |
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
bytes. Result against the pinned image:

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
  above 66 ms, so the same patch cannot produce 15 fps full frame.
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

## Files added or changed

| File | Change |
| --- | --- |
| `burst/unlock.py` | New. Patch definition, fail-closed stock-image checker, `describe()` and `--verify` CLI. |
| `burst/verify_unlock.py` | New. Reproduces the patch in the research harness; measures nominal period only. |
| `burst/test_unlock.py` | New. 5 tests: site arithmetic, description, exact two-byte change, fail-closed rejection of patched/tampered/truncated images. |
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

At commit `527ac00` the full suite reports 9 tests passing.

## Next step

A hardware trial on one body, measured with `burst/measure.py` against the
9.994 fps stock baseline. Before that, the patch needs a CP code-write level,
which the current movie kit cannot provide. Both require the camera and the
build tree, so the work stops at the hardware boundary.
