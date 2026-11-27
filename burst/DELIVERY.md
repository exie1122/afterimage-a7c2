# Delivering the burst15 code patch: levels 32 and 33

This is the write path for the emulator-verified two-byte change at CP virtual
`0x4a0340` (`ldrb r1, [r1]` → `movs r1, #15`). Three builds are pinned and run
in the emulator: level 32 applies, level 33 puts back, and level 34 is a
read-only inspection build with no write path in the binary. It stops at the
hardware trial. The design record stays `"deployable": false`, and
`open_gate_apply_c2.py` does not include it.

## What was added

| File | What it does |
| --- | --- |
| `helper_c2/gen_code_write.py` | Standalone generator: checks the pinned image, the site and its 64-byte line, then writes `helper/expected_code_burst15_c2_v1.h`. It needs only Python and the image; unlike `gen_c2_write.py` it does not read `work/` or `build/parse_dmmcfg`. |
| `helper/expected_code_burst15_c2_v1.h` | Generated. One site (`0x4a0340`, 2 bytes, offset 0 of its line), the whole 64-byte stock line as the guard, the stock and patched image digests. |
| `helper_c2/code_write_core.h` | The guarded line read/modify/write algorithm, freestanding (no libc, no imports). One source of truth for the helper and the host test. `-DCW_READ_ONLY` removes the write callback and `cw_run`/`cw_put` entirely. |
| `helper_c2/test_code_write_core.c` | Host test of that algorithm against the pinned line: apply, apply again, undo, guard drift, foreign bytes, read/write failures, a lost write, a malformed table, two sites, rollback. |
| `helper_c2/test_inspect_core.c` | Host test of the read-only side: stock, changed, drifted, foreign and unreadable lines, and a malformed table. Built with `-DCW_READ_ONLY`. |
| `helper/readcheck.c` | Levels 32 (apply), 33 (put back) and 34 (inspect, no write path). The only transfer call sites are the callbacks; the report reuses the level 16/17 sentences the runner already parses. |
| `helper_c2/build_c2_write.sh` | Builds `libJit_c2_level{32,33,34}_burst15_c2_v1.so` from the same toolchain as the other levels; level 34 gets `-DCW_READ_ONLY`. |
| `helper_c2/check_no_cp_write.py` | Reads the built ELF, maps the PLT entry for `sen_dma_transfer`, and checks the direction loaded into `w0` at every call site. Level 34 must have only `w0=0`; 32/33 must have both 0 and 1. |
| `helper_c2/emu_c2_write.py` | Level 32/33/34 cases. They stay inert here because the full emulator needs `helper/emu_built.py` and `build/parse_dmmcfg.py`, which the public kit does not ship. |
| `helper_c2/emu_code_write.py` | A focused Unicorn harness for these levels, because `emu_c2_write.py` needs the missing files. Runs the real built libraries. |
| `helper_c2/libJit_c2_level{32,33,34}_burst15_c2_v1.so` | The built libraries, pinned. Zig 0.13.0 (clang 18.1.6), the same toolchain that reproduces every other pin. |
| `c2_level_run.py` | Pins for all three, so `--level 32/33/34 --design burst15_c2_v1` is accepted and the SHA-256 is checked before anything is sent. |
| `ct6_level1_run.py` | `--level 32/33/34`, a `level3233` and a `level34` result parser and report. |
| `burst/test_delivery.py` | Offline checks that the design, the header and the pinned image agree, plus a Python model of the same algorithm. |
| `burst/apply_burst15.py` | Manual, experimental trial entry point (level 34 -> 32, or 33), separate from `open_gate_apply_c2.py`. `--apply` runs the read-only level 34 first and refuses to write unless it is exactly `VERDICT: STOCK`. |
| `burst/test_apply_burst15.py` | Offline tests of that session gate: exact stock verdict, rollback, refusal, incomplete undo, helper removal, identity and saved-result hash. |
| `linux/burst15_experimental.sh`, `macos/burst15_experimental.command`, `windows/burst15_experimental.cmd` | Thin launchers for the manual trial; they reuse the same venv and USB takeover as the open-gate launchers. |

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

The three libraries were built from `build_c2_write.sh` and run in Unicorn.

- **Toolchain.** `ziglang==0.13.0.post1` (clang/LLD 18.1.6), linking the A7C II
  2.01 `libsencore.so` extracted from the `nflasha15` partition. The same
  command reproduces **all 28 existing pins byte for byte**, so the build
  environment matches the one that produced the rest of the kit.
- **Hashes.** Level 32
  `9220b58fe40609515b28e64bac72d1126c5c090fa6b780b30d9edd46736e6cf9` (19448
  bytes), level 33
  `04c9f95e8d28ce1133d35e8bcfb5687505dc12eb24b1fec59233abd50d187170` (19720
  bytes), level 34
  `e2d504ad2830d3e8f4319cb99e8583226024fb685a5885241f992c60f2a9c42f` (15272
  bytes). All three are pinned in `c2_level_run.py`.
- **Imports.** Only `sen_dma_transfer`, `dmm_alloc`, `dmm_free`, the same three
  the other levels import.
- **Read-only build.** Level 34 is compiled with `-DCW_READ_ONLY`, so the core it
  links has no write callback and no `cw_run`/`cw_put`. `check_no_cp_write.py`
  reads the ELF, maps the `sen_dma_transfer` PLT entry, requires complete
  disassembly and no indirect branch outside `.plt`, and finds one call site that
  loads `w0=0`; levels 32/33 have two, `w0=0` and `w0=1`. The runner requires
  exactly the expected number of calls.
- **One sample, one verdict.** Level 34 reads the 64-byte line **once**, checks
  the guard and classifies the site from that same buffer, and prints one
  machine-readable `VERDICT: STOCK|CHANGED|OTHER|MIXED|REFUSED` line on every
  path. The runner accepts only `VERDICT: STOCK` for the pinned design and
  address with the guard passed, one stock site, the read-only and release
  markers, a complete file and no `INSPECTION FAILED` line; anything else makes
  the run exit nonzero.
- **Emulator.** `helper_c2/emu_code_write.py` passes against these files. Level
  34 reads once and classifies a stock and a changed line with zero write
  requests (counted at the import, before validation); put-back on a stock line
  writes nothing; apply reads before writing and changes only the two site bytes;
  a second apply writes nothing (`NOTHING TO DO`); put-back of a patched line
  restores it byte for byte; a drifted guard byte refuses every write; a write
  that lands but reports failure is rolled back to stock.

This proves the built ARM code does what the design says against a model
camera. It does **not** prove the CP exposes this address to the DMA engine,
accepts the write, or executes the new instruction.

## Three independent reviews

- **Qwen4 Max** (adversarial, pre-hardware): no blocking issue; found that the
  committed harness had no level-33-on-stock scenario, which is now the harness's
  first case, and suggested the CP-range check now in the emulator.
- **Claude Opus 5.5, first pass** (pre-hardware): do not use level 33 as a
  "read-only" check. It noted that `touched[i]` is set before the write, so an
  inconsistent read can reach the undo path, which for level 33 writes the
  *changed* bytes. It also weighted the service-partition file write more heavily
  than this record did. Level 34 exists because of the first point; the second is
  addressed below and is not fully removable.
- **Claude Opus 5.5, second pass** (pre-hardware): four blocking defects in the
  first level 34, all reproduced offline and all fixed:
  1. the guard read one sample and the classification read another, so two
     different successful reads could report "stock"; level 34 now reads once and
     uses that sample for both (`cw_state_line`);
  2. a refused or unreadable inspection printed no terminal outcome, and the
     runner treated a completed session as success; level 34 now always prints a
     `VERDICT`, and the runner exits nonzero unless it is `STOCK`;
  3. the foreign-site sentence did not match the parser's end-of-line pattern;
     the sentence is clean now and the verdict carries the outcome;
  4. a missing capstone/pyelftools silently skipped the ELF check; set
     `BURST15_STRICT_ELF_CHECK=1` to make that a failure in a release gate.
  It also asked for overflow-safe bounds (`phys > RAM_HI - CP_PAGE`) and a
  write-request counter before validation, both now in the source and harness.

## What none of this makes safe

Every helper, read-only or not, is delivered by writing
`/tmp/jiritsu/libJit.so` to the service partition `nflasha6` (VFAT mounted at
`/tmp/jiritsu`) and deleting it afterwards, because the camera's own file-write
handler `dlopen`s that path. A power loss or USB disconnect during the create or
the delete is not provably recoverable from the host, and this kit has no
documented recovery for an unmountable `nflasha6`. Level 34 removes the CP write
path; it cannot remove this. If the acceptance criterion is "no persistent risk
to this unit", no helper should be run on the camera.

## Offline checks (run here)

```sh
# the portable core, against fake memory
cd windows/tools/camera_tests/CT6_memory_read_check/helper_c2
gcc -O2 -Wall -Wextra -Werror -I. -I../helper test_code_write_core.c -o /tmp/t && /tmp/t
gcc -O2 -Wall -Wextra -Werror -I. -I../helper test_inspect_core.c -o /tmp/ti && /tmp/ti

# the design, the header and the pinned image
python3 -B burst/test_delivery.py

# the existing patch definition and pinned-image tests
python3 -B -m unittest discover -s burst -v

# the built libraries, against a model camera (needs unicorn and pyelftools)
cd windows/tools/camera_tests/CT6_memory_read_check/helper_c2
python -B emu_code_write.py libJit_c2_level32_burst15_c2_v1.so \
    libJit_c2_level33_burst15_c2_v1.so libJit_c2_level34_burst15_c2_v1.so

# the ELF itself: level 34 must have no CP write call (needs capstone and pyelftools).
# The release gate sets BURST15_STRICT_ELF_CHECK=1 so a missing dependency fails instead of skipping.
BURST15_STRICT_ELF_CHECK=1 python3 -B burst/test_delivery.py
python -B check_no_cp_write.py libJit_c2_level34_burst15_c2_v1.so
python -B check_no_cp_write.py --expect write libJit_c2_level32_burst15_c2_v1.so
```

The helper source is also syntax-checked for all three levels without a cross
toolchain:

```sh
cd windows/tools/camera_tests/CT6_memory_read_check/helper
for L in 32 33 34; do
  gcc -fsyntax-only -std=gnu11 -ffreestanding -Wall -Wextra -Werror \
      -DLEVEL=$L '-DCODE_H="expected_code_burst15_c2_v1.h"' -I. -I../helper_c2 readcheck.c
done
```

## What still has to happen

Only the hardware trial. The build, the emulator run and the pins are done; a
rebuild on another machine must use `ziglang==0.13.0.post1` to reproduce the
pinned bytes (any other version changes them and the runner refuses, which is
intended).

1. The read-only first contact: **level 34** on the stock camera.
2. The write-observe-restore probe below, on the camera.
3. Then the trial below: level 32, one measured burst, level 33.

## The first hardware probe: write, observe, restore

Before any write, there is a read-only first contact with **level 34**, not level
33. Level 33 is a put-back build: it still contains a write path, and its undo
can select the *changed* bytes if a read is inconsistent (`code_write_core.h`,
`touched[i] = 1` before the write and `back = direction ? changed : stock` in the
undo). That cannot happen on a stock camera with correct reads, but a read-only
check should not depend on that. Level 34 is compiled with `-DCW_READ_ONLY`: the
core has no write callback and no `cw_run`/`cw_put`, and `check_no_cp_write.py`
confirms from the ELF that its only `sen_dma_transfer` call loads `w0=0`.

On a stock camera level 34 reads the 64-byte line once, checks the guard and the
site from that one sample, and reports
`site 0x004a0340: holds the stock bytes`, `VERDICT: STOCK` and
`READ ONLY: no byte was written`. The runner accepts only that combination for
the pinned design and address, with the guard passed, one site, the release
marker and a complete file; anything else prints `STOP` and exits nonzero. The
emulator harness runs the same build on a stock and a changed line with zero
write requests. If the run passes, the CP line is reachable through the helper
and matches the pinned stock image, and nothing was written. If it does not, the
address, the image, the read path or the report is wrong; stop.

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

For the read-only check, leave Auto Power OFF Temp at **Standard**; the body is
idle and there is nothing to gain. For the burst trial, **High** is optional: it
raises the shutdown threshold but does not disable thermal protection, so it buys
runtime at the cost of less margin. Either way, keep the burst short, undo
afterwards, and stop at the first overheat warning rather than letting it cut off.

## Unknowns, stated as unknowns

- **Whether the CP exposes `0x4a0340` to this DMA engine in this state.** The
  bytes and the address match the stock image, and the range is inside the window
  other levels use, but no successful read trace from a matching body exists for
  this address. If the transfer returns an error the helper refuses; if it stalls,
  nothing in the helper can abort it. A purely volatile stall should clear on a
  battery pull; an interrupted flash operation would not.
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

The libraries and the tests write nothing by themselves. The only orchestrated
live entry point is `burst/apply_burst15.py`, and it is deliberately manual:
`--apply` runs the read-only level 34 first and refuses to write unless that
exact verdict is `VERDICT: STOCK`. The design remains `"deployable": false`
until the trial above produces measured evidence; bundling the entry point in
v0.1.0-experimental does not change that.

The runner can also be invoked directly as an expert path
(`c2_level_run.py --go --level 32 --design burst15_c2_v1 ...`), as the trial
section above shows. That path skips the orchestrator's level 34 precondition;
the on-camera guarded-line core still refuses non-stock bytes, but the level 34
first contact is the release's recommended sequence.
