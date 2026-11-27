# Delivering the burst15 code patch: levels 32 and 33

This is the write path for the emulator-verified two-byte change at CP virtual
`0x4a0340` (`ldrb r1, [r1]` → `movs r1, #15`). Both libraries are built and
pinned, and run in the emulator; it stops at the hardware trial. The design
record stays `"deployable": false`, and `open_gate_apply_c2.py` does not include
it.

## What was added

| File | What it does |
| --- | --- |
| `helper_c2/gen_code_write.py` | Standalone generator: checks the pinned image, the site and its 64-byte line, then writes `helper/expected_code_burst15_c2_v1.h`. It needs only Python and the image; unlike `gen_c2_write.py` it does not read `work/` or `build/parse_dmmcfg`. |
| `helper/expected_code_burst15_c2_v1.h` | Generated. One site (`0x4a0340`, 2 bytes, offset 0 of its line), the whole 64-byte stock line as the guard, the stock and patched image digests. |
| `helper_c2/code_write_core.h` | The guarded line read/modify/write algorithm, freestanding (no libc, no imports). One source of truth for the helper and the host test. |
| `helper_c2/test_code_write_core.c` | Host test of that algorithm against the pinned line: apply, apply again, undo, guard drift, foreign bytes, read/write failures, a lost write, a malformed table, two sites, rollback. |
| `helper/readcheck.c` | Levels 32 (apply) and 33 (put back). The only transfer call sites are the two noinline callbacks; the report reuses the level 16/17 sentences the runner already parses. |
| `helper_c2/build_c2_write.sh` | Builds `libJit_c2_level{32,33}_burst15_c2_v1.so` from the same toolchain as the other levels. |
| `helper_c2/emu_c2_write.py` | Level 32/33 cases. They stay inert here because the full emulator needs `helper/emu_built.py` and `build/parse_dmmcfg.py`, which the public kit does not ship. |
| `helper_c2/emu_code_write.py` | A focused Unicorn harness for levels 32/33, because `emu_c2_write.py` needs `helper/emu_built.py` and `build/parse_dmmcfg.py`, which the public kit does not ship. Five scenarios against the real built libraries. |
| `helper_c2/libJit_c2_level{32,33}_burst15_c2_v1.so` | The built libraries, pinned. Zig 0.13.0 (clang 18.1.6), the same toolchain that reproduces every other pin. |
| `c2_level_run.py` | Pins for both levels, so `--level 32/33 --design burst15_c2_v1` is accepted and the SHA-256 is checked before anything is sent. |
| `ct6_level1_run.py` | `--level 32/33` and a `level3233` result parser and report. |
| `burst/test_delivery.py` | Offline checks that the design, the header and the pinned image agree, plus a Python model of the same algorithm. |

## What the algorithm guarantees

- **Fail closed.** Every byte of the 64-byte line outside the site must equal the
  pinned stock line before anything is written, and the line is re-read
  immediately before the write. Any drift, read failure, unexpected site bytes,
  or malformed table refuses with no transfer. The re-read narrows but cannot
  close the window between the guard read and the write; the line is static code,
  so a concurrent change by the CP is not expected, but the sequence is not
  atomic.
- **Only the site changes.** The transfer is always one whole 64-byte line; the
  core replaces only the site's two bytes.
- **Read-back.** After each write the line is read back and the site must hold
  the wanted bytes; pass 3 reads every site once more.
- **Rollback.** If a later step fails, every site this run wrote is put back and
  read back. A failed write that never landed needs no undo. If an undo cannot
  be verified, the helper prints `UNDO INCOMPLETE` and says to cold boot.
- **Idempotent.** Applying again, or undoing a stock camera, reports
  `NOTHING TO DO` and writes nothing.

## Built and emulated (2026-11-26)

The two libraries were built from `build_c2_write.sh` and run in Unicorn.

- **Toolchain.** `ziglang==0.13.0.post1` (clang/LLD 18.1.6), linking the A7C II
  2.01 `libsencore.so` extracted from the `nflasha15` partition. The same
  command reproduces **all 28 existing pins byte for byte**, so the build
  environment matches the one that produced the rest of the kit.
- **Hashes.** Level 32
  `b007c5a4d3a6fa6464af5ba0a64698a51e7a161d65602819b042d3bca96a808c` (19464
  bytes), level 33
  `d3e78ea79bd62268e15f48f844856eaf8787f107de85735a02ddc812ec15cf5b` (19720
  bytes). Both are pinned in `c2_level_run.py`.
- **Imports.** Only `sen_dma_transfer`, `dmm_alloc`, `dmm_free`, the same three
  the other levels import.
- **Emulator.** `helper_c2/emu_code_write.py` passes all six scenarios against
  these files: put-back on a stock line reads and guards but writes nothing;
  apply reads before writing and changes only the two site bytes; a second apply
  writes nothing (`NOTHING TO DO`); put-back of a patched line restores it byte
  for byte; a drifted guard byte refuses every write; a write that lands but
  reports failure is rolled back to stock.

This proves the built ARM code does what the design says against a model
camera. It does **not** prove the CP accepts the write or executes the new
instruction.

## Offline checks (run here)

```sh
# the portable core, against fake memory
cd windows/tools/camera_tests/CT6_memory_read_check/helper_c2
gcc -O2 -Wall -Wextra -Werror -I. -I../helper test_code_write_core.c -o /tmp/t && /tmp/t

# the design, the header and the pinned image
python3 -B burst/test_delivery.py

# the existing patch definition and pinned-image tests
python3 -B -m unittest discover -s burst -v

# the built libraries, against a model camera (needs unicorn and pyelftools)
cd windows/tools/camera_tests/CT6_memory_read_check/helper_c2
python -B emu_code_write.py libJit_c2_level32_burst15_c2_v1.so libJit_c2_level33_burst15_c2_v1.so
```

The helper source is also syntax-checked for both levels without a cross
toolchain:

```sh
cd windows/tools/camera_tests/CT6_memory_read_check/helper
gcc -fsyntax-only -std=gnu11 -ffreestanding -Wall -Wextra -Werror \
    -DLEVEL=32 '-DCODE_H="expected_code_burst15_c2_v1.h"' -I. -I../helper_c2 readcheck.c
```

## What still has to happen

Only the hardware trial. The build, the emulator run and the pins are done; a
rebuild on another machine must use `ziglang==0.13.0.post1` to reproduce the
pinned bytes (any other version changes them and the runner refuses, which is
intended).

1. The read-only first contact: level 33 on the stock camera (reads, no write).
2. The write-observe-restore probe below, on the camera.
3. Then the trial below: level 32, one measured burst, level 33.

## The first hardware probe: write, observe, restore

Before any write, there is a read-only first contact. On a stock camera, level
33 (put back) finds every site already at its target, so it reads the line,
checks the guards, and reports `NOTHING TO DO` with **zero CP writes**. The
emulator harness runs exactly this as its first scenario against the built
library: 2 reads, 0 `sen_dma_transfer` writes, no pass 2, no undo, line
unchanged. (`dmm_alloc`/`dmm_free` are opaque imports and are not modeled; they
are the same allocator the kit's established read-only levels use.) If it prints
`checks passed` and `NOTHING TO DO`, the CP line is reachable through the helper
and matches the pinned stock image, and nothing was written. If it refuses, the
address, the image, or the CP read path is wrong; stop.

Then the write-observe-restore probe, on stills, idle, not bursting. A no-op
probe (write the stock bytes, read the stock bytes back) cannot tell a landed
write from a silently dropped or write-protected one, because the read-back is
the value that was written, so use this instead:

1. Read the line; check it against the pinned stock line.
2. Write the line with the site set to the **new** bytes; read back and report
   whether the new bytes are observed.
3. Immediately write the stock line back; read back and confirm stock.

This always returns the camera to stock, and it does detect write protection or
a dropped write. It still cannot prove that the CP *executes* the new
instruction. Levels 32 and 33 do the guarded version of steps 1–3 as a real
apply and undo.

## The trial, after the probe

1. Level 32 apply (`--level 32 --design burst15_c2_v1`) on the pinned library,
   from a body that has rested and is not warm from earlier use (see below).
2. One Hi+, electronic, APS-C, compressed-RAW burst, measured with
   `burst/measure.py` against the 9.994 fps stock baseline.
3. Level 33 undo, or a cold boot. **Do not cold-boot between apply and
   measurement:** the patch is volatile and a cold boot reloads the unpatched
   image. If the camera powers off for any reason, treat the run as void and
   start again from a cool body.

## Heat, and what a shutdown does to the patch

A community report from the official ArcaneLantern Discord (November 2026,
unverified by us) measured an A7C II running open-gate **5.7K at 300 Mbps**:
43 minutes before a thermal power-off at 31 °C ambient with a rear fan at full
speed, then 32, 27 and 18 minutes on successive runs with only 5-minute breaks.
It recorded 99.02 GB with no dropped frames, even into the thermal cutoff.

Two things follow, and one does not:

- **That is sustained 5.7K video, not our trial.** An hour of 300 Mbps encoding
  is a far heavier and longer load than one short APS-C still burst. It does not
  predict the still-burst result in either direction.
- **Five minutes is not a cooldown after sustained load.** The 43 → 32 → 27 → 18
  derating shows the body carries heat between runs. Start the trial from a body
  that has rested, not one that just recorded.
- **A thermal power-off is a cold boot, and the patch is volatile.** A shutdown
  mid-trial silently reloads the stock image, so the camera would go back to
  9.994 fps with no error. Any power-off means: let it cool, re-apply, and start
  the measurement again. Never compare a "patched" run that may have shut down.

For the trial: set Auto Power OFF Temp to **High** if the menu offers it, keep
the burst short, undo afterwards, and stop at the first overheat warning rather
than letting it cut off.

## Unknowns, stated as unknowns

- **CP code write protection.** Whether the coprocessor accepts a line write to
  its own code memory is unproven. The write-observe-restore probe tests it.
- **CP instruction-cache coherence.** Levels 29/30 maintain the *main
  processor's* caches (`dc cvau`, `ic ivau`). The CP is a separate Thumb core
  reached through `sen_dma_transfer`; those instructions do nothing for it.
  Whether the CP refetches the changed halfword is unknown.
- **When the change takes effect.** The selector runs only when the Hi+ branch
  is taken. A later burst or a mode re-entry is the earliest plausible point.
- **Physical cadence.** The readout terms and the replay limits in
  `burst/BURST15_PATCH.md` still stand; a nominal 66 ms request is not 15 fps.
- **Cold-boot recovery of a still-capture change** on a real body is untested.
- **Heat under sustained stills.** No measurement of the body's temperature or
  runtime at 15 fps stills exists. The Discord figures are for 5.7K video; they
  bound nothing here.

Nothing in this directory writes to a camera. The design is not deployable
until the trial above produces measured evidence.
