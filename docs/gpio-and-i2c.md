# Raspberry Pi GPIO, Interface Resources & I²C Register Reference

[Back to README](../README.md) · [简体中文](gpio-and-i2c-cn.md)

---

## 1. Raspberry Pi GPIO & Resource Usage (V1.0 Board)

Spring contacts underneath the HAT connect to the matching Raspberry Pi pads. **Physical pin numbers** refer to the standard 40-pin header; **BCM GPIO numbers** are used in Linux configuration and software. For example, `GPIO22` is physical pin **15**, not physical pin 22.

| HAT Signal / Resource | BCM GPIO | 40-Pin Physical Pin | Purpose & Usage |
| --- | --- | --- | --- |
| 5V Power | — | 2, 4 | HAT supplies 5V to the Raspberry Pi (power pins, not GPIO) |
| Common Ground (GND) | — | 6, 9 | Shared ground between HAT and Raspberry Pi |
| I²C SDA (`Pi_SDA`) | GPIO2 | 3 | Data line for MCU (`0x50`) and RTC (`0x51`); may share bus with non-conflicting I²C devices |
| I²C SCL (`Pi_SCL`) | GPIO3 | 5 | Clock line paired with SDA; do not reassign |
| MCU Data Notification (`Pi_INT`) | GPIO22 | 15 | Active-low Raspberry Pi input; HAT plugin enables pull-up, detects falling edge, and reads I²C status |
| RTC Alarm / Wake (`PWR_RTC_ACTIVE`) | GPIO23 | 16 | Active-low input; RTC overlay uses it as interrupt and HAT wake circuit |
| GPS PPS | GPIO6 | 31 | Fitted via R22 on production boards (desolder R22 to physically disconnect if unneeded); enable Linux PPS driver to read |

> **Warning:** **GPIO6, GPIO22, and GPIO23 are electrically connected to the HAT.** Do not assign them to display buttons, LEDs, or other outputs even if the plugin is stopped.

### Other Interfaces

| Interface / Resource | HAT Usage | Expansion Notes |
| --- | --- | --- |
| **I²C Bus 1 (`/dev/i2c-1`)** | MCU at 7-bit `0x50`; PCF85063A RTC at `0x51` | Avoid these addresses; use 3.3V logic |
| **Raspberry Pi USB 2.0 Data Path** | Connected via bottom D+/D− test pads (no 40-pin GPIO used) | Shared between HUB mode (GPS, Wi-Fi/BT, expansion) and OTG mode (`CHG-USB`) |
| **GPS Position Data** | GPS → CH340 USB serial → `/dev/pwnagotchi-gps` | Does not use `GPIO14/15`; PPS is separate from serial NMEA data |
| **Hardware UART** | Free (`GPIO14/TXD` pin 8, `GPIO15/RXD` pin 10 unused) | Available for an independent serial console |
| **SPI0** | Free (`GPIO7/8/9/10/11`, pins 19/21/23/24/26 unused) | Available for displays; check extra DC/RST/BUSY/button GPIO assignments |
| **3.3V Power Pins** | Unused (pins 1, 17); HAT uses its own regulators | Never apply 5V to GPIO signal pins |

`GPIO0/1` (physical pins 27/28) are reserved for standard HAT ID / EEPROM and should not be treated as ordinary spare pins.

---

<a id="i2c-registers"></a>

## 2. MCU I²C Register Reference (APP v3 — Physical IAP Only)

The HAT's power and USB switching do not depend on Pwnagotchi. Any Linux host or microcontroller can read battery state and control USB switching over I²C. This reference applies to the **universal autonomous USB APP v3 (`physical-iap` build)**.

### Bus & Transaction Format

- **7-bit I²C slave address:** `0x50`, exposing 32 bytes (`0x00`–`0x1F`).
- **Write:** first byte = register address, followed by data byte(s).
- **Read:** write register pointer, then repeated START to read up to 32 bytes sequentially. The MCU snapshots the register table at the start of a read transaction (ideal for reading high/low voltage bytes atomically).
- **Clock:** MCU initializes at 80 kHz; host bus clock ≤ 100 kHz standard mode is recommended (400 kHz is not validated).
- Ordinary register values live in MCU RAM and reset on MCU reboot. The PCF85063A RTC is a separate chip at `0x51`.

### Register Table

`R` = read-only, `R/W` = host read/write. **Host-writable range in APP v3 (`physical-iap`) is strictly `0x10`–`0x15`.**

| Address | Access | Meaning & Values |
| --- | --- | --- |
| `0x00`, `0x01` | R | Battery voltage high, low byte; unsigned 16-bit big-endian in mV: `(high << 8) \| low` |
| `0x02` | R | Raw charger status `nCHG`: `0` = charging, `1` = not indicating charge (do not infer full charge from `1` alone) |
| `0x03` | R | Last completed USB path: `0` = HUB, `1` = USB-C / OTG (retains previous value until switch finishes) |
| `0x04` | R | Battery level, integer percentage `0`–`100` |
| `0x05` | R | External adapter / `CHG-USB` power detect: `1` = present, `0` = absent |
| `0x06`, `0x07` | R | Reserved (currently `1`, `0`) |
| `0x08` | R | HAT signature, fixed `0x6C` |
| `0x09` | R | Button graceful shutdown event: `0` = normal, `1` = `PWR` long-press confirmed, requesting immediate OS shutdown (asserts `Pi_INT` low) |
| `0x0A`–`0x0F` | R | Reserved (`0`) |
| `0x10` | R/W | Battery power path control: `0` = disconnect, `1` = connect (default `1`) |
| `0x11` | R/W | SYS 5V downstream power control: `0` = disconnect, `1` = connect (default `1`; writing `0` may immediately cut host power) |
| `0x12` | R/W | Read: accepted USB target; Write: `0` = request HUB, `1` = request USB-C / OTG (default `0`) |
| `0x13` | R/W | Shutdown request: write `1` (or set by MCU on `PWR` long-press) to start hardware power-cut countdown (default `0`; cannot be cancelled by writing `0`) |
| `0x14` | R/W | Shutdown delay in **exact real seconds** (`0`–`255`, default **`8`**); idle writes persist to MCU internal Flash after ~200 ms |
| `0x15` | R/W | Data notification flag: MCU sets `1` and pulls `INT` low; host writes `0` after reading to clear and release `INT` |
| `0x16` | R | Reserved, fixed `0`; host writes are ignored (remote I²C IAP entry is disabled in `physical-iap` APP) |
| `0x17` | R | USB switch phase: `0` idle, `1` request accepted, `2` disconnecting, `3` isolation wait, `4` connecting, `5` complete (boots as `5`) |
| `0x18` | R | MCU USB status: `1` = ready, `2` = switching (does not reflect Linux network readiness) |
| `0x19` | R | USB protocol ID: `3` (read-only identifier, not a handshake register) |
| `0x1A`–`0x1F` | R | Reserved (`0`) |

### Python Reading Example (`smbus2`)

```python
from smbus2 import SMBus

with SMBus(1) as bus:
    registers = bus.read_i2c_block_data(0x50, 0x00, 32)
    if registers[0x08] != 0x6C or registers[0x19] != 3:
        raise RuntimeError("Matching HAT protocol 3 firmware required")

    millivolts = (registers[0x00] << 8) | registers[0x01]
    print("Battery voltage:", millivolts / 1000, "V")
    print("Battery level:", registers[0x04], "%")
    print("Active USB path:", registers[0x03])
    print("USB switch phase:", registers[0x17])
```

When using `INT`, follow: **INT low → read snapshot → write `0x15 = 0`**. Reading registers alone does not clear `INT`.

### Requesting a USB Mode Switch

Confirm `0x08=0x6C`, `0x19=3`, `0x17=5`, `0x18=1`, then write `0` (HUB) or `1` (USB-C / OTG) to `0x12`:

```bash
sudo i2cset -y 1 0x50 0x12 0x01 b
```

The MCU isolates the bus, waits ~8 seconds, and connects the target autonomously without waiting for Linux acknowledgment. Poll `0x12==target`, `0x17==5`, `0x18==1`, `0x03==target` to confirm completion. Requests sent while busy are ignored rather than queued.

### Power Control, Button Graceful Shutdown & Flash Persistence

- **Host-initiated shutdown:** Writing `0x13 = 1` triggers the hardware power-cut countdown without shutting down Linux — always initiate OS shutdown first (as `power-shutdown` does).
- **Physical `PWR` button graceful shutdown (`0x09`):** Holding `PWR` for 2 seconds confirms with a fast LED blink, sets `0x09 = 1` and `0x13 = 1`, pulls `Pi_INT` (`GPIO22`) low, and starts the non-blocking countdown using `0x14` (default **8 real seconds**) without cutting 5V or USB early. The Raspberry Pi listener (`pwnagotchihat-button-shutdown.service` or the optional plugin listener) detects `0x09 = 1`, acknowledges `0x15 = 0`, and executes Linux poweroff immediately without rewriting `0x13`.
- **Accurate 1 s/unit timing & Flash persistence:** The shutdown countdown derives exact real-second ticks from the live TIM2 clock (**1.0 second per count**, plus ~0.48 s fast-blink right before power cut; default **`8`** seconds). Updating `0x14` while idle (`0x13 == 0`) persists the new delay to a dedicated MCU Flash page after ~200 ms of I²C idle (with integrity check and wear-skipping when unchanged), surviving power loss and IAP upgrades. Transient one-shot overrides immediately followed by `0x13 = 1` (such as low-battery shutdown) do not overwrite the persisted button delay.
