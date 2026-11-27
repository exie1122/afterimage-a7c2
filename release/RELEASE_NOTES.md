# Afterimage v0.1.0-experimental

Experimental prerelease for the **Sony A7C II (ILCE-7CM2), firmware 2.01**. Not a supported firmware update.

## What it does

- Records **3:2 open-gate video**: 3840x2560 (4K) or 5760x3840 (5.7K), 24p NTSC / 25p PAL.
- Shows the full 3:2 frame on the rear screen; C2 steps the preview in movie mode.
- Includes an **experimental 15 fps still-burst patch** for APS-C compressed RAW. It has not been run on a camera.

## Install

1. Set the camera to firmware 2.01, File Format XAVC HS 4K or XAVC S 4K, 24p (NTSC) or 25p (PAL), full frame, not S&Q.
2. Download `afterimage-a7c2-0.1.0-experimental-payload.zip` and extract it.
3. Set up once:
   - **Windows:** run `windows\setup.cmd`, then install the libusb-win32 driver with Zadig.
   - **macOS:** run `macos/setup.command`.
   - **Linux:** run `linux/setup.sh`.
4. Cold boot the camera (battery out for 10 seconds), turn it on in **stills**, connect USB in **Mass Storage**, and run a launcher.

## Use

```
Windows   windows\open_gate_4k.cmd        windows\open_gate_5.7k.cmd
macOS     macos/open_gate_4k.command      macos/open_gate_5.7k.command
Linux     linux/open_gate_4k.sh           linux/open_gate_5.7k.sh
```

Put back with the matching `*_putback_*` launcher, or cold boot.

Optional flags: `--ntsc`, `--pal`, `--no-cycle`, `--no-lcd32`, `--rate100`, `--no-meta`, `--dry-run`, `--selftest`.

### Experimental burst patch

```
Windows   windows\burst15_experimental.cmd --inspect
macOS     macos/burst15_experimental.command --inspect
Linux     linux/burst15_experimental.sh --inspect
```

Then `--apply`, take one Hi+ APS-C compressed-RAW burst, and `--undo`.

## Notes

- A cold boot clears the open-gate and burst changes.
- Review open-gate clips on a computer. In-camera playback is unsupported on 2.01.
- The burst patch is **APS-C only**, has never run on a camera, and is not a measured 15 fps. Full frame is not possible at this period.
- Each run stages a helper on the service partition and removes it. A power loss during that step is the main residual risk.
- The release assets include `SHA256SUMS`.
- GPL-3.0. Built on Arcane Lantern's open-gate kit and the Linux port.
