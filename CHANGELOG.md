# Changelog

## Unreleased

- `oriole-gn1-calibrate --detach-ois` calibrates the main camera on kernels with the OIS driver `lc898128` (r337 and later). The
  driver is bound to the chip there, so the boot service always stopped and a new installation had no phase-detection
  autofocus. The option unbinds the driver until the next restart; the service itself does not use it yet (README).

## 1.4.0 (2026-12-31)

- `oriole-camera-android` r3: exposure service of `oriole-camera` 1.2.0. The exposure can follow the place where you tapped in the camera
  application; needs `libcamera` r57 and `plasma-camera` 26.08.3-r105 from pmaports-oriole, older ones work as before. The same program
  runs on our Pixel 6, **the exposure at the tapped place is not tried there yet**.
- New archive with the ready-built helper programs, only this service differs from the one of 1.0.0: use the new address for
  `--prebuilt` (README).

## 1.3.0

- New package `firmware-google-oriole-video`: the firmware of the video codec (`mfc/gs101-mfc.bin`, from
  `/vendor/firmware/mfc_fw.bin`) for the driver `gs101-mfc` in linux-gs101 v7.3.9-r331 and later.

## 1.2.0

- For libcamera 0.8.0 (package `libcamera` r54 from pmaports-oriole): its software ISP IPA is called `softisp`, so
  `oriole-camera-android` (now r2) installs the three tuning files in `/usr/share/libcamera/ipa/softisp/`, and the GN1
  calibration reads from there and writes `/etc/libcamera/ipa/softisp/s5kgn1.yaml`. With libcamera r53 or older
  use version 1.1.0.
- The tuning files use the AWB mode name `Auto` (was `AwbAuto`) and give zero CCM `offsets`, as libcamera 0.8.0
  expects; it warned about both on every camera start.

## 1.1.0

- `oriole-camera-android` gets the on-phone autofocus calibration of the main camera:
  `/usr/lib/gcam-oriole/oriole-gn1-calibrate` reads the AK7377 infinity/macro codes and the two 8x6 PDAF DCC maps
  read-only from the LC898128 (same sequence as Google's camera HAL) and writes the calibrated tuning file
  `/etc/libcamera/ipa/simple/s5kgn1.yaml`; `oriole-gn1-calibrate.service` runs it once at boot. Options
  `--values-only`, `--input`, `--output`, `--force`, `--helper`, `--bus`, `--wait`.
- After the calibration the note above the Af block says where the values come from (instead of "calibration missing").
- Checked on a Pixel 6: the values read from the chip and the calibrated file equal the hand-calibrated tuning file.
- New manifest entry kind `phone` for our own on-phone files.
- Tests: replay of a recorded (synthetic) I2C transcript, insertion identical to `gn1.calibrate()`, refusal of an
  existing output, device discovery.

## 1.0.0

First release.

- `oriole-android-parts build` builds the ten private Pixel 6 packages (`firmware-google-oriole-{audio,bt,haptics,sensors,wlan}`,
  `oriole-{audio,camera,fingerprint,gnss,modem}-android`) from the factory image CP3A.261005.002.A1 and writes a
  signed local apk repository with index and public key.
- Accepts only that factory image (or the image zip inside it), checked by size and SHA-256; reads vendor.img,
  system.img and the APEX payloads straight from the zip.
- Generates the voice tuning files (fvsam under qemu-aarch64), the HDRnet weights (gcam deobfuscation) and the
  libcamera tuning files of the three cameras (camera tuning generator ported from the Pixel 6 port).
- `s5kgn1.yaml` comes without the per-phone AF/PDAF calibration (marked placeholders); the LC898128 helper program
  for the later on-phone calibration is shipped as `/usr/lib/gcam-oriole/lc898128-af-helper.bin`.
- `tools/build-prebuilt.sh` builds our helper programs from the public sources (NDK r27c, host clang), optionally as a
  reproducible archive for release assets.
- Tests: manifest and packaging checks, and an acceptance test against the reference packages (everything
  byte-identical except the four listed differences).
