# Pwnagotchi HAT IAP Tool & APP v3 (Physical-Button IAP Entry Only)

This package contains the Windows IAP programming tool and the precompiled universal autonomous USB APP v3 firmware (physical-button IAP entry only) for **Pwnagotchi HAT** (CH32L103 MCU).

- Full step-by-step tutorial (EN): https://github.com/hackergadgets/pwnagotchi_hat/blob/main/docs/iap-firmware-update.md
- 完整中文升级教程 (CN): https://github.com/hackergadgets/pwnagotchi_hat/blob/main/docs/iap-firmware-update-cn.md

## Included Files

- `WCHMcuIAP_WinAPP.exe`: WCH IAP V1.50 Windows utility (32-bit).
- `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin`: Official APP v3 binary image (`[0x08004000, 0x0800A000)`).
- `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.hex`: Matching Intel HEX image.
- `RELEASE-NOTES.md`: Firmware changelog and SHA-256 verification table.
- `SHA256SUMS`: Integrity checksums for this package.

## Requirements & Quick Steps

1. Install the WCH USB driver for `1a86:55e0` and ensure **32-bit `CH375DLL.DLL`** is available from the official WCH package: https://www.wch-ic.com/downloads/CH372DRV_ZIP.html
2. Shut down the Raspberry Pi, disconnect the battery and all USB cables, **press and hold the HAT `USB` button**, plug a data USB-C cable into **`CHG-USB`** on your Windows PC, keep holding for at least **2 seconds**, then release.
3. Confirm the power and HUB LEDs flash alternately, launch `WCHMcuIAP_WinAPP.exe`, select **USB**, find device, select `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin`, and program.

> **Notice:** MCU firmware source code is closed-source. These precompiled binaries are provided solely for updating official Pwnagotchi HAT hardware. The `.bin` is an APP-slot image starting at `0x08004000`, not a full-chip image starting at `0x00000000`.
