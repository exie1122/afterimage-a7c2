# 15 fps still-image burst prototype

The candidate targets A7C II firmware 2.01, electronic shutter, Hi+, APS-C, and compressed RAW only. The selector defaults to the stock drive rate and evaluates each request independently. The desktop experiment uses the prepared firmware research checkout for its original stock scheduler and settings. The open-gate launchers have no still-capture backend.

## Run the scheduler on the host

From the Afterimage checkout, using the trusted sibling research checkout and its Python environment:

```sh
../sony-a7cii-research-15fps-audit/.venv/bin/python -B burst/replay.py ../sony-a7cii-research-15fps-audit
```

With 5 ms of simulated elapsed work, the scheduler gives the candidate a 66 ms interval and stock a 100 ms interval. At 20 ms of elapsed work the candidate interval rises to 76.199 ms. At 50 ms both return 106.199 ms. These are timer decisions under supplied inputs. The separate request-lifetime replay checks that refreshing the copied request restores the stock nominal interval.

## Measure files from a stock camera

Use a directory containing original ARWs from one continuous burst. A baseline can come from an entirely stock body. Use Hi+, electronic shutter, APS-C, and compressed RAW only to match the candidate. Keep fixed-focus and AF-C bursts in separate directories. This command needs Python, rawpy, and ExifTool. The local research Python already includes rawpy.

```sh
python3 burst/measure.py /path/to/one-burst
```

The tool checks body model, firmware, crop and RAW format, checks consecutive frame numbers and millisecond EXIF capture times, and decodes every RAW to reject repeated pixel buffers. It reports the frame count, measured span, interval range, and metadata-reported focus, shutter and quality. An unreported mode needs separate confirmation. It reads files locally and does not include body serial numbers in the report.

Capture cadence is the number of intervals divided by the time between the first and last frame. This describes the supplied part of the burst. EXIF does not timestamp compressor completion or the card write. A stock sample can establish a baseline. Demonstrating the increase needs distinct target-rate exposures and completed files, with AF-C assessed separately. An existing synchronized exposure, compressor and writer trace would let us identify the bottleneck.
