"""The emulator-verified scheduler-rate patch site for the A7C II 2.01 still burst.

Scope
-----
This module describes exactly one two-byte change in the capture processor's
interval selector. On the stock image the selector loads a per-request fps
byte and computes ``1000 / fps``. A zero byte skips the division and keeps the
period that was preloaded before the site: 100 ms for electronic Hi+ on the
path the audit fixture exercises. (The site's other entry path preloads 0, so
a zero byte there leaves 0 rather than 100.) Replacing the load with
``movs r1, #15`` makes the division yield 66 ms on both entry paths whenever
the Hi+ drive branch is taken.

What the evidence supports
--------------------------
In the research harness, against the pinned stock image, the patch changes
the Hi+ nominal period from 100 ms to 66 ms and leaves the other drive
branches at 100 ms. Run ``burst/verify_unlock.py`` to reproduce that.

What it does not support
------------------------
* It is not a physical 15 fps unlock. It changes the nominal request only.
  The same audit still reports 77 ms at 20 ms of elapsed work and 107 ms at
  50 ms, the APS-C readout term is 47.699 ms, and full-frame readout is
  70.828 ms (already above 66 ms). Compressor, buffer and card throughput are
  unmeasured.
* It is not deployable with the movie kit's write libraries. Those target
  data records, CP RAM words and the AV image; the CP site generator rejects
  spans below 0xB11000, and this site is CP code at 0x4A0340. Applying it
  needs a new CP code-write level and a hardware trial.
* It has never been run on a camera.

Nothing in this module sends data to, or writes memory on, a camera. It only
verifies and patches an image in memory, for offline analysis.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

BODY = "ILCE-7CM2"
FIRMWARE = "2.01"

# SHA-256 of the pinned stock cpapp-b.bin, the same digest the research audit uses.
CP_SHA256 = "f5a477588698ef965748903b8959a39ce4f59ffd4aee4d4234ef1670f56a1428"

# SHA-256 of that same image with this exact two-byte patch applied.
PATCHED_SHA256 = "c7750b75208412316cb401c95ac198bec8d83452bf44041109ff2c33b4f84a54"

# CP virtual addresses map to file offsets by subtracting the image base.
CP_BASE = 0x108000

# The interval selector's fps load: `ldrb r1, [r1]` -> `movs r1, #15`.
PATCH_VADDR = 0x4A0340
PATCH_OFFSET = PATCH_VADDR - CP_BASE
OLD_BYTES = bytes.fromhex("0978")
NEW_BYTES = bytes.fromhex("0f21")
OLD_INSTRUCTION = "ldrb r1, [r1]"
NEW_INSTRUCTION = "movs r1, #15"

STOCK_NOMINAL_MS = 100
TARGET_FPS = 15
TARGET_NOMINAL_MS = 1000 // TARGET_FPS  # 66

# Drive selectors that reach the fps branch. 2 is the stock electronic Hi+ path.
FPS_BRANCH_DRIVES = (2, 4)
UNAFFECTED_DRIVES = (0, 1)

# Readout terms from the research audit, for the caveats above.
READOUT_APS_C_MS = 47.69921875
READOUT_FULL_FRAME_MS = 70.828125


class StockImageError(ValueError):
    """The supplied image is not the pinned ILCE-7CM2 2.01 capture processor."""


def verify_stock(image: bytes) -> None:
    """Accept only the exact pinned stock image with the expected bytes at the site."""
    if len(image) < PATCH_OFFSET + len(OLD_BYTES):
        raise StockImageError("image is shorter than the patch site")
    digest = hashlib.sha256(image).hexdigest()
    if digest != CP_SHA256:
        raise StockImageError(f"image SHA-256 is {digest}, expected {CP_SHA256}")
    found = image[PATCH_OFFSET:PATCH_OFFSET + len(OLD_BYTES)]
    if found != OLD_BYTES:
        raise StockImageError(
            f"patch site holds {found.hex()}, expected {OLD_BYTES.hex()}")


def verify_patched(image: bytes) -> None:
    """Accept only the pinned image with this exact patch applied."""
    if len(image) < PATCH_OFFSET + len(NEW_BYTES):
        raise StockImageError("image is shorter than the patch site")
    digest = hashlib.sha256(image).hexdigest()
    if digest != PATCHED_SHA256:
        raise StockImageError(
            f"image SHA-256 is {digest}, expected the patched image {PATCHED_SHA256}")
    found = image[PATCH_OFFSET:PATCH_OFFSET + len(NEW_BYTES)]
    if found != NEW_BYTES:
        raise StockImageError(
            f"patch site holds {found.hex()}, expected {NEW_BYTES.hex()}")


def patch_image(image: bytes) -> bytes:
    """Return a copy of the pinned stock image with the two-byte patch applied.

    Fails closed: anything other than the exact stock image raises
    ``StockImageError`` and no bytes are returned.
    """
    verify_stock(image)
    out = bytearray(image)
    out[PATCH_OFFSET:PATCH_OFFSET + len(NEW_BYTES)] = NEW_BYTES
    assert sum(a != b for a, b in zip(image, out)) == len(NEW_BYTES)
    return bytes(out)


def describe() -> str:
    return "\n".join([
        f"{BODY} firmware {FIRMWARE}, capture processor cpapp-b.bin",
        f"  SHA-256      {CP_SHA256}",
        f"  patch        {PATCH_VADDR:#x} (file {PATCH_OFFSET:#x}): "
        f"{OLD_BYTES.hex()} -> {NEW_BYTES.hex()}",
        f"  meaning      {OLD_INSTRUCTION}  ->  {NEW_INSTRUCTION}",
        f"  effect       Hi+ nominal request {STOCK_NOMINAL_MS} ms -> {TARGET_NOMINAL_MS} ms "
        f"({TARGET_FPS} fps request)",
        f"  drive        branches {FPS_BRANCH_DRIVES} change; {UNAFFECTED_DRIVES} do not",
        f"  readout      APS-C {READOUT_APS_C_MS:.3f} ms, full frame "
        f"{READOUT_FULL_FRAME_MS:.3f} ms",
        "  status       emulator-verified request only; no camera has run it",
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--describe", action="store_true", help="print the patch definition")
    parser.add_argument("--verify", type=Path, metavar="CPAPP_B",
                        help="check a local cpapp-b.bin is the pinned stock image")
    args = parser.parse_args()
    if not args.describe and not args.verify:
        parser.error("choose --describe or --verify")
    if args.describe:
        print(describe())
    if args.verify:
        try:
            verify_stock(args.verify.read_bytes())
        except (OSError, StockImageError) as exc:
            print(f"not the pinned stock image: {exc}")
            return 1
        print(f"{args.verify} is the pinned stock image and holds the expected site bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
