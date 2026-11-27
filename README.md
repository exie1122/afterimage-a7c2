# Afterimage

Afterimage is an experimental Sony A7C II (ILCE-7CM2) project for firmware **2.01**, maintained by exie1122. It builds on Arcane Lantern’s open-gate field kit and khydrogenous’s Linux port. The current feature is 3:2 movie recording. **15 fps still-image burst is a future research goal.** [Original kit](https://github.com/ArcaneLantern/a7cii-open-gate-test) · [Linux port](https://github.com/ArcaneLantern/a7cii-open-gate-test/pull/2) · [GPL-3.0 license](LICENSE)

## Releases

The first release, **v0.1.0-experimental**, is a GitHub prerelease. It packages the open-gate RAM kit together with the hardware-untested burst15 CP code change as a **separate manual experiment**. The burst15 design record stays `"deployable": false`, and its launcher runs the read-only level 34 check before any write. Read the [release notes](release/RELEASE_NOTES.md) and the [changelog](CHANGELOG.md) before running anything.

The [15 fps burst prototype](burst/README.md) runs on the host. It exercises a per-shot request in the stock scheduler replay and measures capture-time spacing from existing ARWs. A two-byte patch site in the capture processor's interval selector is emulator-verified to change the Hi+ nominal request from 100 ms to 66 ms. A guarded CP code-write delivery level (32/33) and a read-only inspection build (34, no write path in the ELF) now exist, are built and pinned (Zig 0.13.0), and pass a Unicorn harness, but they have not run on a camera; physical cadence remains unmeasured. Camera recording remains at the stock still-image rate. The release bundles a separate manual trial (`burst/apply_burst15.py`, plus the `burst15_experimental` launchers); it is not part of the open-gate apply pipeline.

The movie changes target RAM. Each desktop step also stages a helper on service flash and checks its removal. Cold booting clears runtime settings. It cannot confirm deletion of that file.

The desktop launcher verifies the requested step, helper identity, cleanup readback, and the saved result before continuing. A stop can leave earlier movie changes active. Afterimage’s changes have been tested offline. The inherited Android APK predates these checks.

### Playback freeze on firmware 2.01

The PAL 4K owner's diagnostic archive contains two attempts. In the first, three steps finished before USB inquiry failed at the start of step four. In the second, all six manifests report success and confirm helper deletion. The reported freeze occurred when the owner played the recorded clip on the camera. The archive ends before playback and contains neither the original MP4 nor a playback crash trace. [Owner's report and archive](https://github.com/ArcaneLantern/a7cii-open-gate-test/issues/3#issuecomment-7200351567)

The 4K design retains the stock codec level. At the owner's reported H.264 Level 5.1, 3840 × 2560 needs 38,400 macroblocks per picture. The level permits 36,864. At 25 fps the stream still fits the level's macroblock rate, so the picture size alone violates the reported level. A hardware player could reject this stream even though desktop players open it. The exact camera failure is unverified. The 5.7K design requests levels 6 or 6.1 and requires a separate diagnosis. Review recordings on a computer. [4K design](windows/tools/modding/designs/ogfile2560_hs_s_c2_v2.json) · [5.7K design](windows/tools/modding/designs/ogfile57r300m1_c2_v4.json) · [ITU-T H.264, Table A-1](https://www.itu.int/rec/dologin_pub.asp?id=T-REC-H.264-202408-I%21%21PDF-E&lang=e&type=items)

The 4K HEVC descriptors likewise retain level 5.0. A 3840 × 2560 picture has 9,830,400 luma samples, above that level’s 8,912,896 limit. Afterimage retains the reported working recording modes and treats in-camera open-gate playback as unsupported for both sizes. [HEVC level limits](https://ffmpeg.org/doxygen/trunk/h265__profile__level__8c_source.html)

For a desktop viewing copy of an existing **3840 × 2560** recording with this mismatch, select the command for its codec. FFmpeg rewrites the codec level to 6.0 and copies the video and audio without re-encoding. The output is a new MP4 and may omit Sony-specific metadata or auxiliary tracks. Keep the original. [FFmpeg bitstream filters](https://ffmpeg.org/ffmpeg-bitstream-filters.html)

```sh
# XAVC S (H.264)
ffmpeg -n -i original.mp4 -map 0:v:0 -map '0:a?' -c copy -bsf:v h264_metadata=level=6 viewing-copy.mp4
# XAVC HS (HEVC)
ffmpeg -n -i original.mp4 -map 0:v:0 -map '0:a?' -c copy -bsf:v hevc_metadata=level=6 viewing-copy.mp4
```

## What it does

| | 4K | 5.7K |
|---|---|---|
| File | 3840x2560, XAVC HS 4K or XAVC S 4K | 5760x3840, XAVC HS 4K |
| Frame rate | 24p (NTSC), 25p XAVC S 4K (PAL) | 24p (NTSC), 25p XAVC S 4K (PAL) |
| Bit rate | the menu's | the 100M settings record at about 300 Mbps (use a fast card) |
| MP4 headers (tkhd, stsd, Sony's PROF box) | say 3840x2560, 3:2 | say 5760x3840, 3:2 |
| Pictures | as the camera's | I and P only (no duplicate frames), first picture shown |
| Rear screen | 3:2, whole picture, focus frames drawn | the same |
| De-squeeze preview | **C2** in movie mode: 3:2 -> 2:1 (1.33x) -> 2.4:1 (1.6x) -> 3:2 | the same |

The A7C II has no C3 key, so the preview key is **C2** (in movie mode C2 is taken over; in stills it works as before).
The file is not de-squeezed; only the preview is.

The MP4 headers state the real size, so editors (e.g. DaVinci Resolve) and players open the files at 3:2 with no ffmpeg remux, as on
the A7 IV. Sony's own XML block inside the file (NonRealTimeMeta) still says 3840x2160, 16:9: the camera's writer has no 3:2 entry for
it. Check a file with MediaInfo (Width/Height), not ffprobe, which reads the stream and always showed the real size. `--no-meta` gives
the camera's own headers (3840x2160). 5.7K files do not play back in the camera.

- `windows/open_gate_4k.cmd`, `windows/open_gate_5.7k.cmd`: apply. `windows/open_gate_putback_4k.cmd`, `..._5.7k.cmd`: put back step by step (a cold boot does the same).
- `macos/*.command`: the same four on a Mac.
- `linux/*.sh`: the same four on Linux.
- `android/A7CII-OpenGate.apk` is the original upstream binary. Afterimage’s desktop cleanup checks do not cover this app.

Options (add them after the launcher name in a command window): `--ntsc`, `--pal`, `--no-cycle` (C2 keeps its own function),
`--no-lcd32` (no screen steps), `--rate100` (5.7K at the menu's bit rate), `--no-meta` (camera's own MP4 headers), `--dry-run`, `--selftest` (both send nothing).

## Before you start

1. Firmware 2.01 (Menu > Setup > Version).
2. Set File Format (XAVC HS 4K or XAVC S 4K), 24p (NTSC) or 25p with XAVC S 4K (PAL), full frame (APS-C/Super 35 off), not S&Q.
3. Cold boot: power off, battery out for 10 seconds, battery in. Turn on with the Still/Movie/S&Q switch on **stills**.
4. Connect USB, USB Connection Mode: Mass Storage. Re-select it whenever the camera comes back between steps; do not power the camera off.

While it is applied, record only in the format and frame rate above, full frame. Other formats, HD, S&Q and APS-C are not set up.

## Windows

Once: install Python 3, run `windows/setup.cmd`, then install the libusb-win32 driver for the camera with Zadig (camera on, Mass
Storage; again once it has switched to service mode). Then run a launcher.

## macOS

Once: double-click `macos/setup.command` (Python 3.9 or later; no Homebrew, no driver). Then double-click a launcher; it asks for
your password to take the camera over from macOS's own USB driver. If macOS refuses to open a .command file, use System Settings >
Privacy & Security > Open Anyway.

## Linux

Once: install Python 3 (3.9 or later) and libusb with the distribution's package manager (Debian/Ubuntu: `python3`, `libusb-1.0-0`;
Fedora: `python3`, `libusb1`), then run `linux/setup.sh`. On NixOS nothing is installed by hand: `setup.sh`, `run.sh` and the
launchers put themselves inside the Nix shell of `linux/shell.nix` (Python 3 and libusb from nixpkgs, the library path set —
NixOS has no ldconfig cache, so Python cannot find libusb without it); `nix develop linux/` (`linux/flake.nix`, nixpkgs pinned
by `linux/flake.lock`) brings the same shell. Then run a launcher, e.g. `linux/open_gate_4k.sh` (make it executable first:
`chmod +x linux/*.sh`); it asks for your password: unmounting the camera's card and taking it over from Linux's own usb-storage
driver need admin rights. No driver is installed. The sessions are in `windows/camera_private`, as on Windows and macOS.

## Android

USB-C to C cable and a phone with USB OTG. Camera on stills, Mass Storage, then pick 4K or 5.7K and tap Apply.

## What to report (first runs)

For a field report, include the body and firmware, selected recording mode, clip dimensions and frame rate, and the stage where a failure occurred. Review diagnostic files for identifying information before sharing them.
