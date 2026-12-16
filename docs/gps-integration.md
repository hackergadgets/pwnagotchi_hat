# GPS Data Flow & Custom Plugin Integration

[Back to README](../README.md) · [简体中文](gps-integration-cn.md)

This guide explains how [`plugin/pwnagotchihat.py`](../plugin/pwnagotchihat.py) reads GPS data and how custom Pwnagotchi plugins or external tools can safely consume position fixes without contending for the serial port.

---

## 1. How `/dev/pwnagotchi-gps` Is Created

[`scripts/99-pwnagotchi-gps.rules`](../scripts/99-pwnagotchi-gps.rules) is installed to `/etc/udev/rules.d/99-pwnagotchi-gps.rules`:

```udev
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", SYMLINK+="pwnagotchi-gps", MODE="0660", GROUP="dialout"
```

When Linux enumerates the onboard CH340 serial adapter (`1a86:7523`) in HUB mode, `udev` creates the stable symlink `/dev/pwnagotchi-gps` pointing to `/dev/ttyUSBn` (`0660`, group `dialout`). Inspect the active mapping with:

```bash
ls -l /dev/pwnagotchi-gps
readlink -f /dev/pwnagotchi-gps
```

If you connect additional CH340 (`1a86:7523`) devices, refine the `udev` match rules to avoid alias collisions.

---

## 2. GPS Data Flow

```mermaid
flowchart TD
    GPS["GPS module outputs NMEA sentences"] --> USB["CH340 → HAT USB HUB"]
    USB --> DEVICE["/dev/ttyUSBn<br/>alias /dev/pwnagotchi-gps"]
    DEVICE --> READER["GPSManager background thread<br/>pyserial, default 9600 / 8N1"]
    MODE["Read HAT USB mode over I²C"] -. "Collection allowed when valid HUB status" .-> READER
    READER --> PARSER["Validate and parse GPGGA / GNGGA"]
    PARSER --> FIX["GPSFix: current & last valid fix"]
    FIX --> STATUS["ps.status().gps"]
    STATUS --> SCREEN["Display"]
    STATUS --> WEB["Web status page"]
    STATUS --> CUSTOM["Custom plugins in same process"]
    FIX --> CACHE["/run/pwnagotchihat/gps-last-fix.json"]
```

- Collection tries `gps_serial_port` (`/dev/pwnagotchi-gps`) first. With `gps_autodiscovery = true`, it also probes `/dev/serial/by-id/*` and `/dev/ttyUSB*`, selecting only ports producing valid-checksum GGA sentences.
- Switching to OTG disconnects HUB devices; the plugin closes the serial port cleanly and resumes when HUB mode returns.
- `gps.fix` becomes `None` after `gps_stale_timeout` (default 5 s) without a new valid fix, while `gps.last_fix` keeps the latest fix from the current boot.

---

## 3. Reading Live Position from Another Pwnagotchi Plugin

Plugins running **in the same Pwnagotchi process** can access the loaded `pwnagotchihat` plugin instance directly — do **not** open `/dev/pwnagotchi-gps` a second time:

```python
import time
import pwnagotchi.plugins as plugins


def read_hat_gps():
    hat = plugins.loaded.get("pwnagotchihat")
    server = getattr(hat, "ps", None)
    if server is None:
        return None

    gps = server.status().gps
    if gps is None or gps.fix is None:
        return None

    fix = gps.fix
    age = time.monotonic() - fix.received_at
    if not 0 <= age <= server.config.gps_stale_timeout:
        return None

    return {
        "latitude": fix.latitude,
        "longitude": fix.longitude,
        "altitude_m": fix.altitude_m,
        "satellites": fix.satellites,
        "hdop": fix.hdop,
        "utc_time": fix.utc_time,
        "age_seconds": age,
    }
```

### Key Fields

| Field | Meaning |
| --- | --- |
| `gps.fix` | Current valid fix (`None` when stale/unavailable) |
| `gps.last_fix` | Most recent valid fix during this boot (may be historical) |
| `latitude` / `longitude` | Decimal degrees (South and West are negative) |
| `altitude_m` | Altitude in meters |
| `satellites` | Satellite count from GGA sentence |
| `hdop` | Horizontal dilution of precision (unitless, not meters) |
| `utc_time` | UTC time string from GGA (no calendar date) |
| `received_at` | `time.monotonic()` timestamp for age calculation (not Unix epoch) |

---

## 4. Reading the Last-Fix Cache from External Processes

On every valid fix, the plugin atomically writes `/run/pwnagotchihat/gps-last-fix.json` (directory mode `0700`):

```bash
sudo cat /run/pwnagotchihat/gps-last-fix.json
```

External readers should validate:
1. `version == 1`.
2. `boot_id` matches `/proc/sys/kernel/random/boot_id`.
3. `time.monotonic() - fix["received_at"]` is within your application's freshness limit.

> **Important:** The cache holds the *last known* fix and is not cleared immediately when GPS loses lock. Prefer in-process `gps.fix` when live lock confirmation is required.

---

## 5. Integration Notes & Current Limits

- Only one reader should open `/dev/pwnagotchi-gps` (and its target `/dev/ttyUSBn`).
- The HAT plugin does **not** run `gpsd`, does **not** sync coordinates to Bettercap automatically, does **not** expose a JSON HTTP endpoint, and does **not** generate `.gps.json` sidecar files for handshakes. Build a small adapter plugin using `read_hat_gps()` above if you want handshake coordinate tagging.
- GPS PPS is wired to `GPIO6` (physical pin 31) via R22 on production boards; enabling Linux PPS / `chrony` time sync is optional and separate from this plugin.
