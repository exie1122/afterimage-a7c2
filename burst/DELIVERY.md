# Delivering the burst15 code patch: levels 32 and 33

This is the write path for the emulator-verified two-byte change at CP virtual
`0x4a0340` (`ldrb r1, [r1]` → `movs r1, #15`). It stops at the cross-build and
the hardware trial. The design record stays `"deployable": false`, and
`open_gate_apply_c2.py` does not include it.

## What was added

| File | What it does |
| --- | --- |
| `helper_c2/gen_code_write.py` | Standalone generator: checks the pinned image, the site and its 64-byte line, then writes `helper/expected_code_burst15_c2_v1.h`. It needs only Python and the image; unlike `gen_c2_write.py` it does not read `work/` or `build/parse_dmmcfg`. |
| `helper/expected_code_burst15_c2_v1.h` | Generated. One site (`0x4a0340`, 2 bytes, offset 0 of its line), the whole 64-byte stock line as the guard, the stock and patched image digests. |
| `helper_c2/code_write_core.h` | The guarded line read/modify/write algorithm, freestanding (no libc, no imports). One source of truth for the helper and the host test. |
| `helper_c2/test_code_write_core.c` | Host test of that algorithm against the pinned line: apply, apply again, undo, guard drift, foreign bytes, read/write failures, a lost write, a malformed table, two sites, rollback. |
| `helper/readcheck.c` | Levels 32 (apply) and 33 (put back). The only transfer call sites are the two noinline callbacks; the report reuses the level 16/17 sentences the runner already parses. |
| `helper_c2/build_c2_write.sh` | Builds `libJit_c2_level{32,33}_burst15_c2_v1.so` from the same toolchain as the other levels. |
| `helper_c2/emu_c2_write.py` | Level 32/33 cases, inert until the libraries exist. |
| `c2_level_run.py` | A `TODO(32/33)` note. No pin is added until a real build prints its SHA-256. |
| `ct6_level1_run.py` | `--level 32/33` and a `level3233` result parser and report. |
| `burst/test_delivery.py` | Offline checks that the design, the header and the pinned image agree, plus a Python model of the same algorithm. |

## What the algorithm guarantees

- **Fail closed.** Every byte of the 64-byte line outside the site must equal the
  pinned stock line before anything is written, and the line is re-read
  immediately before the write. Any drift, read failure, unexpected site bytes,
  or malformed table refuses with no transfer.
- **Only the site changes.** The transfer is always one whole 64-byte line; the
  core replaces only the site's two bytes.
- **Read-back.** After each write the line is read back and the site must hold
  the wanted bytes; pass 3 reads every site once more.
- **Rollback.** If a later step fails, every site this run wrote is put back and
  read back. A failed write that never landed needs no undo. If an undo cannot
  be verified, the helper prints `UNDO INCOMPLETE` and says to cold boot.
- **Idempotent.** Applying again, or undoing a stock camera, reports
  `NOTHING TO DO` and writes nothing.

## Offline checks (run here)

```sh
# the portable core, against fake memory
cd windows/tools/camera_tests/CT6_memory_read_check/helper_c2
gcc -O2 -Wall -Wextra -Werror -I. -I../helper test_code_write_core.c -o /tmp/t && /tmp/t

# the design, the header and the pinned image
python3 -B burst/test_delivery.py

# the existing patch definition and pinned-image tests
python3 -B -m unittest discover -s burst -v
```

The helper source is also syntax-checked for both levels without a cross
toolchain:

```sh
cd windows/tools/camera_tests/CT6_memory_read_check/helper
gcc -fsyntax-only -std=gnu11 -ffreestanding -Wall -Wextra -Werror \
    -DLEVEL=32 '-DCODE_H="expected_code_burst15_c2_v1.h"' -I. -I../helper_c2 readcheck.c
```

## What still has to happen on the build machine

1. `python3 -B helper_c2/gen_c2_write.py` and `helper_c2/gen_code_write.py` with
   the extracted firmware present, to regenerate all headers from the same tree.
2. `helper_c2/build_c2_write.sh`. It needs `work/venv_zig`, `work/extracted/...`
   and `libsencore.so`; this checkout has none of them.
3. `helper_c2/emu_c2_write.py` (the level 32/33 block runs only when the two
   libraries exist).
4. Add both `(level, design) -> SHA-256` pairs to `c2_level_run.py` `PINS`.
   Until then the runner refuses the design, which is intended.

No library SHA-256 is produced or guessed here.

## The first hardware probe: write, observe, restore

A no-op probe (write the stock bytes, read the stock bytes back) cannot tell a
landed write from a silently dropped or write-protected one, because the
read-back is the value that was written. Use a write-observe-restore probe
instead, on stills, idle, not bursting:

1. Read the line; check it against the pinned stock line.
2. Write the line with the site set to the **new** bytes; read back and report
   whether the new bytes are observed.
3. Immediately write the stock line back; read back and confirm stock.

This always returns the camera to stock, and it does detect write protection or
a dropped write. It still cannot prove that the CP *executes* the new
instruction. Levels 32 and 33 do the guarded version of steps 1–3 as a real
apply and undo.

## The trial, after the probe

1. Level 32 apply (`--level 32 --design burst15_c2_v1`) on the pinned library.
2. One Hi+, electronic, APS-C, compressed-RAW burst, measured with
   `burst/measure.py` against the 9.994 fps stock baseline.
3. Level 33 undo, or a cold boot. **Do not cold-boot between apply and
   measurement:** the patch is volatile and a cold boot reloads the unpatched
   image.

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

Nothing in this directory writes to a camera. The design is not deployable
until the trial above produces measured evidence.
