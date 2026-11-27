"""Prove the scheduler-rate patch in the research harness, against the pinned stock image.

    ../sony-a7cii-research-15fps-audit/.venv/bin/python -B burst/verify_unlock.py \
        ../sony-a7cii-research-15fps-audit

Loads the pinned ILCE-7CM2 2.01 cpapp-b.bin, patches two bytes in memory, and
reads the nominal period that the firmware's own interval selector stores for
each drive selector. Nothing is sent to a camera. This measures the scheduler
request only; it is not a cadence test.
"""
import argparse
from pathlib import Path
import sys

import unlock


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("research", type=Path,
                        help="trusted local A7C II research checkout with prepared 2.01 inputs")
    args = parser.parse_args()
    tools = args.research.resolve() / "tools"
    if not __debug__:
        parser.error("the replay requires Python assertions")
    if not (tools / "audit_15fps.py").is_file():
        parser.error("the research checkout must contain tools/audit_15fps.py")
    sys.path.insert(0, str(tools))
    try:
        import audit_15fps as A
        from capture_trials import profile
        from unicorn import UC_PROT_READ
        from unicorn import arm_const as arm
    except ImportError as exc:
        parser.error(f"use the research checkout's prepared Python environment ({exc})")

    image = A.stock_image()
    unlock.verify_stock(image)
    _, regional_profile = profile(image)
    modified = unlock.patch_image(image)
    changed = [i for i, (before, after) in enumerate(zip(image, modified)) if before != after]
    assert changed == [unlock.PATCH_OFFSET, unlock.PATCH_OFFSET + 1], changed
    assert modified[unlock.PATCH_OFFSET:unlock.PATCH_OFFSET + 2] == unlock.NEW_BYTES

    def nominal(img, *, fps, crop, drive):
        cpu = A.machine(img)
        A.load_modes(cpu, 0)
        cpu.mem_write(A.SHADOW, regional_profile)
        cpu.mem_protect(0x1AC5000, 4096, UC_PROT_READ)
        A.raw_request(cpu, fps)
        for offset, value in ((0x208, 1), (0x210, 1), (0x950, crop),
                              (0x1698, drive), (0x6720, 0), (0xB98, A.PREVIOUS_TICK)):
            A.put(cpu, A.STATE + offset, value)
        A.put(cpu, A.STATE + 0x7100, A.STATE)
        A.arguments(cpu, A.STATE)
        for reg, value in ((arm.UC_ARM_REG_R10, A.STATE), (arm.UC_ARM_REG_R4, A.STATE + 0x7000),
                           (arm.UC_ARM_REG_R8, A.STATE + 0x7100),
                           (arm.UC_ARM_REG_R11, A.STATE + 0x69C)):
            cpu.reg_write(reg, value)
        A.run(cpu, 0x4A9C46, 0x4A8E72)
        mode, = A.words(cpu, A.STATE + 0x694)
        read_q8 = A.half(cpu, A.STATE + 0x800)
        assert (mode, read_q8) == ((0xA030, 12211) if crop else (0xA000, 18132))
        assert A.words(cpu, A.STATE + 0xBB4) == (0,)
        return A.words(cpu, A.STATE + 0x9C0)[0]

    print("ILCE-7CM2 2.01 patch %#x: %s -> %s (%s -> %s)" % (
        unlock.PATCH_VADDR, unlock.OLD_BYTES.hex(), unlock.NEW_BYTES.hex(),
        unlock.OLD_INSTRUCTION, unlock.NEW_INSTRUCTION))
    print("crop drive fps | stock nominal | patched nominal")
    rows = []
    for crop in (1, 0):
        for drive in unlock.FPS_BRANCH_DRIVES + unlock.UNAFFECTED_DRIVES:
            for fps in (0, 15):
                stock = nominal(image, fps=fps, crop=crop, drive=drive)
                patched = nominal(modified, fps=fps, crop=crop, drive=drive)
                rows.append((crop, drive, fps, stock, patched))
                print(f"{crop:4d} {drive:5d} {fps:3d} | {stock:13d} | {patched:15d}")

    # The claims the pinned image supports.
    for crop in (1, 0):
        for drive in unlock.FPS_BRANCH_DRIVES:
            for fps in (0, 15):
                row = next(r for r in rows if r[:3] == (crop, drive, fps))
                assert row[3] == (unlock.TARGET_NOMINAL_MS if fps else 100), row
                assert row[4] == unlock.TARGET_NOMINAL_MS, row
        for drive in unlock.UNAFFECTED_DRIVES:
            for fps in (0, 15):
                row = next(r for r in rows if r[:3] == (crop, drive, fps))
                assert row[3] == row[4] == 100, row

    # The audit's full timer stage still passes on the patched image. At an
    # fps=15 request its nominal assertion holds, so run it for both crops and
    # compare every stage (timer period, extension, CA report, write set).
    for crop in (1, 0):
        stock_full, stock_writes = A.scheduler(image, regional_profile, crop, 15, 10, 0)
        patched_full, patched_writes = A.scheduler(modified, regional_profile, crop, 15, 10, 0)
        assert stock_full == patched_full, (stock_full, patched_full)
        assert stock_writes == patched_writes
        assert patched_full[0] == unlock.TARGET_NOMINAL_MS
        print(f"crop {crop}: full timer stage identical to stock at fps=15 "
              f"(nominal {patched_full[0]} ms, timer {patched_full[1] / 256:.3f} ms)")
    print()
    print("Verified: Hi+ drive selectors request 66 ms after the patch; "
          "the other drive branches stay at 100 ms.")
    print("Not measured: exposure cadence, compressor completion, buffer lifetime, "
          "card throughput, cold-boot recovery.")


if __name__ == "__main__":
    main()
