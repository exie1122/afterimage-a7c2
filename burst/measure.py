"""Measure EXIF capture-time spacing for one directory of original A7C II burst files."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import subprocess


MODE = {"IFD0:Model": "ILCE-7CM2", "IFD0:Software": "ILCE-7CM2 v2.01",
        "Sony:APS-CSizeCapture": "On", "SubIFD:DefaultCropSize": "4608 3072",
        "SubIFD:SonyRawFileType": "Sony Compressed RAW"}
TIME = "Composite:SubSecDateTimeOriginal"
SEQUENCE = "Sony:SequenceImageNumber"
FOCUS = "Sony:FocusMode"
SHUTTER = "Sony:ShutterType"
QUALITY = "Sony:Quality"
QUALITY2 = "Sony:Quality2"
BODY_ID = "Sony:InternalSerialNumber"
SEQUENCE_LABEL = "Sony:SequenceNumber"


def capture_time(value):
    # The composite value retains leading zeros in SubSecTimeOriginal.
    if not re.fullmatch(r"\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}\.\d{3,6}([+-]\d{2}:\d{2}|Z)?", str(value)):
        raise ValueError("missing or insufficiently precise EXIF capture time (need milliseconds)")
    return datetime.fromisoformat(value[:10].replace(":", "-") + value[10:].replace("Z", "+00:00"))


def summarize(records):
    frames = []
    for rec in records:
        for tag, wanted in MODE.items():
            if rec.get(tag) != wanted:
                raise ValueError(f"{Path(rec['SourceFile']).name}: {tag} is {rec.get(tag)!r}, expected {wanted!r}")
        ordinal = rec.get(SEQUENCE)
        if rec.get(SEQUENCE_LABEL) == "Single":
            raise ValueError("a file is marked as a single shot")
        if type(ordinal) is not int or ordinal < 1:
            raise ValueError("missing burst sequence number")
        frames.append((ordinal, capture_time(rec.get(TIME))))
    if len(frames) < 2:
        raise ValueError("need at least two frames from one burst")
    for tag in (BODY_ID, FOCUS, SHUTTER, QUALITY, QUALITY2):
        if len({rec.get(tag) for rec in records}) != 1:
            raise ValueError(f"inconsistent {tag} across the burst")
    frames.sort(key=lambda frame: frame[0])
    gaps = []
    for (before, start), (after, end) in zip(frames, frames[1:]):
        if after != before + 1:
            raise ValueError("missing or repeated burst sequence number")
        if start.utcoffset() != end.utcoffset():
            raise ValueError("inconsistent EXIF time zones")
        delta = (end - start).total_seconds()
        if delta <= 0:
            raise ValueError("EXIF capture times must advance in burst order")
        gaps.append(delta)
    span = (frames[-1][1] - frames[0][1]).total_seconds()
    return {"frames": len(frames), "span_s": span, "exif_fps": len(gaps) / span,
            "min_gap_ms": min(gaps) * 1000, "median_gap_ms": median(gaps) * 1000,
            "max_gap_ms": max(gaps) * 1000, "focus_mode": records[0].get(FOCUS) or "unreported",
            "shutter_type": records[0].get(SHUTTER) or "unreported",
            "file_quality": records[0].get(QUALITY2) or records[0].get(QUALITY) or "unreported"}


def measure(directory, exiftool):
    from rawpy import imread

    files = {p for p in directory.resolve().iterdir() if p.is_file() and p.suffix.lower() == ".arw"}
    if not files:
        raise ValueError("no ARW files in the supplied directory")
    tags = [*MODE, TIME, SEQUENCE, SEQUENCE_LABEL, FOCUS, SHUTTER, QUALITY, QUALITY2, BODY_ID]
    cmd = [exiftool, "-j", "-G1", *["-" + tag for tag in tags], "-ext", "ARW", str(directory.resolve())]
    records = json.loads(subprocess.check_output(cmd))
    if len(records) != len(files) or {Path(r["SourceFile"]) for r in records} != files:
        raise ValueError("ExifTool did not return one record for each input")
    report = summarize(records)
    seen = set()
    for path in sorted(files):
        with imread(str(path)) as raw:
            pixels = raw.raw_image_visible
            if pixels is None or pixels.size == 0:
                raise ValueError(f"{path.name}: no decoded RAW pixels")
            digest = hashlib.sha256(pixels.tobytes()).digest()
        if digest in seen:
            raise ValueError(f"{path.name}: repeated decoded RAW pixels")
        seen.add(digest)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="directory containing just one burst")
    parser.add_argument("--exiftool", default="exiftool", help="ExifTool executable")
    args = parser.parse_args()
    try:
        report = measure(args.directory, args.exiftool)
    except (OSError, ValueError, RuntimeError, ImportError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Measurement unavailable: {exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
