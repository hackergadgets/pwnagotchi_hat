# Universal Autonomous USB APP v3 — Physical IAP + Graceful PWR-Button Shutdown

Release date: 2026-12-11

This precompiled MCU application firmware disables legacy Raspberry Pi / I²C software IAP entry (`0x16`) and adds graceful `PWR`-button long-press shutdown with Flash-persisted delay (`0x14`, default **8 real seconds**). Entering IAP mode requires physical button intervention: completely power off the HAT, hold the `USB` button while applying power via `CHG-USB`, keep holding for at least 2 seconds, then release and program with the Windows IAP tool.

## Key Changes

- **Graceful `PWR`-button shutdown (`0x09`):** Holding `PWR` for 2 seconds confirms with a fast LED blink, sets read-only status register `0x09 = 1`, sets `0x13 = 1`, pulls `Pi_INT` (`GPIO22`) low to notify the Raspberry Pi immediately, and starts a non-blocking hardware power-cut countdown (default **8 real seconds**) without cutting 5V/USB prematurely.
- **Exact 1 s/unit countdown & Flash persistence (`0x14`):** Shutdown countdown now derives real-second ticks from the live TIM2 clock (1.0 s/unit, default `8` s). Updating `0x14` while idle (`0x13 == 0`) persists the configured delay (`0`–`255` s) to a dedicated MCU Flash page that survives power-off and IAP upgrades.
- Register `0x16` remains reserved and read-only `0`. Host-writable register range remains `0x10`–`0x15`.
- I²C address `0x50`, 32-byte register snapshot, signature `0x08=0x6C`, autonomous USB switching (~8 s transition), and protocol identifier `0x19=3` remain compatible with existing Pwnagotchi HAT plugins and the Zero/Zero W USB daemon.
- No bootloader reflash is required when upgrading an existing board to this APP.

## Firmware Artifacts

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.bin` | 19,040 | `E8AEC1A80E709B37C46D7A5F2B415951D0C2AAAE331EA1792B0B895B98857A99` |
| `pwnagotchi-hat-usb-autonomous-v3-physical-iap-app.hex` | 53,610 | `7523169EDB7C72693520BDD934DDEF326D09ADFBB4A58104279C9EB387904742` |

Programmed APP flash range: `0x08004000`–`0x08008A5F` (within the 24 KiB APP slot `[0x08004000, 0x0800A000)`). This delivery does not include or modify the IAP bootloader.
