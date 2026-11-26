"""Exercise the APS-C compressed-RAW burst candidate on the host."""
import argparse
from pathlib import Path
import sys

from mode import BURST15_MODE, requested_fps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("research", type=Path, help="trusted local A7C II research checkout with prepared 2.01 inputs")
    args = parser.parse_args()
    tools = args.research.resolve() / "tools"
    if not __debug__:
        parser.error("the stock replay requires Python assertions")
    if not (tools / "audit_15fps.py").is_file():
        parser.error("the research checkout must contain tools/audit_15fps.py")
    sys.path.insert(0, str(tools))
    try:
        from audit_15fps import scheduler, stock_image
        from capture_trials import profile
        from raw_ownership import request_lifetime
    except ImportError as exc:
        parser.error(f"use the research checkout's prepared Python environment ({exc})")

    image = stock_image()  # Verifies the official capture-processor image digest.
    _, regional_profile = profile(image)
    print("Simulated APS-C electronic Hi+ compressed RAW, preparation input 0 ms")
    print("Elapsed input (ms) | Stock interval (ms) | 15 fps request interval (ms)")
    for elapsed in (5, 20, 50):
        intervals = []
        for enabled in (False, True):
            requested = requested_fps(BURST15_MODE, burst15=enabled)
            # The existing emulator uses zero for the original stock request.
            values, _ = scheduler(image, regional_profile, crop=1, fps=requested or 0, elapsed=elapsed, prep=0)
            nominal, period_q8, extension_q8, _, _ = values
            assert nominal == (66 if enabled else 100)
            intervals.append((period_q8 + extension_q8) / 256)
        print(f"{elapsed:18d} | {intervals[0]:19.3f} | {intervals[1]:28.3f}")

    print("Request refresh on the simulated processor, with settings pages protected")
    request_lifetime(image)
    print("Exposure cadence, compressor throughput, and card-write completion remain unmeasured.")


if __name__ == "__main__":
    main()
