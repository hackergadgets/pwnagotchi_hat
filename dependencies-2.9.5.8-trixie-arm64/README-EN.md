# Pwnagotchi HAT 2.9.5.8 ARM64 Offline Dependencies

For an installed Pwnagotchi **2.9.5.8** system running **Debian 13 (trixie), arm64, Python 3.13**. This package supplies HAT system dependencies and accompanies the complete HAT installation directory.

[Chinese](README-CN.md)

This folder is bundled directly in the GitHub repository and `PwnagotchiHat_Install_File.zip` (and is also published standalone as `PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip` on GitHub Releases). Previous offline fixes are merged into this folder, including local repository date handling and `util-linux-extra`. No separate patch download or overlay is required.

## Installation

Keep the entire `dependencies-2.9.5.8-trixie-arm64` folder (`pool/`, `Packages`, `Release`, and `SHA256SUMS`) inside the repository root on the Raspberry Pi and run the unified installer (it automatically detects and uses this offline bundle):

```bash
sudo bash ./install.sh
```

To install only the system dependencies standalone:

```bash
sudo bash ./dependencies-2.9.5.8-trixie-arm64/install-offline.sh
```

The dependency installer checks the distribution, architecture, Python ABI, and file SHA-256 hashes. It installs only components found to be missing; existing tools and Python modules that import successfully are kept. APT resolves dependencies from a temporary local source pointing at this folder. No internet connection is required, and the system's software sources are not rewritten. This local source uses `check-date=no` so a device clock that is behind does not block the verified offline repository. Package conflicts stop installation instead of automatically removing software.

`pool/` includes recursive `Depends` / `Pre-Depends`, including some base system libraries, for APT to select as needed. Use the entry point above instead of force-installing every `.deb` in the folder.

## Main Components

| Purpose | Packages |
| --- | --- |
| RTC device tree compilation and runtime overlays | `device-tree-compiler`, `libfdt1`, `raspi-utils-dt`, `libdtovl0` |
| I2C tools and power board communication | `i2c-tools`, `libi2c0`, `python3-smbus`, `python3-smbus2` |
| GPS serial access | `python3-serial` |
| `RPi.GPIO` compatibility API | `python3-rpi-lgpio`, `python3-lgpio`, `liblgpio1` |
| RTC time and scheduled power-on utilities | `util-linux-extra` (`hwclock`), `util-linux` (`rtcwake`) |
| USB inspection, networking, and module management | `usbutils`, `iproute2`, `kmod` |
| I2C system configuration and ZIP extraction | `raspi-config-core`, `unzip` |

The official 2.9.5.8 image uses `rpi-lgpio` for the GPIO API, so this bundle follows that setup. `python3-rpi.gpio` and `python3-rpi-lgpio` cannot be installed together. The `armhf` packages in the old `i2c-packages/` directory do not apply to this ARM64 device.

## Repository Date Errors

Older installers may report `Release file ... is not valid yet`. This means the Raspberry Pi system clock is earlier than the local repository's generation time. The updated installer disables date checks only for this temporary `file:` source. Index and package SHA-256 checks remain enabled, and other system software sources are unaffected.

To update an existing dependency folder, use the complete `dependencies-2.9.5.8-trixie-arm64` folder extracted from the unified ZIP, then run `sudo bash ./install-offline.sh` again. Keep the installer, local indexes, `pool/`, and `SHA256SUMS` from the same complete bundle version.

The local source setting does not correct the system clock. After installation, enable time synchronization when online or set the actual time manually when offline. Confirm the system time before writing it to the RTC as described in the user guide.

## Verification

```bash
command -v dtc i2cdetect i2cset i2ctransfer hwclock rtcwake lsusb dtoverlay
python3 -c 'import smbus, smbus2, serial, RPi.GPIO; print("HAT dependencies OK")'
```

These checks cover system Python. If the plugin still reports a missing `serial` module while these checks succeed, inspect the Python environment used by the Pwnagotchi service:

```bash
sudo systemctl cat pwnagotchi
head -n 1 "$(command -v pwnagotchi)"
```

An additional `wheels/pyserial-3.5-py2.py3-none-any.whl` supports offline installation in a separate virtual environment. First replace `hat_python` below with the absolute path to the service's actual virtual environment interpreter, then run from this dependency folder:

```bash
hat_python=/opt/pwnagotchi/bin/python
sudo "$hat_python" -m pip install --no-index --find-links ./wheels pyserial==3.5
```

The virtual environment path is an example. System Python dependencies are managed by the offline installer above.

## Files and Sources

- `manifest.json`: Each `.deb` package name, version, architecture, source URL, and SHA-256 from its official index.
- `SHA256SUMS`: Transfer integrity checksums.
- `Packages`, `Packages.gz`, `Release`: Local APT metadata.
- `wheels/manifest.json`: Source and SHA-256 of the additional pyserial wheel.

The `.deb` files come from [Debian trixie](https://deb.debian.org/debian/dists/trixie/), [Debian trixie-security](https://security.debian.org/debian-security/dists/trixie-security/), and [Raspberry Pi trixie](https://archive.raspberrypi.com/debian/dists/trixie/). Every download is checked against the size and SHA-256 in its official package index, and each index is checked against the corresponding `InRelease` SHA-256. The additional wheel comes from [PyPI pyserial 3.5](https://pypi.org/project/pyserial/3.5/).
