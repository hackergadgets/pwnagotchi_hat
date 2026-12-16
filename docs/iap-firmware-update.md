# MCU IAP Firmware Update Tutorial

[Back to README](../README.md) · [简体中文](iap-firmware-update-cn.md)

IAP updates the HAT's onboard CH32L103 MCU application (APP) firmware over USB. **Routine Pwnagotchi plugin installation does not require flashing the MCU.**

> **Warning:** Flash **only** official BIN / HEX firmware published for Pwnagotchi HAT in this repository's [`IAP/`](../IAP/) folder, [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest), or official HackerGadgets announcements. MCU firmware source code is closed-source; only precompiled update binaries are distributed.

---

## Physical-Button IAP Entry + Graceful `PWR`-Button Shutdown (Latest APP v3)

The current APP v3 build (`pwnagotchi-hat-usb-autonomous-v3-physical-iap-app`) includes:
- **Physical-button IAP entry only:** hold `USB` while powering on from a fully unpowered state (`0x16` is read-only `0`, disabling legacy software/I²C IAP entry).
- **Graceful `PWR`-button shutdown:** holding `PWR` for 2 seconds sets `0x09 = 1` + pulls `Pi_INT` low to notify Linux to shut down first, then cuts power after a configurable Flash-persisted delay (exact 1.0 s/unit, default **8 s**).

Upgrading an existing board requires flashing only this APP (no bootloader reflash needed).

| Artifact | Size | SHA-256 |
| --- | ---: | --- |
| `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin` | 19,040 bytes | `E8AEC1A80E709B37C46D7A5F2B415951D0C2AAAE331EA1792B0B895B98857A99` |
| `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.hex` | 53,610 bytes | `7523169EDB7C72693520BDD934DDEF326D09ADFBB4A58104279C9EB387904742` |

---

## 1. Prepare Files & Windows Environment

1. The precompiled binaries and Windows tool are **included directly in the repository's [`IAP/`](../IAP/) folder** (available immediately via `git clone` or GitHub **Code → Download ZIP**). You can also download the standalone [`PwnagotchiHat_IAP_Firmware_v3.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_IAP_Firmware_v3.zip) (~70 KB) or [`PwnagotchiHat_Install_File.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_Install_File.zip) from [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) and extract it on a **Windows PC**.
2. Locate `WCHMcuIAP_WinAPP.exe` and `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin`.
3. Install the WCH USB driver for device `1a86:55e0` and ensure **32-bit `CH375DLL.DLL`** is available (`WCHMcuIAP_WinAPP.exe` is 32-bit). Download from the [official WCH CH372DRV package](https://www.wch-ic.com/downloads/CH372DRV_ZIP.html).
4. Use a data-capable USB-C cable connected to **`CHG-USB` (Power / OTG USB-C)**. HUB expansion USB-C is **not** used for MCU flashing.

---

## 2. Enter IAP Mode Using the Physical Button

1. Shut down the Raspberry Pi normally (`sudo power-shutdown`), then disconnect **both the battery and all USB power** so the MCU powers down completely.
2. **Press and hold the HAT's `USB` button**, then plug the data cable from your Windows PC into **`CHG-USB`**.
3. Keep holding `USB` for at least **2 seconds** after power-on, then release. (Releasing before ~2 seconds boots the normal APP.)
4. Once released, the **power LED and HUB LED flash alternately** and Windows enumerates USB device `1a86:55e0`.

> Do not keep holding `USB` after entering IAP (holding ~2 s again triggers reset/power-off). If an active RTC alarm is asserting wake, clear it before retrying.

---

## 3. Program the APP on Windows

`WCHMcuIAP_WinAPP.exe` uses Chinese UI labels (English equivalents shown in parentheses):

1. Launch `WCHMcuIAP_WinAPP.exe` after the HAT is in IAP mode.
2. Set **下载接口 (Download Interface)** to **USB** and click **1.查找设备 (Find Device)**, then select the detected HAT.
3. Click **2.指定下载文件 (Select Firmware File)** and pick `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin`.
4. Click **3.程序下载 (Program Firmware)** and keep power/USB connected until you see **IAP下载成功 (IAP Programming Successful)**.
5. The MCU disconnects the IAP USB device and resets into the new APP after ~1 second. Press and hold `PWR` for ~2 seconds if the Pi does not boot automatically.

![IAP programming illustration](../image/IAP-en-illustrate.png)

No base address or chip selection is needed — the bootloader writes strictly into the APP slot (`[0x08004000, 0x0800A000)`). Do not click the UI's "进入IAP (Enter IAP)" button as a substitute for the physical button sequence.

---

## 4. Exit, Retry & Recovery

- **Before erasing/writing starts:** Hold `PWR` for ~1 second or fully disconnect power and power back on without holding `USB`.
- **If programming is interrupted:** Do not unplug during flashing; if a write fails, re-enter IAP with the physical button and flash the same valid `.bin` again.
- The `.bin` is an **APP-only image** starting at `0x08004000` (not a full-chip image starting at `0x00000000`). If the IAP bootloader itself is ever erased by an external programmer, recovery requires an external hardware programmer outside this USB IAP procedure.
