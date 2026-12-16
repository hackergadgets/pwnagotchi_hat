# Offline Dependencies Guide (`v2.9.5.8` ARM64 / Debian 13 Trixie)

[Back to README](../README.md) · [简体中文](offline-deps-cn.md)

For Pwnagotchi **`2.9.5.8`** systems running **Debian 13 (`trixie`), `arm64`, Python 3.13** when the Raspberry Pi does **not** have internet access (e.g., Internet Connection Sharing is not configured).

---

## 1. Where to Get It (Bundled Directly in Repository)

- **Directly in the GitHub repository (easiest):** [`dependencies-2.9.5.8-trixie-arm64/`](../dependencies-2.9.5.8-trixie-arm64/) is committed directly in the repository, so both `git clone` and GitHub **Code → Download ZIP** (`pwnagotchi_hat-main.zip`) work 100% offline out of the box.
- **Versioned archives on [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest):**
  - Full bundle: [`PwnagotchiHat_Install_File.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_Install_File.zip)
  - Standalone dependencies archive: [`PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip)

All previous offline fixes (including `check-date=no` for behind-clock Raspberry Pis and `util-linux-extra` for `hwclock`) are already merged.

---

## 2. Installation

### Option 1: Unified One-Command Installer (Recommended)

Place `dependencies-2.9.5.8-trixie-arm64/` inside your repository / extracted ZIP folder (already in place if you used `PwnagotchiHat_Install_File.zip`), then run:

```bash
sudo bash ./install.sh
```

`install.sh` automatically detects `./dependencies-2.9.5.8-trixie-arm64/install-offline.sh` and runs offline dependency installation before deploying the HAT plugin and configs. You can also specify a custom path with `sudo bash ./install.sh --offline --deps-dir /path/to/dependencies-2.9.5.8-trixie-arm64`.

### Option 2: Run the Dependency Installer Standalone

```bash
sudo bash ./dependencies-2.9.5.8-trixie-arm64/install-offline.sh
```

Do **not** manually `dpkg -i *.deb` every package in `pool/`. The script validates OS/arch/Python ABI and `SHA256SUMS`, then uses a temporary local `file:` APT repository to install only missing components without rewriting system APT sources.

---

## 3. Bundled Components

| Purpose | Packages |
| --- | --- |
| RTC device tree & overlays | `device-tree-compiler`, `libfdt1`, `raspi-utils-dt`, `libdtovl0` |
| I²C tools & HAT MCU communication | `i2c-tools`, `libi2c0`, `python3-smbus`, `python3-smbus2` |
| GPS serial access | `python3-serial` |
| `RPi.GPIO` compatibility API | `python3-rpi-lgpio`, `python3-lgpio`, `liblgpio1` |
| RTC & scheduled wake-up | `util-linux-extra` (`hwclock`), `util-linux` (`rtcwake`) |
| USB & networking utilities | `usbutils`, `iproute2`, `kmod` |
| System helpers | `raspi-config-core`, `unzip` |

> `python3-rpi-lgpio` conflicts with `python3-rpi.gpio` — never install both.

---

## 4. Verification & Virtual Environments

Verify system Python dependencies:

```bash
command -v dtc i2cdetect i2cset i2ctransfer hwclock rtcwake lsusb dtoverlay
python3 -c 'import smbus, smbus2, serial, RPi.GPIO; print("HAT dependencies OK")'
```

If your Pwnagotchi service runs inside a separate Python virtual environment and logs a missing `serial` module, install the bundled wheel offline (replace `hat_python` with your service's actual interpreter path):

```bash
hat_python=/opt/pwnagotchi/bin/python
sudo "$hat_python" -m pip install --no-index --find-links ./dependencies-2.9.5.8-trixie-arm64/wheels pyserial==3.5
```

After installation, sync or manually set accurate system time before writing it to the RTC (`sudo hwclock -w -f /dev/rtc0`).
