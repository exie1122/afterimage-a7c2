# Changelog

All notable changes to Afterimage are recorded here. The project is an
unofficial, experimental field kit for the Sony A7C II (ILCE-7CM2) on firmware
2.01. Versions are prereleases until a hardware trial supports something more.

## v0.1.0-experimental — 2026-11-26

First public prerelease. This is a packaging and release-engineering cut; it
does not add a new claim about what the camera does.

### Added

- `release/build_release.py`: a deterministic payload archive, a full source
  archive, `SHA256SUMS`, and an offline gate runner for the pins, the unit
  tests, the helper host tests, the ELF read-only check, the emulator, and the
  simulated dry-run/self-test paths.
- `release/RELEASE_NOTES.md`: the release text, including the open-gate and
  burst15 boundaries.
- `VERSION` and this changelog.

### Bundled, clearly experimental

- The burst15 two-byte CP code change (levels 32/33/34) is included as a
  **manual, hardware-untested experiment**. `burst/apply_burst15.py` and the
  `burst15_experimental` launchers are separate from the open-gate apply
  pipeline. The launcher runs the read-only level 34 first and refuses to write
  unless that exact check reports `VERDICT: STOCK`. The design record stays
  `"deployable": false`.
- The open-gate RAM kit (4K/5.7K movie recording) is the field-run part of the
  kit. It changes RAM for one power-on; a cold boot clears it. Each desktop step
  still stages a helper on service flash and checks its removal.

### Known limits

- In-camera playback of open-gate clips on firmware 2.01 is unsupported; see
  the playback-freeze section in `README.md`.
- The burst15 physical cadence, compressor completion, buffer lifetime, card
  throughput, CP code write protection and instruction-cache coherence are
  unmeasured. Full-frame readout is already slower than a 66 ms period; the
  target is APS-C.
- The inherited Android APK predates the desktop cleanup checks.
