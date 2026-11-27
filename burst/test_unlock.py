import hashlib
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import unlock  # noqa: E402


def find_image():
    override = os.environ.get("A7C2_CP_IMAGE")
    if override:
        return Path(override)
    sibling = (Path(__file__).resolve().parents[2] / "sony-a7cii-research-15fps-audit"
               / "artifacts" / "bin" / "cpapp-b.bin")
    return sibling


IMAGE = find_image()
HAVE_IMAGE = IMAGE.is_file()


class DefinitionTests(unittest.TestCase):
    def test_site_arithmetic_and_target(self):
        self.assertEqual(unlock.PATCH_OFFSET, 0x398340)
        self.assertEqual(unlock.PATCH_VADDR - unlock.CP_BASE, unlock.PATCH_OFFSET)
        self.assertEqual(len(unlock.OLD_BYTES), len(unlock.NEW_BYTES))
        self.assertEqual(unlock.TARGET_NOMINAL_MS, 66)
        self.assertEqual(1000 // unlock.TARGET_FPS, unlock.TARGET_NOMINAL_MS)
        self.assertEqual(unlock.STOCK_NOMINAL_MS, 100)

    def test_describe_names_the_site_and_limits(self):
        text = unlock.describe()
        self.assertIn("0x4a0340", text)
        self.assertIn("emulator-verified", text)


@unittest.skipUnless(HAVE_IMAGE, "pinned cpapp-b.bin is not available")
class PinnedImageTests(unittest.TestCase):
    def setUp(self):
        self.image = IMAGE.read_bytes()

    def test_stock_image_is_accepted(self):
        unlock.verify_stock(self.image)
        self.assertEqual(self.image[unlock.PATCH_OFFSET:unlock.PATCH_OFFSET + 2],
                         unlock.OLD_BYTES)

    def test_patch_changes_exactly_two_bytes(self):
        patched = unlock.patch_image(self.image)
        changed = [i for i, (a, b) in enumerate(zip(self.image, patched)) if a != b]
        self.assertEqual(changed, [unlock.PATCH_OFFSET, unlock.PATCH_OFFSET + 1])
        self.assertEqual(patched[unlock.PATCH_OFFSET:unlock.PATCH_OFFSET + 2],
                         unlock.NEW_BYTES)
        self.assertEqual(hashlib.sha256(patched).hexdigest(), unlock.PATCHED_SHA256)
        unlock.verify_patched(patched)

    def test_patch_is_fail_closed(self):
        # A patched image is no longer the stock image.
        patched = unlock.patch_image(self.image)
        with self.assertRaises(unlock.StockImageError):
            unlock.verify_stock(patched)
        # The stock image is not a patched image.
        with self.assertRaises(unlock.StockImageError):
            unlock.verify_patched(self.image)
        # Any other byte change is rejected before patching.
        tampered = bytearray(self.image)
        tampered[0] ^= 0xFF
        with self.assertRaises(unlock.StockImageError):
            unlock.patch_image(bytes(tampered))
        # A truncated image is rejected.
        with self.assertRaises(unlock.StockImageError):
            unlock.patch_image(self.image[:unlock.PATCH_OFFSET])
        # A patched image with any other byte changed is not the pinned patched image.
        tampered_patched = bytearray(patched)
        tampered_patched[-1] ^= 0xFF
        with self.assertRaises(unlock.StockImageError):
            unlock.verify_patched(bytes(tampered_patched))
        # A truncated patched image is rejected.
        with self.assertRaises(unlock.StockImageError):
            unlock.verify_patched(patched[:unlock.PATCH_OFFSET])


if __name__ == "__main__":
    unittest.main()
