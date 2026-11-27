from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from measure import BODY_ID, MODE, SEQUENCE, TIME, measure, summarize  # noqa: E402
from mode import BURST15_MODE, requested_fps  # noqa: E402


def record(index, timestamp):
    return {**MODE, "SourceFile": f"{index}.ARW", BODY_ID: "test body", SEQUENCE: index,
            TIME: f"2026:01:01 00:00:{timestamp}+00:00"}


class BurstTests(unittest.TestCase):
    def test_request_is_opt_in_and_scoped_to_one_capture(self):
        self.assertIsNone(requested_fps(BURST15_MODE))
        self.assertEqual(requested_fps(BURST15_MODE, burst15=True), 15)
        for field, value in {"body": "another body", "firmware": "2.00", "shooting_mode": "movie",
                             "shutter": "mechanical", "drive": "Hi", "crop": "full frame",
                             "file_format": "RAW+JPEG"}.items():
            with self.subTest(field=field):
                self.assertIsNone(requested_fps(replace(BURST15_MODE, **{field: value}), burst15=True))
        self.assertIsNone(requested_fps(BURST15_MODE))

    def test_cadence_uses_ordered_intervals(self):
        for times, expected in [(("00.900", "01.000", "01.100", "01.200"), 10),
                                (("00.950", "01.017", "01.083", "01.150"), 15)]:
            rows = [record(i + 1, t) for i, t in enumerate(times)]
            result = summarize(rows[::-1])
            self.assertAlmostEqual(result["exif_fps"], expected)
            self.assertEqual(result["frames"], 4)

    def test_incomplete_mixed_and_low_precision_sequences(self):
        first = record(1, "00.000")
        for changes in ({SEQUENCE: 1}, {SEQUENCE: 3}, {TIME: first[TIME]},
                        {TIME: "2026:01:01 00:00:01"}, {BODY_ID: "other body"},
                        {"IFD0:Software": "ILCE-7CM2 v1.00"}, {"Sony:SequenceNumber": "Single"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                summarize([first, {**record(2, "00.100"), **changes}])

    def test_linked_selection_requires_distinct_decoded_pixels(self):
        import numpy as np
        from types import SimpleNamespace
        from contextlib import nullcontext

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            selection = root / "selection"
            selection.mkdir()
            records = [record(1, "00.000"), record(2, "00.100")]
            for row in records:
                path = root / row["SourceFile"]
                path.write_bytes(path.name.encode())
                link = selection / path.name
                link.symlink_to(path)
                row.update({"SourceFile": str(link), "Sony:Quality": "M-size RAW", "Sony:Quality2": "RAW"})
            with patch("measure.subprocess.check_output", return_value=json.dumps(records)), patch("rawpy.imread") as read:
                def frame(value):
                    return nullcontext(SimpleNamespace(raw_image_visible=np.array([[value]], dtype=np.uint16)))

                read.side_effect = [frame(1), frame(2)]
                report = measure(selection, "exiftool")
                self.assertEqual(report["exif_fps"], 10)
                self.assertEqual(report["file_quality"], "RAW")
                read.side_effect = [frame(1), frame(1)]
                with self.assertRaisesRegex(ValueError, "repeated decoded"):
                    measure(selection, "exiftool")


if __name__ == "__main__":
    unittest.main()
