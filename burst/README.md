# 15 fps still-image burst prototype

The candidate targets A7C II firmware 2.01, electronic shutter, Hi+, APS-C, and compressed RAW only. The selector defaults to the stock drive rate and evaluates each request independently. The desktop experiment uses the prepared firmware research checkout for its original stock scheduler and settings. The open-gate launchers have no still-capture backend.

## Run the scheduler on the host

From the Afterimage checkout, using the trusted sibling research checkout and its Python environment:

```sh
../sony-a7cii-research-15fps-audit/.venv/bin/python -B burst/replay.py ../sony-a7cii-research-15fps-audit
```

| Simulated elapsed work | Stock interval | Interval with 15 fps requested |
| --- | ---: | ---: |
| 5 ms | 100 ms | 66 ms |
| 20 ms | 100 ms | 76.199 ms |
| 50 ms | 106.199 ms | 106.199 ms |

These timer decisions show where the request can shorten the interval. At 50 ms of simulated work, both requests produce the same interval. In a separate replay, the nominal interval went from 100 to 66 ms for the selected capture and returned to 100 ms when the copied request was refreshed. Physical exposure cadence and RAW write completion remain unmeasured.

The four host tests in `test_burst.py` cover per-request selection, cadence calculations on synthetic 10 and 15 fps sequences, rejection of inconsistent metadata, and duplicate decoded frame detection. Run them from the Afterimage checkout with the prepared research Python environment.

```sh
../sony-a7cii-research-15fps-audit/.venv/bin/python -B -m unittest discover -s burst -v
```

## Measure files from a stock camera

Use a directory containing original ARWs from one continuous burst. A baseline can come from an entirely stock body. Use Hi+, electronic shutter, APS-C, and compressed RAW only to match the candidate. Keep fixed-focus and AF-C bursts in separate directories. This command needs Python, rawpy, and ExifTool. The local research Python already includes rawpy.

```sh
python3 burst/measure.py /path/to/one-burst
```

The tool checks body model, firmware, crop and RAW format, checks consecutive frame numbers and millisecond EXIF capture times, and decodes every RAW to reject repeated pixel buffers. It reports the frame count, measured span, interval range, and metadata-reported focus, shutter and quality. An unreported mode needs separate confirmation. It reads files locally and does not include body serial numbers in the report.

Capture cadence is the number of intervals divided by the time between the first and last frame. This describes the supplied part of the burst. EXIF does not timestamp compressor completion or the card write.

## Measured stock baseline

One A7C II running firmware 2.01 produced 33 consecutive APS-C compressed RAW files in 3.202 seconds from the first exposure timestamp to the last. The decoded pixel buffer was distinct in every file. Both Sony sequence counters ran from 1 to 33. The metadata confirms continuous drive, manual focus, RAW only, and a 1/250 s exposure throughout. The extracted tags did not identify the Hi+ submode or shutter type.

| Observed quantity | Result |
| --- | ---: |
| Average capture cadence (32 intervals) | 9.994 fps |
| Intervals from millisecond EXIF timestamps | 1 × 98 ms, 27 × 100 ms, 4 × 101 ms |
| Total size of the 33 ARWs | 538,718,208 bytes |
| Mean complete ARW size | 16.325 MB |
| Compressed RAW strip per frame | 14,833,152 bytes |

At this mean file size, 15 fps would generate about 245 MB of complete ARW data per second while the burst lasts. A short burst can use the camera buffer. The files establish stock capture cadence over this run and leave compressor timing, buffer reuse, and sustained card throughput unresolved.

## Can a desktop app select 15 fps on firmware 2.01?

Sony lists the A7C II as compatible with its remote SDK and rates its fastest still drive mode, Hi+, at approximately 10 fps. An independent owner also published the USB configuration reported by an ILCE-7CM2 running 2.01. Its still-capture control lists discrete drive modes. Two entries that the owner's software displayed as unknown (`8010` and `8015`) correspond to Hi+ and Mid in libgphoto2's Sony mapping. I found no advertised 15 fps still setting in that report. The report covers one camera configuration, so it cannot rule out an undocumented capability. [Sony specifications](https://helpguide.sony.net/ilc/2360/v1/en/contents/231h_specifications_ilc2360.html) · [Sony Remote SDK](https://support.d-imaging.sony.co.jp/app/sdk/en/) · [Owner's configuration dump](https://github.com/user-attachments/files/31428190/list-all-config.txt) · [libgphoto2 drive-mode mapping](https://github.com/gphoto/libgphoto2/blob/6d5c61ef7687b74fe792e4aeae7fc40f2ad42d88/camlibs/ptp2/config.c#L5405-L5409)

The host replay can request a shorter interval inside the simulated scheduler. Delivering that request on a physical body still requires an on-camera control that accepts it. A faster desktop shutter loop does not establish that control. A documented interface that exposes the target rate on this model, or a manufacturer-provided development build with that capability, would let us proceed to hardware validation.

## The scheduler-rate patch site (emulator-verified, not a hardware unlock)

The research audit left one concrete question open: where the firmware's 100 ms Hi+ period comes from. It comes from the capture processor's interval selector at CP virtual address `0x4a0340`. On the stock image that instruction is `ldrb r1, [r1]`, which loads a per-request fps byte, and the selector computes `1000 / fps`. A zero byte skips the division and keeps the period that was preloaded before the site — 100 ms for electronic Hi+ on the path the audit fixture exercises. (The site's other entry path preloads 0, so a zero byte there leaves 0 rather than 100.) Replacing the load with `movs r1, #15` makes the division request 66 ms on both entry paths whenever the Hi+ drive branch is taken.

`burst/unlock.py` holds the definition and a fail-closed checker: it accepts only the pinned stock image (SHA-256 `f5a4775…`) with `0978` at file offset `0x398340`, changes exactly those two bytes, and accepts the result only under its own pinned digest (`c7750b7…`). `burst/verify_unlock.py` reproduces the effect in the research harness:

```sh
../sony-a7cii-research-15fps-audit/.venv/bin/python -B burst/verify_unlock.py ../sony-a7cii-research-15fps-audit
```

Against the pinned image it reports 100 ms → 66 ms for drive selectors 2 and 4, and 100 ms unchanged for selectors 0 and 1. It also runs the audit's full timer stage at an fps=15 request on the patched image; every assertion passes and the result is identical to stock (timer period, extension, CA report and write set).

**What this is not.** It is not a physical 15 fps unlock and it is not deployable yet.

- It changes the *nominal request* only. The audit's timer replay still returns 77 ms at 20 ms of elapsed work and 107 ms at 50 ms, even with the 66 ms request.
- The APS-C readout term is 47.699 ms, leaving about 19 ms to the ideal 66.67 ms period. Full-frame readout is 70.828 ms, already above 66 ms, so the same patch cannot produce 15 fps full frame; the verifier's full timer stage stores 66.199 ms for APS-C but 89.328 ms for full frame at an fps=15 request.
- Compressor completion, buffer lifetime under backpressure and card throughput are unmeasured. A scheduler request is necessary but not sufficient.
- The movie kit's CP site generator rejects spans below `0xB11000`, and its existing write levels target data records, CP RAM words and the AV image, not CP code. A separate CP code-write level now exists for this site (levels 32/33, plus a read-only inspection build 34 with no write path in the ELF; see `burst/DELIVERY.md`). It is built, pinned and emulated, but it has not run on a camera. The design record at `burst/designs/burst15_c2_v1.json` is marked `"deployable": false` and must not be wired into the open-gate apply pipeline.

The delivery path is in `burst/DELIVERY.md`: a standalone header generator, a freestanding guarded-line core with host tests, the level 32/33/34 helper block, build-script entries, a Python check that the design, header and pinned image agree, an ELF check that the read-only build has no CP write call, and all three libraries built (Zig 0.13.0), pinned and run in a Unicorn harness. It stops at the hardware trial. The trial needs one body, measured with `burst/measure.py` against the 9.994 fps stock baseline.

## The bundled experimental trial (v0.1.0-experimental)

The release includes a separate, manual entry point for the two-byte code change.
It is not part of `open_gate_apply_c2.py` and it does not change the design
record: `burst/designs/burst15_c2_v1.json` stays `"deployable": false` because no
camera has run it.

| Launcher | Script | Steps |
| --- | --- | --- |
| `linux/burst15_experimental.sh` | `burst/apply_burst15.py` | `--inspect`, `--apply`, `--undo`, `--dry-run`, `--selftest` |
| `macos/burst15_experimental.command` | the same | the same |
| `windows/burst15_experimental.cmd` | the same | the same |

`--inspect` runs level 34 and requires exactly `VERDICT: STOCK` for the pinned
address. `--apply` runs level 34 first and refuses to write unless that exact
result passes; it then asks for a separate `APPLY BURST15` confirmation and runs
level 32. `--undo` runs level 33. The session gate rejects a completed session
whose step rolled back, was refused, did not confirm helper removal, or (for
level 34) did not produce the one exact stock verdict. `--dry-run` and
`--selftest` send nothing.

Every live helper is still staged through `/tmp/jiritsu/libJit.so` on
`nflasha6`; a power loss during the create or delete is the one risk the
read-only build cannot remove. The trial is manual for that reason.

## Repeating the baseline and evaluating a future capture

1. On a stock A7C II already running firmware 2.01, use the settings above and take one fixed-focus burst lasting about two seconds. Copy every original ARW from that burst into its own directory. Record the drive mode, shutter mode and card model alongside the files so the run can be compared later. This uses the regular camera controls and requires no Afterimage installation.
2. Run `measure.py` on that directory. Keep the frame count, capture span, average fps and minimum, median and maximum frame gaps. A long gap can be hidden by the average. Repeat with AF-C in a separate directory to measure its effect independently.
3. Use the stock results as the reference for any future target-rate capture. Evidence for a 15 fps burst would require a timed sequence of distinct exposures with decodable, consecutive RAW files at roughly 66.7 ms per frame over the reported span. To establish where the capture pipeline runs out of time, the missing evidence is a synchronized trace covering exposure, compressor completion and the writer releasing each frame buffer.
