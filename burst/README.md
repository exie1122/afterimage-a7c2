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

## Repeating the baseline and evaluating a future capture

1. On a stock A7C II already running firmware 2.01, use the settings above and take one fixed-focus burst lasting about two seconds. Copy every original ARW from that burst into its own directory. Record the drive mode, shutter mode and card model alongside the files so the run can be compared later. This uses the regular camera controls and requires no Afterimage installation.
2. Run `measure.py` on that directory. Keep the frame count, capture span, average fps and minimum, median and maximum frame gaps. A long gap can be hidden by the average. Repeat with AF-C in a separate directory to measure its effect independently.
3. Use the stock results as the reference for any future target-rate capture. Evidence for a 15 fps burst would require a timed sequence of distinct exposures with decodable, consecutive RAW files at roughly 66.7 ms per frame over the reported span. To establish where the capture pipeline runs out of time, the missing evidence is a synchronized trace covering exposure, compressor completion and the writer releasing each frame buffer.
