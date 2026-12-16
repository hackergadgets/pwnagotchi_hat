"""Pwnagotchi HAT plugin: I2C UPS power telemetry, GPS collection, and safe shutdown.

Architecture overview:
  - HatIO: thread-safe I2C (0x50) and GPIO22 interrupt wrapper with a pending-close
    gate so plugin reloads never overlap hardware teardown.
  - PowerMonitor / LowPowerGuard: polls or reacts to GPIO22 interrupts, tracks
    sustained low-battery conditions, and optionally handles PWR-button shutdown
    events (register 0x09).
  - GPSManager / GPSFixCache: manages the CH340 USB GPS only while the HAT is in
    HUB mode (usb_mode == 0) and retains the last valid fix in RAM across restarts
    within the same Linux boot.
  - pwnagotchi_hat_Server / pwnagotchi_hat: lifecycle orchestration, e-ink display
    widgets, and the /plugins/pwnagotchihat status endpoint.
"""

from contextlib import nullcontext
from dataclasses import asdict, dataclass
from enum import Enum
import glob
import json
import logging
import math
import os
from pathlib import Path
import posixpath
import tempfile
import threading
import time
from typing import Any, Mapping, Optional, Tuple

from flask import abort, render_template_string
import RPi.GPIO as GPIO
import serial
import smbus

import pwnagotchi
import pwnagotchi.plugins as plugins
from pwnagotchi.ui.components import LabeledValue, Widget
import pwnagotchi.ui.fonts as fonts
from pwnagotchi.ui.view import BLACK

# ---------------------------------------------------------------------------
# Hardware paths, timing thresholds, and e-ink UI layout constants
# ---------------------------------------------------------------------------
GPS_STABLE_DEVICE = "/dev/pwnagotchi-gps"
GPS_BY_ID_GLOB = "/dev/serial/by-id/*"
GPS_FALLBACK_GLOB = "/dev/ttyUSB*"
GPS_RECONNECT_DELAY = 1.0
GPS_STATUS_POLL_INTERVAL = 1.0
GPS_POSITION_LOG_INTERVAL = 30.0
GPS_POWER_SNAPSHOT_MAX_AGE = 10.0
GPS_NMEA_ACTIVITY_TIMEOUT = 30.0
GPS_CACHE_PATH = "/run/pwnagotchihat/gps-last-fix.json"
GPS_BAUD_RATES = (4800, 9600, 19200, 38400, 57600, 115200)

HAT_IO_START_RECOVERY_TIMEOUT = 2.0
HAT_IO_PENDING_CLOSE_POLL_INTERVAL = 0.05

UI_BAT_ELEMENT = "pwnagotchihat_bat"
UI_CHARGING_ELEMENT = "pwnagotchihat_charging"
CHARGING_ICON_WIDTH = 7
CHARGING_ICON_HEIGHT = 10
CHARGING_ICON_BITMAP = (
    0b0011110,
    0b0111110,
    0b0111100,
    0b1111111,
    0b1111111,
    0b1111110,
    0b0011100,
    0b0011000,
    0b0110000,
    0b0100000,
)
CHARGING_ICON_SLOT_WIDTH = CHARGING_ICON_WIDTH
CHARGING_ICON_Y_OFFSET = 2
WAVESHARE_V4_BAT_POSITION = (169, 109)

UI_LATITUDE_ELEMENT = "pwnagotchihat_latitude"
UI_LONGITUDE_ELEMENT = "pwnagotchihat_longitude"
UI_ALTITUDE_ELEMENT = "pwnagotchihat_altitude"
UI_GPS_ELEMENTS = (
    UI_LATITUDE_ELEMENT,
    UI_LONGITUDE_ELEMENT,
    UI_ALTITUDE_ELEMENT,
)
UI_LATITUDE_ICON_ELEMENT = "pwnagotchihat_latitude_icon"
UI_LONGITUDE_ICON_ELEMENT = "pwnagotchihat_longitude_icon"
UI_ALTITUDE_ICON_ELEMENT = "pwnagotchihat_altitude_icon"
UI_GPS_ICON_ELEMENTS = (
    UI_LATITUDE_ICON_ELEMENT,
    UI_LONGITUDE_ICON_ELEMENT,
    UI_ALTITUDE_ICON_ELEMENT,
)
GPS_ICON_WIDTH = 7
GPS_ICON_HEIGHT = 7
GPS_ICON_GAP = 4
GPS_ICON_Y_OFFSET = 1
GPS_OLD_ICON_BITMAP = (
    0b0011100,
    0b0100010,
    0b1001001,
    0b1001101,
    0b1000001,
    0b0100010,
    0b0011100,
)
GPS_LAYOUT_X_OFFSET = 20
GPS_LAYOUT_Y_OFFSET = 10
GPS_ICON_BITMAPS = {
    UI_LATITUDE_ICON_ELEMENT: (
        0b0111110,
        0b1100011,
        0b1000001,
        0b1111111,
        0b1000001,
        0b1100011,
        0b0111110,
    ),
    UI_LONGITUDE_ICON_ELEMENT: (
        0b0111110,
        0b1101011,
        0b1001001,
        0b1001001,
        0b1001001,
        0b1101011,
        0b0111110,
    ),
    UI_ALTITUDE_ICON_ELEMENT: (
        0b0001000,
        0b0011100,
        0b0011100,
        0b0011100,
        0b0111110,
        0b1111111,
        0b1111111,
    ),
}


# ---------------------------------------------------------------------------
# E-ink UI widgets
# ---------------------------------------------------------------------------
class ChargingIcon(Widget):
    """Small monochrome bolt icon rendered left of the battery indicator."""
    def __init__(self, position, color=BLACK):
        super().__init__(position, color)
        self.value = False

    def draw(self, canvas, drawer):
        if not self.value:
            return
        x, y = self.xy
        for row in range(CHARGING_ICON_HEIGHT):
            bits = CHARGING_ICON_BITMAP[row]
            for column in range(CHARGING_ICON_WIDTH):
                if bits & (1 << (CHARGING_ICON_WIDTH - 1 - column)):
                    drawer.point((x + column, y + row), fill=self.color)


class GPSIcon(Widget):
    """7x7 monochrome icon drawn beside each GPS coordinate line."""
    def __init__(self, position, bitmap, color=BLACK):
        super().__init__(position, color)
        self.bitmap = bitmap

    def draw(self, canvas, drawer):
        x, y = self.xy
        for row, bits in enumerate(self.bitmap):
            for column in range(GPS_ICON_WIDTH):
                if bits & (1 << (GPS_ICON_WIDTH - 1 - column)):
                    drawer.point((x + column, y + row), fill=self.color)


class GPSLabeledValue(LabeledValue):
    """LabeledValue that appends a small clock badge when showing a retained fix."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.stale = False

    def draw(self, canvas, drawer):
        super().draw(canvas, drawer)
        if not self.stale or self.value == "-":
            return
        # LabeledValue places the value after a fixed five-pixel label advance.
        value_x = self.xy[0] + self.label_spacing + 5 * len(self.label)
        right = drawer.textbbox((value_x, self.xy[1]), self.value,
                                font=self.text_font)[2]
        GPSIcon((right + 3, self.xy[1] + GPS_ICON_Y_OFFSET),
                GPS_OLD_ICON_BITMAP, self.color).draw(canvas, drawer)


# ---------------------------------------------------------------------------
# Plugin configuration schema and validation
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PluginConfig:
    rotation_enabled: bool
    default_display: str
    gps_enabled: bool
    gps_display_enable: bool
    gps_serial_port: str
    gps_baud_rate: int
    gps_autodiscovery: bool
    gps_reconnect_delay: float
    gps_stale_timeout: float
    gps_position_log: bool
    lowpower_shutdown: bool
    lowpower_shutdown_level: int
    lowpower_confirm_seconds: float
    lowpower_shutdown_delay: int
    button_shutdown_enabled: bool = False
    button_shutdown_delay: Optional[int] = None


def _strict_bool(options, name, default, warnings, malformed_default=None):
    if name not in options:
        return default, True
    value = options[name]
    if type(value) is bool:
        return value, True
    warnings.append("%s must be a TOML boolean" % name)
    if malformed_default is not None:
        return malformed_default, False
    return default, False


def _bounded_number(options, name, default, minimum, maximum, integer, warnings):
    if name not in options:
        return default, True
    value = options[name]
    valid_type = (
        isinstance(value, int) and type(value) is not bool
    ) if integer else (
        isinstance(value, (int, float)) and type(value) is not bool
    )
    if valid_type and minimum <= value <= maximum:
        return (int(value) if integer else float(value)), True
    warnings.append("%s must be between %s and %s" % (name, minimum, maximum))
    return default, False


def _optional_bounded_int(options, name, minimum, maximum, warnings):
    """Return an optional bounded int, or None when omitted or invalid."""
    if name not in options:
        return None
    value = options[name]
    if (
        isinstance(value, int)
        and type(value) is not bool
        and minimum <= value <= maximum
    ):
        return int(value)
    warnings.append("%s must be between %s and %s" % (name, minimum, maximum))
    return None


def parse_plugin_config(raw_options: Mapping[str, Any]) -> Tuple[PluginConfig, tuple]:
    """Validate and normalize [main.plugins.pwnagotchihat] TOML options."""
    warnings = []
    if not hasattr(raw_options, "get"):
        warnings.append("plugin options must be a TOML table")
        raw_options = {}

    rotation, _ = _strict_bool(raw_options, "rotation", False, warnings)
    display = str(raw_options.get("default_display", "percentage")).lower()
    if display == "percent":
        display = "percentage"
    if display not in ("voltage", "percentage"):
        warnings.append("default_display must be voltage or percentage")
        display = "voltage"

    gps_enabled, _ = _strict_bool(
        raw_options, "gps_enabled", True, warnings, malformed_default=False
    )
    gps_display, _ = _strict_bool(
        raw_options, "gps_display_enable", True, warnings
    )
    gps_auto, _ = _strict_bool(
        raw_options, "gps_autodiscovery", True, warnings
    )
    gps_position_log, _ = _strict_bool(
        raw_options, "gps_position_log", False, warnings
    )

    gps_path = raw_options.get("gps_serial_port", GPS_STABLE_DEVICE)
    normalized_gps_path = (
        posixpath.normpath(gps_path) if isinstance(gps_path, str) else None
    )
    if not (
        normalized_gps_path is not None
        and posixpath.isabs(normalized_gps_path)
        and normalized_gps_path.startswith("/dev/")
    ):
        warnings.append("gps_serial_port must be an absolute /dev path")
        gps_path = GPS_STABLE_DEVICE
    else:
        gps_path = normalized_gps_path

    gps_baud = raw_options.get("gps_baud_rate", 9600)
    if not (
        isinstance(gps_baud, int)
        and type(gps_baud) is not bool
        and gps_baud in GPS_BAUD_RATES
    ):
        warnings.append("gps_baud_rate is unsupported")
        gps_baud = 9600

    reconnect, _ = _bounded_number(
        raw_options, "gps_reconnect_delay", 1.0, 1, 60, False, warnings
    )
    stale, _ = _bounded_number(
        raw_options, "gps_stale_timeout", 5.0, 2, 300, False, warnings
    )

    low_enabled, enabled_valid = _strict_bool(
        raw_options,
        "lowpower_shutdown",
        False,
        warnings,
        malformed_default=False,
    )
    low_level, level_valid = _bounded_number(
        raw_options, "lowpower_shutdown_level", 10, 1, 50, True, warnings
    )
    confirm, confirm_valid = _bounded_number(
        raw_options,
        "lowpower_confirm_seconds",
        15.0,
        5,
        300,
        False,
        warnings,
    )
    shutdown_delay, delay_valid = _bounded_number(
        raw_options,
        "lowpower_shutdown_delay",
        15,
        5,
        255,
        True,
        warnings,
    )
    if not all((enabled_valid, level_valid, confirm_valid, delay_valid)):
        low_enabled = False

    button_shutdown_enabled, _ = _strict_bool(
        raw_options,
        "button_shutdown_enabled",
        False,
        warnings,
        malformed_default=False,
    )
    button_shutdown_delay = _optional_bounded_int(
        raw_options, "button_shutdown_delay", 0, 255, warnings
    )

    return PluginConfig(
        rotation_enabled=rotation,
        default_display=display,
        gps_enabled=gps_enabled,
        gps_display_enable=gps_display,
        gps_serial_port=gps_path,
        gps_baud_rate=gps_baud,
        gps_autodiscovery=gps_auto,
        gps_reconnect_delay=reconnect,
        gps_stale_timeout=stale,
        gps_position_log=gps_position_log,
        lowpower_shutdown=low_enabled,
        lowpower_shutdown_level=low_level,
        lowpower_confirm_seconds=confirm,
        lowpower_shutdown_delay=shutdown_delay,
        button_shutdown_enabled=button_shutdown_enabled,
        button_shutdown_delay=button_shutdown_delay,
    ), tuple(warnings)


# ---------------------------------------------------------------------------
# Telemetry snapshots, NMEA GGA parser, and low-power shutdown guard
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PowerSnapshot:
    voltage: float
    charging: bool
    usb_mode: int
    soc: int
    adapter_present: bool
    observed_at: float


@dataclass(frozen=True)
class GPSFix:
    latitude: float
    longitude: float
    altitude_m: float
    satellites: int
    hdop: float
    utc_time: str
    received_at: float


class GPSFixCache:
    """Last known position in RAM, scoped to this Linux boot."""

    def __init__(self, path=None, *, boot_id=None):
        self.path = Path(path if path is not None else GPS_CACHE_PATH)
        if boot_id is None:
            try:
                boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            except OSError:
                pass
        self.boot_id = boot_id

    def load(self):
        if not self.boot_id:
            return None
        try:
            with self.path.open(encoding="utf-8") as handle:
                data = json.loads(handle.read(4096))
            if data.get("version") != 1 or data.get("boot_id") != self.boot_id:
                return None
            fix = GPSFix(**data["fix"])
            numbers = (fix.latitude, fix.longitude, fix.altitude_m,
                       fix.hdop, fix.received_at)
            if not all(type(v) in (int, float) and math.isfinite(v) for v in numbers):
                return None
            if not (-90 <= fix.latitude <= 90 and -180 <= fix.longitude <= 180
                    and fix.hdop >= 0 and fix.received_at >= 0
                    and type(fix.satellites) is int and 0 <= fix.satellites <= 99
                    and isinstance(fix.utc_time, str) and len(fix.utc_time) <= 32):
                return None
            return fix
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return None

    def save(self, fix):
        if not self.boot_id:
            return
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent,
                prefix=".gps-", delete=False,
            ) as handle:
                temporary = handle.name
                json.dump({"version": 1, "boot_id": self.boot_id, "fix": asdict(fix)},
                          handle, allow_nan=False)
            os.replace(temporary, self.path)
            temporary = None
        finally:
            if temporary is not None:
                os.unlink(temporary)


@dataclass(frozen=True)
class GGARecord:
    talker: str
    has_fix: bool
    fix: Optional[GPSFix]


def nmea_checksum(payload):
    checksum = 0
    for character in payload:
        checksum ^= ord(character)
    return checksum


def _parse_nmea_coordinate(
    value, hemisphere, degree_digits, limit, positive, negative
):
    if hemisphere not in (positive, negative):
        raise ValueError("invalid hemisphere")
    if not value or len(value) <= degree_digits:
        raise ValueError("invalid coordinate")
    degrees = int(value[:degree_digits])
    minutes = float(value[degree_digits:])
    if not 0.0 <= minutes < 60.0:
        raise ValueError("invalid coordinate minutes")
    result = degrees + minutes / 60.0
    if result > limit:
        raise ValueError("coordinate out of range")
    if hemisphere == negative:
        result = -result
    return result


def parse_nmea_gga(sentence, received_at):
    if not isinstance(sentence, str):
        return None
    sentence = sentence.strip()
    if not sentence.startswith("$") or "*" not in sentence:
        return None
    payload, checksum_text = sentence[1:].rsplit("*", 1)
    if len(checksum_text) != 2:
        return None
    try:
        expected = int(checksum_text, 16)
    except ValueError:
        return None
    if nmea_checksum(payload) != expected:
        return None

    fields = payload.split(",")
    if len(fields) < 15 or fields[0] not in ("GPGGA", "GNGGA"):
        return None
    try:
        fix_quality = int(fields[6])
    except (TypeError, ValueError):
        return None
    if not 0 <= fix_quality <= 8:
        return None
    if fix_quality == 0:
        return GGARecord(fields[0][:2], False, None)
    try:
        latitude = _parse_nmea_coordinate(
            fields[2], fields[3], 2, 90.0, "N", "S"
        )
        longitude = _parse_nmea_coordinate(
            fields[4], fields[5], 3, 180.0, "E", "W"
        )
        satellites = int(fields[7])
        hdop = float(fields[8])
        altitude = float(fields[9])
        if (
            not 0 <= satellites <= 99
            or not math.isfinite(hdop)
            or hdop < 0.0
            or not math.isfinite(altitude)
            or fields[10] != "M"
        ):
            raise ValueError("invalid GGA measurements")
    except (TypeError, ValueError):
        return None
    return GGARecord(
        talker=fields[0][:2],
        has_fix=True,
        fix=GPSFix(
            latitude=latitude,
            longitude=longitude,
            altitude_m=altitude,
            satellites=satellites,
            hdop=hdop,
            utc_time=fields[1],
            received_at=received_at,
        ),
    )


LOW_POWER_MAX_SAMPLE_GAP_SECONDS = 10.0


class LowPowerGuard:
    """Require sustained low battery without external power before shutting down."""
    def __init__(self, config, max_sample_gap=LOW_POWER_MAX_SAMPLE_GAP_SECONDS):
        self._lock = threading.Lock()
        self._config = config
        self._max_sample_gap = max_sample_gap
        self._started_at = None
        self._last_observed_at = None
        self._latched = False

    @property
    def latched(self):
        with self._lock:
            return self._latched

    def reconfigure(self, config):
        with self._lock:
            self._config = config
            self._started_at = None
            self._last_observed_at = None

    def observe(self, snapshot: Optional[PowerSnapshot]):
        with self._lock:
            if self._latched:
                return False
            eligible = (
                snapshot is not None
                and self._config.lowpower_shutdown
                and snapshot.soc < self._config.lowpower_shutdown_level
                and not snapshot.charging
                and not snapshot.adapter_present
            )
            if not eligible:
                self._started_at = None
                self._last_observed_at = None
                return False

            now = snapshot.observed_at
            if self._last_observed_at is not None and (
                now < self._last_observed_at
                or now - self._last_observed_at > self._max_sample_gap
            ):
                self._started_at = None
            self._last_observed_at = now
            if self._started_at is None:
                self._started_at = now
                return False
            if now - self._started_at < self._config.lowpower_confirm_seconds:
                return False

            self._latched = True
            return True

# ---------------------------------------------------------------------------
# HAT MCU I2C (0x50) and GPIO22 interrupt abstraction
# ---------------------------------------------------------------------------
HAT_ADDRESS = 0x50
HAT_SIGNATURE_REGISTER = 0x08
HAT_SIGNATURE = 0x6C
BUTTON_SHUTDOWN_EVENT_REGISTER = 0x09  # Read-only: 1 when PWR long-press requests OS shutdown
INTERRUPT_GPIO = 22                    # Active-low MCU notification pin (BCM22 / physical 15)
INTERRUPT_ACK_REGISTER = 0x15          # Write 0 to clear INT flag and release GPIO22
SHUTDOWN_ENABLE_REGISTER = 0x13        # Write 1 to arm MCU power-cut countdown
SHUTDOWN_DELAY_REGISTER = 0x14         # Shutdown delay in real seconds (0..255, flash-persisted)


class HardwareReadError(RuntimeError):
    pass


class PendingHatCloseError(RuntimeError):
    pass


class HatIO:
    """Thread-safe I2C + GPIO22 interface to the HAT MCU with ordered teardown."""
    _pending_close_lock = threading.Lock()
    _pending_close_condition = threading.Condition(_pending_close_lock)
    _pending_close_tokens = set()

    def __init__(self, bus, gpio, address=HAT_ADDRESS):
        with HatIO._pending_close_condition:
            if HatIO._pending_close_tokens:
                raise PendingHatCloseError(
                    "previous HAT I/O transaction is still closing"
                )
        self._bus = bus
        self._gpio = gpio
        self._address = address
        self._state_lock = threading.RLock()
        self._i2c_lock = threading.Lock()
        self._gpio_lock = threading.RLock()
        self._interrupt_enabled = False
        self._closed = False
        self._cleanup_started = False
        self._cleanup_complete = False
        self._bus_close_started = False
        self._bus_close_complete = False
        self._bus_close_error = None
        self._active_i2c = 0
        self._pending_close_token = object()

    @classmethod
    def wait_until_no_pending_close(cls, timeout, cancel_event=None):
        deadline = time.monotonic() + max(0.0, timeout)
        with cls._pending_close_condition:
            while cls._pending_close_tokens:
                if cancel_event is not None and cancel_event.is_set():
                    return False
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    return False
                cls._pending_close_condition.wait(
                    min(remaining, HAT_IO_PENDING_CLOSE_POLL_INTERVAL)
                )
            return cancel_event is None or not cancel_event.is_set()

    def _require_open(self):
        if self._closed:
            raise RuntimeError("HAT I/O is closed")

    def _begin_bus_close_if_idle(self):
        with self._state_lock:
            if (
                not self._closed
                or self._active_i2c
                or self._bus_close_started
            ):
                return None
            self._bus_close_started = True
            return self._bus

    def _close_bus(self, bus):
        try:
            bus.close()
        except Exception as error:
            with self._state_lock:
                self._bus_close_error = error
            raise
        finally:
            with self._state_lock:
                self._bus_close_complete = True

    def _close_bus_if_idle(self):
        bus = self._begin_bus_close_if_idle()
        if bus is None:
            return False
        self._close_bus(bus)
        return True

    def _finish_deferred_bus_close(self, bus):
        try:
            self._close_bus(bus)
        except Exception:
            logging.exception("[PwnagotchiHat] deferred I2C bus close failed")
        finally:
            self._release_pending_close_if_finished()

    def _defer_bus_close_if_idle(self):
        bus = self._begin_bus_close_if_idle()
        if bus is None:
            return False
        try:
            threading.Thread(
                target=self._finish_deferred_bus_close,
                args=(bus,),
                name="pwnagotchihat-i2c-close",
                daemon=True,
            ).start()
        except Exception:
            # A successful MCU write has already armed its cutoff timer.
            # Do not block its matching Linux shutdown on a failed finalizer
            # thread start; keep the pending-close gate until process teardown.
            logging.exception(
                "[PwnagotchiHat] unable to start deferred I2C bus close"
            )
            return False
        return True

    def _release_pending_close_if_finished(self):
        with self._state_lock:
            finished = (
                self._closed
                and self._cleanup_complete
                and not self._active_i2c
                and self._bus_close_complete
            )
        if finished:
            with HatIO._pending_close_condition:
                HatIO._pending_close_tokens.discard(
                    self._pending_close_token
                )
                HatIO._pending_close_condition.notify_all()

    def _run_i2c(self, operation, defer_bus_close=False):
        with self._i2c_lock:
            with self._state_lock:
                self._require_open()
                self._active_i2c += 1
            try:
                return operation()
            finally:
                with self._state_lock:
                    self._active_i2c -= 1
                try:
                    if defer_bus_close:
                        self._defer_bus_close_if_idle()
                    else:
                        self._close_bus_if_idle()
                except Exception:
                    logging.exception("[PwnagotchiHat] I2C bus close failed")
                finally:
                    self._release_pending_close_if_finished()

    def read_signature(self):
        return self._run_i2c(
            lambda: self._bus.read_byte_data(
                self._address, HAT_SIGNATURE_REGISTER
            )
        )

    def read_snapshot(self, observed_at):
        values = self._run_i2c(
            lambda: self._bus.read_i2c_block_data(self._address, 0x00, 6)
        )
        if len(values) != 6 or any(
            type(value) is not int or not 0 <= value <= 0xFF
            for value in values
        ):
            raise HardwareReadError("invalid power register block")
        high, low, charge_raw, usb_mode, soc, adapter_raw = values
        if charge_raw not in (0, 1):
            raise HardwareReadError("invalid charge status")
        if usb_mode not in (0, 1):
            raise HardwareReadError("invalid USB mode")
        if not 0 <= soc <= 100:
            raise HardwareReadError("invalid battery SOC")
        if adapter_raw not in (0, 1):
            raise HardwareReadError("invalid adapter status")
        return PowerSnapshot(
            voltage=((high << 8) | low) / 1000.0,
            charging=(charge_raw == 0),
            usb_mode=usb_mode,
            soc=soc,
            adapter_present=(adapter_raw == 1),
            observed_at=observed_at,
        )

    def enable_interrupt(self, callback):
        with self._gpio_lock:
            with self._state_lock:
                self._require_open()
            if self._interrupt_enabled:
                return
            try:
                self._gpio.setmode(self._gpio.BCM)
                self._gpio.setwarnings(False)
                self._gpio.setup(
                    INTERRUPT_GPIO,
                    self._gpio.IN,
                    pull_up_down=self._gpio.PUD_UP,
                )
                self._gpio.add_event_detect(
                    INTERRUPT_GPIO, self._gpio.FALLING, callback=callback
                )
                self._interrupt_enabled = True
            except Exception:
                self._gpio.cleanup(INTERRUPT_GPIO)
                raise

    def interrupt_asserted(self):
        with self._gpio_lock:
            with self._state_lock:
                self._require_open()
            return self._gpio.input(INTERRUPT_GPIO) == self._gpio.LOW

    def ack_interrupt(self):
        self._run_i2c(
            lambda: self._bus.write_byte_data(
                self._address, INTERRUPT_ACK_REGISTER, 0
            )
        )

    def read_button_shutdown_event(self):
        value = self._run_i2c(
            lambda: self._bus.read_byte_data(
                self._address, BUTTON_SHUTDOWN_EVENT_REGISTER
            )
        )
        return value == 1

    def write_shutdown_delay(self, delay_seconds):
        if type(delay_seconds) is not int or not 0 <= delay_seconds <= 255:
            raise ValueError("shutdown delay must be an integer from 0 to 255")
        self._run_i2c(
            lambda: self._bus.write_byte_data(
                self._address, SHUTDOWN_DELAY_REGISTER, delay_seconds
            )
        )

    def schedule_shutdown(self, delay_seconds):
        if type(delay_seconds) is not int or not 5 <= delay_seconds <= 255:
            raise ValueError("shutdown delay must be an integer from 5 to 255")

        def schedule():
            self._bus.write_byte_data(
                self._address, SHUTDOWN_DELAY_REGISTER, delay_seconds
            )
            self._bus.write_byte_data(
                self._address, SHUTDOWN_ENABLE_REGISTER, 1
            )
        self._run_i2c(schedule, defer_bus_close=True)

    def disable_interrupt(self):
        with self._gpio_lock:
            if not self._interrupt_enabled:
                return
            self._interrupt_enabled = False
            try:
                self._gpio.remove_event_detect(INTERRUPT_GPIO)
            finally:
                self._gpio.cleanup(INTERRUPT_GPIO)

    def quiesce(self):
        with HatIO._pending_close_condition:
            with self._state_lock:
                if self._closed:
                    return
                self._closed = True
                HatIO._pending_close_tokens.add(self._pending_close_token)

    def close(self):
        self.quiesce()
        with self._state_lock:
            if self._cleanup_started:
                return
            self._cleanup_started = True
        try:
            self.disable_interrupt()
        finally:
            with self._state_lock:
                self._cleanup_complete = True
            try:
                self._close_bus_if_idle()
            finally:
                self._release_pending_close_if_finished()


# ---------------------------------------------------------------------------
# Background workers: GPS serial manager and power monitor
# ---------------------------------------------------------------------------
class MonitorState(Enum):
    STARTING = "starting"
    READY = "ready"
    DEGRADED = "degraded"
    STOPPED = "stopped"


class KeyedLogLimiter:
    """Per-key monotonic rate limiter to keep recurring hardware warnings quiet."""
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._last = {}

    def allow(self, key, interval=30.0):
        now = self._clock()
        with self._lock:
            previous = self._last.get(key)
            if previous is not None and now - previous < interval:
                return False
            self._last[key] = now
            return True


@dataclass(frozen=True)
class GPSSnapshot:
    state: str
    device: Optional[str]
    fix: Optional[GPSFix]
    last_sentence_at: Optional[float]
    last_error: Optional[str]
    last_fix: Optional[GPSFix] = None


class GPSManager:
    """Collects NMEA GGA fixes only while the HAT is in HUB mode (usb_mode == 0)."""
    def __init__(
        self,
        config,
        *,
        snapshot_provider,
        serial_factory=serial.Serial,
        globber=glob.glob,
        path_exists=os.path.exists,
        realpath=os.path.realpath,
        monotonic=time.monotonic,
        log_limiter=None,
        fix_cache=None,
    ):
        self._config = config
        self._snapshot_provider = snapshot_provider
        self._serial_factory = serial_factory
        self._globber = globber
        self._path_exists = path_exists
        self._realpath = realpath
        self._clock = monotonic
        self._log_limiter = log_limiter or KeyedLogLimiter(monotonic)
        self._stop_event = threading.Event()
        self._serial_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._serial = None
        self._candidate_serial = None
        self._device = None
        self._fix = None
        self._fix_cache = fix_cache if fix_cache is not None else GPSFixCache()
        self._last_fix = self._fix_cache.load()
        self._last_sentence_at = None
        self._last_error = None
        self._state = "disabled" if not config.gps_enabled else "wait_hub"
        self._thread = None

    @property
    def state(self):
        with self._state_lock:
            return self._state

    def _set_state(self, state, error=None):
        with self._state_lock:
            self._state = state
            self._last_error = error

    def candidate_paths(self):
        paths = [self._config.gps_serial_port]
        if self._config.gps_autodiscovery:
            paths.extend(sorted(self._globber(GPS_BY_ID_GLOB)))
            paths.extend(sorted(self._globber(GPS_FALLBACK_GLOB)))
        result = []
        seen = set()
        for path in paths:
            if not path or not self._path_exists(path):
                continue
            resolved = self._realpath(path)
            if resolved in seen:
                continue
            seen.add(resolved)
            result.append(path)
        return tuple(result)

    def _warn(self, key, message, *args):
        if self._log_limiter.allow(key):
            logging.warning(message, *args)

    def _close_handle(self, serial_port):
        if serial_port is None or not getattr(serial_port, "is_open", True):
            return
        try:
            serial_port.close()
        except Exception as error:
            self._warn("gps-close", "[PwnagotchiHat] GPS close failed: %s", error)

    def _close_serial(self):
        with self._state_lock:
            self._fix = None
        with self._serial_lock:
            handles = (self._serial, self._candidate_serial)
            self._serial = None
            self._candidate_serial = None
            self._device = None
        seen = set()
        for serial_port in handles:
            if serial_port is None or id(serial_port) in seen:
                continue
            seen.add(id(serial_port))
            self._close_handle(serial_port)

    def _open_serial(self, path):
        return self._serial_factory(
            port=path,
            baudrate=self._config.gps_baud_rate,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            bytesize=serial.EIGHTBITS,
            timeout=1,
        )

    def _validate_candidate(self, path):
        try:
            serial_port = self._open_serial(path)
        except (serial.SerialException, OSError) as error:
            self._warn(
                "gps-open",
                "[PwnagotchiHat] GPS open failed for %s: %s",
                path,
                error,
            )
            return False

        with self._serial_lock:
            stopped = self._stop_event.is_set()
            if not stopped:
                self._candidate_serial = serial_port
        if stopped:
            self._close_handle(serial_port)
            return False

        deadline = self._clock() + 3.0
        try:
            while not self._stop_event.is_set() and self._clock() < deadline:
                if not self._gps_allowed(self._clock()):
                    return False
                line = serial_port.readline().decode("ascii", errors="ignore").strip()
                received_at = self._clock()
                if not self._gps_allowed(received_at):
                    return False
                record = parse_nmea_gga(line, received_at) if line else None
                if record is not None:
                    with self._serial_lock:
                        if self._stop_event.is_set():
                            return False
                        self._serial = serial_port
                        self._candidate_serial = None
                        self._device = path
                    self._accept_record(record, received_at)
                    return True
        except (serial.SerialException, OSError) as error:
            self._warn(
                "gps-validate-read",
                "[PwnagotchiHat] GPS validation read failed for %s: %s",
                path,
                error,
            )
            return False
        finally:
            with self._serial_lock:
                accepted = self._serial is serial_port
                if self._candidate_serial is serial_port:
                    self._candidate_serial = None
            if not accepted:
                self._close_handle(serial_port)

        self._warn(
            "gps-validation",
            "[PwnagotchiHat] no valid GGA from GPS candidate %s",
            path,
        )
        return False

    def _gps_allowed(self, now):
        snapshot = self._snapshot_provider()
        if snapshot is None:
            return False
        age = now - snapshot.observed_at
        return (
            snapshot.usb_mode == 0
            and 0.0 <= age <= GPS_POWER_SNAPSHOT_MAX_AGE
        )

    def _expire_fix(self, now):
        with self._state_lock:
            if (
                self._fix is not None
                and now - self._fix.received_at > self._config.gps_stale_timeout
            ):
                self._fix = None

    def _accept_record(self, record, received_at):
        with self._state_lock:
            self._last_sentence_at = received_at
            self._fix = record.fix
            if record.fix is not None:
                self._last_fix = record.fix
        if record.fix is not None:
            try:
                self._fix_cache.save(record.fix)
            except OSError as error:
                self._warn("gps-cache", "[PwnagotchiHat] GPS cache write failed: %s", error)

    def snapshot(self, now=None):
        now = self._clock() if now is None else now
        self._expire_fix(now)
        with self._serial_lock:
            device = self._device
        with self._state_lock:
            return GPSSnapshot(
                self._state,
                device,
                self._fix,
                self._last_sentence_at,
                self._last_error,
                self._last_fix,
            )

    def _enter_wait_hub(self):
        self._close_serial()
        self._set_state("wait_hub")
        return self._config.gps_reconnect_delay

    def _gps_activity_timed_out(self, now):
        with self._state_lock:
            last_sentence_at = self._last_sentence_at
        return (
            last_sentence_at is None
            or now < last_sentence_at
            or now - last_sentence_at
            > max(GPS_NMEA_ACTIVITY_TIMEOUT, self._config.gps_stale_timeout)
        )

    def step(self, now=None):
        try:
            now = self._clock() if now is None else now
            return self._step(now)
        except Exception as error:
            self._close_serial()
            if self._stop_event.is_set():
                self._set_state("stopped")
            else:
                self._warn(
                    "gps-unexpected",
                    "[PwnagotchiHat] GPS worker recovered from: %s",
                    error,
                )
                self._set_state("backoff", str(error))
            return self._config.gps_reconnect_delay

    def _step(self, now):
        self._expire_fix(now)
        if not self._config.gps_enabled:
            self._close_serial()
            self._set_state("disabled")
            return self._config.gps_reconnect_delay
        if not self._gps_allowed(now):
            return self._enter_wait_hub()

        with self._serial_lock:
            serial_port = self._serial
        if serial_port is None:
            self._set_state("discover")
            candidates = self.candidate_paths()
            if not candidates:
                self._warn(
                    "gps-missing",
                    "[PwnagotchiHat] no GPS serial candidate is present",
                )
            for path in candidates:
                if not self._gps_allowed(self._clock()):
                    return self._enter_wait_hub()
                self._set_state("validate_nmea")
                if self._validate_candidate(path):
                    self._set_state("active")
                    return 0.1
                if not self._gps_allowed(self._clock()):
                    return self._enter_wait_hub()
            self._set_state("backoff", "no validated GPS device")
            return self._config.gps_reconnect_delay

        if self._gps_activity_timed_out(now):
            self._warn(
                "gps-silent",
                "[PwnagotchiHat] GPS NMEA activity timed out",
            )
            self._close_serial()
            self._set_state("backoff", "GPS NMEA activity timed out")
            return self._config.gps_reconnect_delay

        try:
            line = serial_port.readline().decode("ascii", errors="ignore").strip()
            received_at = self._clock()
            if not self._gps_allowed(received_at):
                return self._enter_wait_hub()
            record = parse_nmea_gga(line, received_at) if line else None
            fix_to_log = None
            if record is not None:
                self._accept_record(record, received_at)
                fix_to_log = record.fix
            if (
                fix_to_log is not None
                and self._config.gps_position_log
                and self._log_limiter.allow(
                    "gps-position", GPS_POSITION_LOG_INTERVAL
                )
            ):
                logging.info(
                    "[PwnagotchiHat] GPS fix %.6f %.6f %.1fm",
                    fix_to_log.latitude,
                    fix_to_log.longitude,
                    fix_to_log.altitude_m,
                )
            self._set_state("active")
            return 0.1
        except (serial.SerialException, OSError) as error:
            self._warn("gps-read", "[PwnagotchiHat] GPS read failed: %s", error)
            self._close_serial()
            self._set_state("backoff", str(error))
            return self._config.gps_reconnect_delay

    def start(self):
        if not self._config.gps_enabled:
            self._set_state("disabled")
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run,
            name="pwnagotchihat-gps",
            daemon=True,
        )
        self._thread.start()

    def _run(self):
        while not self._stop_event.is_set():
            delay = max(self.step(self._clock()), 0.1)
            self._stop_event.wait(delay)
        self._set_state("stopped")

    def request_stop(self):
        self._stop_event.set()

    def close(self, timeout=2.0):
        self.request_stop()
        self._close_serial()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
            if thread.is_alive():
                logging.error("[PwnagotchiHat] GPS worker exit timed out")
        self._close_serial()
        self._set_state("stopped")


class PowerMonitor:
    """Probes the HAT over I2C, reacts to GPIO22 interrupts, and polls on fallback."""
    def __init__(
        self,
        hat_io,
        guard,
        *,
        on_snapshot,
        on_shutdown_decision,
        on_button_shutdown=None,
        button_shutdown_enabled=False,
        clock=time.monotonic,
        poll_interval=5.0,
        retry_wait=None,
        log_limiter=None,
    ):
        self._io = hat_io
        self._guard = guard
        self._on_snapshot = on_snapshot
        self._on_shutdown_decision = on_shutdown_decision
        self._on_button_shutdown = on_button_shutdown
        self._button_shutdown_enabled = bool(button_shutdown_enabled)
        self._clock = clock
        self._poll_interval = poll_interval
        self._stop_event = threading.Event()
        self._sample_event = threading.Event()
        self._retry_wait = retry_wait or self._stop_event.wait
        self._log_limiter = log_limiter or KeyedLogLimiter(clock)
        self._state_lock = threading.Lock()
        self._gpio_lock = threading.RLock()
        self._latest = None
        self._state = MonitorState.STARTING
        self._thread = None
        self._accepting_events = True
        self.gpio_available = False

    @property
    def state(self):
        with self._state_lock:
            return self._state

    def _set_state(self, state):
        with self._state_lock:
            self._state = state

    def latest(self):
        with self._state_lock:
            return self._latest

    def set_button_shutdown_enabled(self, enabled):
        with self._state_lock:
            self._button_shutdown_enabled = bool(enabled)

    def notify_gpio(self, channel=None):
        if self._accepting_events and not self._stop_event.is_set():
            self._sample_event.set()

    def request_stop(self):
        self._accepting_events = False
        self._stop_event.set()
        self._sample_event.set()

    def _configure_gpio(self):
        with self._gpio_lock:
            if self._stop_event.is_set():
                return
            try:
                self._io.enable_interrupt(self.notify_gpio)
                if self._stop_event.is_set():
                    self._io.disable_interrupt()
                    self.gpio_available = False
                    return
                self.gpio_available = True
            except Exception as error:
                self.gpio_available = False
                self._set_state(MonitorState.DEGRADED)
                if self._log_limiter.allow("gpio-degraded"):
                    logging.warning("[PwnagotchiHat] GPIO degraded: %s", error)

    def _read_with_retries(self):
        for attempt in range(3):
            if self._stop_event.is_set():
                return None
            try:
                return self._io.read_snapshot(self._clock())
            except (OSError, HardwareReadError, RuntimeError) as error:
                if self._stop_event.is_set():
                    return None
                if attempt < 2:
                    self._retry_wait(0.05)
                elif self._log_limiter.allow("power-read"):
                    logging.warning(
                        "[PwnagotchiHat] power snapshot failed: %s", error
                    )
        return None

    def _ack_with_retries(self):
        for attempt in range(3):
            if self._stop_event.is_set():
                return False
            try:
                self._io.ack_interrupt()
                return True
            except (OSError, RuntimeError) as error:
                if self._stop_event.is_set():
                    return False
                if attempt < 2:
                    self._retry_wait(0.05)
                elif self._log_limiter.allow("interrupt-ack"):
                    logging.warning(
                        "[PwnagotchiHat] interrupt ACK failed: %s", error
                    )
        return False

    def sample_once(self, *, ack_required):
        if self._stop_event.is_set():
            return None
        snapshot = self._read_with_retries()
        if self._stop_event.is_set():
            return snapshot
        if snapshot is None:
            with self._state_lock:
                self._latest = None
                self._state = MonitorState.DEGRADED
            self._guard.observe(None)
        else:
            with self._state_lock:
                self._latest = snapshot
                self._state = (
                    MonitorState.READY
                    if self.gpio_available
                    else MonitorState.DEGRADED
                )
            if self._stop_event.is_set():
                return snapshot
            self._on_snapshot(snapshot)
            if self._stop_event.is_set():
                return snapshot
            if self._guard.observe(snapshot) and not self._stop_event.is_set():
                self._on_shutdown_decision()

        if self._stop_event.is_set():
            return snapshot
        button_shutdown_triggered = False
        with self._state_lock:
            listen_button = self._button_shutdown_enabled
        if listen_button and self._on_button_shutdown is not None:
            reader = getattr(self._io, "read_button_shutdown_event", None)
            if callable(reader):
                try:
                    button_shutdown_triggered = bool(reader())
                except (OSError, RuntimeError) as error:
                    if self._log_limiter.allow("button-shutdown-read"):
                        logging.warning(
                            "[PwnagotchiHat] button shutdown event read failed: %s",
                            error,
                        )
        if ack_required and not self._ack_with_retries():
            self._set_state(MonitorState.DEGRADED)
        if button_shutdown_triggered and not self._stop_event.is_set():
            self._on_button_shutdown()
        return snapshot

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run,
            name="pwnagotchihat-power",
            daemon=True,
        )
        self._thread.start()

    def _probe(self):
        backoff = 1.0
        while not self._stop_event.is_set():
            try:
                signature = self._io.read_signature()
            except (OSError, RuntimeError) as error:
                if self._stop_event.is_set():
                    return False
                key = "hat-missing"
                message = "[PwnagotchiHat] HAT not found: %s"
                detail = error
            else:
                if signature == HAT_SIGNATURE:
                    return True
                key = "hat-signature"
                message = "[PwnagotchiHat] HAT signature mismatch: 0x%02x"
                detail = signature
            if self._log_limiter.allow(key):
                logging.warning(message, detail)
            if self._stop_event.wait(backoff):
                return False
            backoff = min(backoff * 2.0, 5.0)
        return False

    def _run(self):
        if not self._probe() or self._stop_event.is_set():
            self._set_state(MonitorState.STOPPED)
            return
        self._configure_gpio()
        if self._stop_event.is_set():
            self._set_state(MonitorState.STOPPED)
            return
        self._sample_event.set()
        while not self._stop_event.is_set():
            event_wakeup = self._sample_event.wait(self._poll_interval)
            self._sample_event.clear()
            if self._stop_event.is_set():
                break
            ack_required = event_wakeup
            try:
                ack_required = ack_required or self._io.interrupt_asserted()
            except Exception:
                self._set_state(MonitorState.DEGRADED)
            self.sample_once(ack_required=ack_required)
        self._set_state(MonitorState.STOPPED)

    def close(self, timeout=2.0):
        self.request_stop()
        try:
            with self._gpio_lock:
                self._io.disable_interrupt()
        except Exception:
            logging.exception("[PwnagotchiHat] GPIO unregister failed")
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
            if thread.is_alive():
                logging.error("[PwnagotchiHat] power worker exit timed out")
        self._set_state(MonitorState.STOPPED)


# ---------------------------------------------------------------------------
# Server lifecycle orchestration and Pwnagotchi plugin facade
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ServiceStatus:
    state: str
    model: Optional[str]
    power: Optional[PowerSnapshot]
    gps: Optional[GPSSnapshot]
    lowpower_enabled: bool
    lowpower_level: int
    lowpower_confirm_seconds: float
    shutdown_delay: int


class pwnagotchi_hat_Server:
    """Coordinates HatIO, PowerMonitor, LowPowerGuard, and GPSManager lifecycles."""
    def __init__(
        self,
        config,
        *,
        bus_factory=None,
        gpio=GPIO,
        serial_factory=serial.Serial,
        hat_io_factory=HatIO,
        monitor_factory=PowerMonitor,
        guard_factory=LowPowerGuard,
        gps_factory=GPSManager,
        system_shutdown=pwnagotchi.shutdown,
        clock=time.monotonic,
        retry_wait=None,
    ):
        self._config = config
        self._bus_factory = bus_factory or (lambda: smbus.SMBus(1))
        self._gpio = gpio
        self._serial_factory = serial_factory
        self._hat_io_factory = hat_io_factory
        self._monitor_factory = monitor_factory
        self._guard_factory = guard_factory
        self._gps_factory = gps_factory
        self._system_shutdown = system_shutdown
        self._clock = clock
        self._lifecycle_lock = threading.RLock()
        self._reconfigure_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._shutdown_cancelled = threading.Event()
        self._close_requested = threading.Event()
        self._retry_wait = retry_wait or self._shutdown_cancelled.wait
        self._close_complete = threading.Event()
        self._state = "created"
        self._io = None
        self._guard = None
        self._monitor = None
        self._gps = None
        self._shutdown_requested = False

    @property
    def config(self):
        with self._lifecycle_lock:
            return self._config

    @property
    def state(self):
        with self._lifecycle_lock:
            return self._state

    @property
    def ready(self):
        monitor = self._monitor
        return monitor is not None and monitor.state == MonitorState.READY

    def _on_snapshot(self, snapshot):
        return None

    def start(self):
        with self._lifecycle_lock:
            if self._state in ("starting", "running"):
                return
            if self._state in ("closing", "stopped"):
                raise RuntimeError("server cannot restart after close")
            self._state = "starting"
            self._close_complete.clear()
        try:
            io = self._create_hat_io_with_recovery()
            if io is None:
                return
            with self._lifecycle_lock:
                if (
                    self._state != "starting"
                    or self._close_requested.is_set()
                ):
                    abandoned_io = io
                else:
                    abandoned_io = None
                if abandoned_io is None:
                    self._io = io
                    guard = self._guard_factory(self._config)
                    self._guard = guard
                    monitor = self._monitor_factory(
                        io,
                        guard,
                        on_snapshot=self._on_snapshot,
                        on_shutdown_decision=self._request_shutdown,
                        on_button_shutdown=self._handle_button_shutdown,
                        button_shutdown_enabled=self._config.button_shutdown_enabled,
                        clock=self._clock,
                    )
                    self._monitor = monitor
                    self._sync_button_shutdown_delay(
                        io, self._config.button_shutdown_delay
                    )
                    monitor.start()
                    if self._config.gps_enabled:
                        gps = self._gps_factory(
                            self._config,
                            snapshot_provider=monitor.latest,
                            serial_factory=self._serial_factory,
                            monotonic=self._clock,
                        )
                        self._gps = gps
                        gps.start()
                    self._state = "running"
            if abandoned_io is not None:
                abandoned_io.close()
        except Exception:
            self.close()
            raise

    def _create_hat_io_with_recovery(self):
        deadline = time.monotonic() + HAT_IO_START_RECOVERY_TIMEOUT
        while True:
            remaining = deadline - time.monotonic()
            if not HatIO.wait_until_no_pending_close(
                max(0.0, remaining), self._close_requested
            ):
                if self._close_requested.is_set():
                    return None
                raise PendingHatCloseError(
                    "previous HAT I/O transaction did not close in time"
                )
            if self._close_requested.is_set():
                return None

            bus = self._bus_factory()
            try:
                return self._hat_io_factory(bus, self._gpio)
            except PendingHatCloseError:
                close_bus = getattr(bus, "close", None)
                if close_bus is not None:
                    close_bus()
                if time.monotonic() >= deadline:
                    raise
            except Exception:
                close_bus = getattr(bus, "close", None)
                if close_bus is not None:
                    close_bus()
                raise

    def status(self):
        with self._lifecycle_lock:
            monitor = self._monitor
            gps = self._gps
            config = self._config
            state = self._state
        if state == "running" and monitor is not None:
            monitor_state = getattr(monitor.state, "value", monitor.state)
            state = monitor_state if monitor_state else "degraded"
        return ServiceStatus(
            state=state,
            model="PwnagotchiHatV1" if monitor is not None else None,
            power=monitor.latest() if monitor is not None else None,
            gps=gps.snapshot() if gps is not None else None,
            lowpower_enabled=config.lowpower_shutdown,
            lowpower_level=config.lowpower_shutdown_level,
            lowpower_confirm_seconds=config.lowpower_confirm_seconds,
            shutdown_delay=config.lowpower_shutdown_delay,
        )

    def _request_shutdown(self):
        with self._shutdown_lock:
            with self._lifecycle_lock:
                if (
                    self._state != "running"
                    or self._shutdown_requested
                    or self._shutdown_cancelled.is_set()
                    or self._close_requested.is_set()
                ):
                    return
                self._shutdown_requested = True
                delay = self._config.lowpower_shutdown_delay
                io = self._io
        logging.warning(
            "[PwnagotchiHat] low-power shutdown requested; "
            "MCU cutoff delay is %ds",
            delay,
        )
        mcu_shutdown_scheduled = False
        if io is not None:
            for attempt in range(3):
                if not self._shutdown_still_valid(io):
                    return
                try:
                    io.schedule_shutdown(delay)
                    mcu_shutdown_scheduled = True
                    break
                except Exception as error:
                    if not self._shutdown_still_valid(io):
                        return
                    if attempt < 2:
                        if self._wait_for_shutdown_retry(0.1):
                            return
                    else:
                        logging.error(
                            "[PwnagotchiHat] MCU shutdown request failed: %s",
                            error,
                        )
        # A successful MCU write starts an irreversible cutoff timer. Its
        # matching Linux shutdown must still be requested during unload.
        if not mcu_shutdown_scheduled and not self._shutdown_still_valid(io):
            return
        try:
            self._system_shutdown()
        except Exception:
            logging.exception("[PwnagotchiHat] Linux shutdown request failed")

    def _sync_button_shutdown_delay(self, io, delay):
        if io is None or delay is None:
            return
        writer = getattr(io, "write_shutdown_delay", None)
        if not callable(writer):
            return
        try:
            writer(delay)
            logging.info(
                "[PwnagotchiHat] synced button shutdown delay to MCU flash: %ds",
                delay,
            )
        except Exception as error:
            logging.warning(
                "[PwnagotchiHat] failed to sync button_shutdown_delay (%ds): %s",
                delay,
                error,
            )

    def _handle_button_shutdown(self):
        with self._shutdown_lock:
            with self._lifecycle_lock:
                if (
                    self._state != "running"
                    or self._shutdown_requested
                    or self._shutdown_cancelled.is_set()
                    or self._close_requested.is_set()
                ):
                    return
                self._shutdown_requested = True
        logging.warning(
            "[PwnagotchiHat] HAT PWR button graceful shutdown requested via "
            "I2C (0x09=1); shutting down Linux now (MCU cutoff timer armed)"
        )
        try:
            self._system_shutdown()
        except Exception:
            logging.exception(
                "[PwnagotchiHat] Linux shutdown request failed after HAT button"
            )

    def _shutdown_still_valid(self, io):
        with self._lifecycle_lock:
            return (
                not self._shutdown_cancelled.is_set()
                and not self._close_requested.is_set()
                and self._state == "running"
                and self._io is io
            )

    def _wait_for_shutdown_retry(self, delay):
        if (
            self._shutdown_cancelled.is_set()
            or self._close_requested.is_set()
        ):
            return True
        return (
            bool(self._retry_wait(delay))
            or self._shutdown_cancelled.is_set()
            or self._close_requested.is_set()
        )

    def close(self, timeout=2.0):
        wait_for_owner = False
        self._close_requested.set()
        with self._reconfigure_lock:
            with self._lifecycle_lock:
                if self._state == "stopped":
                    return
                if self._state == "closing":
                    wait_for_owner = True
                else:
                    self._state = "closing"
                    self._shutdown_cancelled.set()
                    monitor = self._monitor
                    gps = self._gps
                    io = self._io
                    try:
                        request_stop = getattr(monitor, "request_stop", None)
                        if request_stop is not None:
                            request_stop()
                    except Exception:
                        logging.exception(
                            "[PwnagotchiHat] power monitor stop request failed"
                        )
                    try:
                        request_stop = getattr(gps, "request_stop", None)
                        if request_stop is not None:
                            request_stop()
                    except Exception:
                        logging.exception("[PwnagotchiHat] GPS stop request failed")
                    try:
                        quiesce = getattr(io, "quiesce", None)
                        if quiesce is not None:
                            quiesce()
                    except Exception:
                        logging.exception("[PwnagotchiHat] HAT I/O quiesce failed")
                    self._monitor = None
                    self._gps = None
                    self._guard = None
                    self._io = None
        if wait_for_owner:
            if not self._close_complete.wait(timeout):
                logging.error("[PwnagotchiHat] server close timed out")
            return
        try:
            if monitor is not None:
                monitor.close(timeout)
        except Exception:
            logging.exception("[PwnagotchiHat] power monitor close failed")
        try:
            if gps is not None:
                gps.close(timeout)
        except Exception:
            logging.exception("[PwnagotchiHat] GPS close failed")
        try:
            if io is not None:
                io.close()
        except Exception:
            logging.exception("[PwnagotchiHat] HAT I/O close failed")
        finally:
            with self._lifecycle_lock:
                self._state = "stopped"
            self._close_complete.set()

    @staticmethod
    def _gps_runtime_key(config):
        return (
            config.gps_enabled,
            config.gps_serial_port,
            config.gps_baud_rate,
            config.gps_autodiscovery,
            config.gps_reconnect_delay,
            config.gps_stale_timeout,
            config.gps_position_log,
        )

    def reconfigure(self, config):
        with self._reconfigure_lock:
            with self._lifecycle_lock:
                if self._close_requested.is_set() or self._state in (
                    "closing", "stopped"
                ):
                    return
                old_config = self._config
                self._config = config
                if self._state != "running":
                    return
                guard = self._guard
                monitor = self._monitor
                old_gps = self._gps
                gps_changed = (
                    self._gps_runtime_key(old_config)
                    != self._gps_runtime_key(config)
                    or (config.gps_enabled and old_gps is None)
                )
                if gps_changed:
                    self._gps = None
            guard.reconfigure(config)
            setter = getattr(monitor, "set_button_shutdown_enabled", None)
            if callable(setter):
                setter(config.button_shutdown_enabled)
            if config.button_shutdown_delay != old_config.button_shutdown_delay:
                self._sync_button_shutdown_delay(
                    self._io, config.button_shutdown_delay
                )
            if not gps_changed:
                return
            if old_gps is not None:
                old_gps.close(2.0)

            if self._close_requested.is_set():
                return

            new_gps = None
            try:
                if config.gps_enabled:
                    new_gps = self._gps_factory(
                        config,
                        snapshot_provider=monitor.latest,
                        serial_factory=self._serial_factory,
                        monotonic=self._clock,
                    )
            except Exception:
                logging.exception("[PwnagotchiHat] GPS reconfigure failed")
                if new_gps is not None:
                    new_gps.close(2.0)
                return

            with self._lifecycle_lock:
                still_current = (
                    not self._close_requested.is_set()
                    and self._state == "running"
                    and self._gps_runtime_key(self._config)
                    == self._gps_runtime_key(config)
                )
                if still_current and new_gps is not None:
                    try:
                        new_gps.start()
                    except Exception:
                        logging.exception(
                            "[PwnagotchiHat] GPS reconfigure start failed"
                        )
                    else:
                        self._gps = new_gps
                        new_gps = None
            if new_gps is not None:
                try:
                    new_gps.close(2.0)
                except Exception:
                    logging.exception(
                        "[PwnagotchiHat] GPS reconfigure cleanup failed"
                    )


WEB_STATUS_TEMPLATE = """
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>PwnagotchiHat Status</title></head>
<body>
  <h1>PwnagotchiHat Status</h1>
  <table>
    <tr><th>State</th><td>{{ state }}</td></tr>
    <tr><th>Model</th><td>{{ model }}</td></tr>
    <tr><th>Battery</th><td>{{ soc }}</td></tr>
    <tr><th>Voltage</th><td>{{ voltage }}</td></tr>
    <tr><th>Power source</th><td>{{ power_source }}</td></tr>
    <tr><th>USB mode</th><td>{{ usb_mode }}</td></tr>
    <tr><th>Low-power shutdown</th><td>{{ lowpower }}</td></tr>
    <tr><th>GPS state</th><td>{{ gps_state }}</td></tr>
    <tr><th>GPS device</th><td>{{ gps_device }}</td></tr>
    <tr><th>GPS position</th><td>{{ gps_position_status }}</td></tr>
    <tr><th>Latitude</th><td>{{ latitude }}</td></tr>
    <tr><th>Longitude</th><td>{{ longitude }}</td></tr>
    <tr><th>Altitude</th><td>{{ altitude }}</td></tr>
  </table>
</body>
</html>
"""


class pwnagotchi_hat(plugins.Plugin):
    """Pwnagotchi plugin entry point exposing e-ink widgets and Web status page."""
    __author__ = "jayofelony"
    __version__ = "1.2"
    __license__ = "GPL3"
    __description__ = "PwnagotchiHat power and GPS plugin"
    LINE_SPACING = 10
    LABEL_SPACING = 0
    SERVER_FACTORY = pwnagotchi_hat_Server

    def __init__(self):
        self._agent = None
        self.options = {}
        self.ps = None
        self._config = parse_plugin_config({})[0]
        self._lifecycle_lock = threading.RLock()
        self._unloading = False
        self._ui = None
        self._ui_elements = set()
        self._gps_widgets = {}
        self._last_gps_frame = None
        self._gps_refresh_stop = threading.Event()
        self._gps_refresh_thread = None
        self._rotation_index = 0
        self._next_rotation = 0.0
        self._log_limiter = KeyedLogLimiter()

    @staticmethod
    def _options_from_config(config):
        if not isinstance(config, Mapping):
            return {}
        main = config.get("main", {}) or {}
        if not isinstance(main, Mapping):
            return {}
        plugins_config = main.get("plugins", {}) or {}
        if not isinstance(plugins_config, Mapping):
            return {}
        options = plugins_config.get("pwnagotchihat", {}) or {}
        return options if isinstance(options, Mapping) else {}

    def _log_config_issues(self, issues):
        for issue in issues:
            if self._log_limiter.allow("config:%s" % issue):
                logging.warning("[PwnagotchiHat] config: %s", issue)

    def on_loaded(self):
        config, issues = parse_plugin_config(self.options)
        self._log_config_issues(issues)
        with self._lifecycle_lock:
            if self._unloading:
                return
            existing = self.ps
            self._config = config
            if existing is not None:
                existing.reconfigure(config)
                return
            server = type(self).SERVER_FACTORY(config)
            self.ps = server
        try:
            server.start()
            self._start_gps_refresh()
        except Exception:
            logging.exception("[PwnagotchiHat] plugin start failed")
            with self._lifecycle_lock:
                if self.ps is server:
                    self.ps = None
            try:
                server.close()
            except Exception:
                logging.exception(
                    "[PwnagotchiHat] partial startup cleanup failed"
                )

    def on_config_changed(self, config):
        raw_options = self._options_from_config(config)
        new_config, issues = parse_plugin_config(raw_options)
        self._log_config_issues(issues)
        with self._lifecycle_lock:
            if self._unloading:
                return
            self.options = raw_options
            self._config = new_config
            server = self.ps
            ui = self._ui
            if server is not None:
                server.reconfigure(new_config)
        if ui is not None:
            self._sync_ui_elements(ui)
        self._start_gps_refresh()

    def on_unload(self, ui):
        with self._lifecycle_lock:
            if self._unloading:
                return
            self._unloading = True
            self._gps_refresh_stop.set()
            server = self.ps
            self.ps = None
            owned_ui = self._ui
            self._ui = None
            refresh_thread = self._gps_refresh_thread
        if refresh_thread is not None and refresh_thread is not threading.current_thread():
            refresh_thread.join(2.0)
        if server is not None:
            try:
                server.close(2.0)
            except Exception:
                logging.exception("[PwnagotchiHat] server unload failed")
        ui_to_remove = ui if ui is not None else owned_ui
        if ui_to_remove is not None:
            self._remove_ui_elements(ui_to_remove)

    def on_ready(self, agent):
        self._agent = agent
        self._start_gps_refresh()

    def on_internet_available(self, agent):
        self._agent = agent

    def _start_gps_refresh(self):
        with self._lifecycle_lock:
            if (self._unloading or self.ps is None or self._agent is None
                    or not self._gps_ui_wanted()
                    or not callable(getattr(self._ui, "update", None))
                    or self._gps_refresh_thread is not None):
                return
            self._gps_refresh_thread = threading.Thread(
                target=self._gps_refresh_loop, name="pwnagotchihat-gps-ui", daemon=True)
            self._gps_refresh_thread.start()

    def _gps_refresh_loop(self):
        while not self._gps_refresh_stop.wait(GPS_STATUS_POLL_INTERVAL):
            try:
                self._refresh_gps_ui()
            except Exception as error:
                if self._log_limiter.allow("gps-ui-refresh"):
                    logging.warning("[PwnagotchiHat] GPS display refresh failed: %s", error)

    def _refresh_gps_ui(self):
        with self._lifecycle_lock:
            ui, server = self._ui, self.ps
            if self._unloading or not self._gps_ui_wanted() or ui is None or server is None:
                return
        frame = self._gps_frame(server.status())
        with self._lifecycle_lock:
            if (self._unloading or ui is not self._ui or server is not self.ps
                    or frame == self._last_gps_frame):
                return
        # update() takes the UI lock then calls on_ui_update; do not hold our lock.
        try:
            ui.update(force=True)
        except Exception:
            with self._lifecycle_lock:
                self._last_gps_frame = None
            raise

    @staticmethod
    def _display_fix(gps):
        if gps is None:
            return None, False
        fix = gps.fix or gps.last_fix
        return fix, fix is not None and gps.fix is None

    @classmethod
    def _gps_frame(cls, status):
        fix, stale = cls._display_fix(status.gps if status is not None else None)
        return (("-", "-", "-") if fix is None else (
            "%.3f" % fix.latitude, "%.3f" % fix.longitude, "%.1fm" % fix.altitude_m
        )), stale

    def _gps_ui_wanted(self):
        return self._config.gps_enabled and self._config.gps_display_enable

    @staticmethod
    def _battery_positions(ui):
        is_waveshare_v4 = getattr(ui, "is_waveshare_v4", None)
        if callable(is_waveshare_v4) and is_waveshare_v4():
            bat_position = WAVESHARE_V4_BAT_POSITION
        else:
            bat_position = (int(ui.width() / 2) + 15, 0)
        return (
            bat_position,
            (
                bat_position[0] - CHARGING_ICON_SLOT_WIDTH,
                bat_position[1] + CHARGING_ICON_Y_OFFSET,
            ),
        )

    # Default (lat, lon, alt) coordinates per display model before global offset.
    _GPS_DISPLAY_PRESETS = (
        ("is_waveshare_v2", ((127, 74), (122, 84), (127, 94))),
        ("is_waveshare_v1", ((130, 70), (125, 80), (130, 90))),
        ("is_waveshare2in7", ((6, 120), (1, 135), (6, 150))),
        ("is_inky", ((127, 60), (122, 70), (127, 80))),
        ("is_waveshare144lcd", ((67, 73), (62, 83), (67, 93))),
        ("is_dfrobot_v2", ((127, 74), (122, 84), (127, 94))),
    )
    _GPS_DEFAULT_POSITIONS = ((127, 61), (122, 71), (127, 81))

    def _gps_positions(self, ui):
        try:
            parts = [
                int(value.strip())
                for value in str(self.options["position"]).split(",")
            ]
            if len(parts) != 2:
                raise ValueError("position requires x,y")
            line_spacing = int(
                self.options.get("linespacing", self.LINE_SPACING)
            )
            positions = (
                (parts[0] + 5, parts[1]),
                (parts[0], parts[1] + line_spacing),
                (parts[0] + 5, parts[1] + 2 * line_spacing),
            )
        except (KeyError, TypeError, ValueError):
            positions = self._GPS_DEFAULT_POSITIONS
            for predicate_name, preset in self._GPS_DISPLAY_PRESETS:
                if getattr(ui, predicate_name)():
                    positions = preset
                    break
        return tuple(
            (
                position[0] + GPS_LAYOUT_X_OFFSET,
                position[1] + GPS_LAYOUT_Y_OFFSET,
            )
            for position in positions
        )

    @staticmethod
    def _gps_icon_positions(value_positions):
        icon_x = min(position[0] for position in value_positions)
        icon_x -= GPS_ICON_WIDTH + GPS_ICON_GAP
        return tuple(
            (icon_x, position[1] + GPS_ICON_Y_OFFSET)
            for position in value_positions
        )

    def _add_owned_element(self, ui, name, element):
        if name in self._ui_elements:
            return
        ui.add_element(name, element)
        self._ui_elements.add(name)

    def _remove_owned_element(self, ui, name):
        if name not in self._ui_elements:
            return
        try:
            ui.remove_element(name)
        except KeyError:
            pass
        self._ui_elements.discard(name)
        self._gps_widgets.pop(name, None)
        if name in UI_GPS_ELEMENTS:
            self._last_gps_frame = None

    @staticmethod
    def _ui_structure_lock(ui):
        return getattr(ui, "_lock", None) or nullcontext()

    def _sync_ui_elements(self, ui):
        with self._ui_structure_lock(ui), self._lifecycle_lock:
            if not self._unloading and ui is self._ui:
                self._sync_ui_elements_locked(ui)

    def _sync_ui_elements_locked(self, ui):
        if not self._gps_ui_wanted():
            for name in UI_GPS_ELEMENTS + UI_GPS_ICON_ELEMENTS:
                self._remove_owned_element(ui, name)
            return
        latitude_pos, longitude_pos, altitude_pos = self._gps_positions(ui)
        icon_positions = self._gps_icon_positions(
            (latitude_pos, longitude_pos, altitude_pos)
        )
        icon_definitions = (
            (
                UI_LATITUDE_ICON_ELEMENT,
                GPS_ICON_BITMAPS[UI_LATITUDE_ICON_ELEMENT],
                icon_positions[0],
            ),
            (
                UI_LONGITUDE_ICON_ELEMENT,
                GPS_ICON_BITMAPS[UI_LONGITUDE_ICON_ELEMENT],
                icon_positions[1],
            ),
            (
                UI_ALTITUDE_ICON_ELEMENT,
                GPS_ICON_BITMAPS[UI_ALTITUDE_ICON_ELEMENT],
                icon_positions[2],
            ),
        )
        for name, bitmap, position in icon_definitions:
            self._add_owned_element(
                ui,
                name,
                GPSIcon(position=position, bitmap=bitmap, color=BLACK),
            )
        definitions = (
            (UI_LATITUDE_ELEMENT, "lat:", latitude_pos),
            (UI_LONGITUDE_ELEMENT, "long:", longitude_pos),
            (UI_ALTITUDE_ELEMENT, "alt:", altitude_pos),
        )
        for name, label, position in definitions:
            if name in self._ui_elements:
                continue
            element = GPSLabeledValue(
                color=BLACK, label=label, value="-", position=position,
                label_font=fonts.Small, text_font=fonts.Small,
                label_spacing=self.LABEL_SPACING,
            )
            self._add_owned_element(
                ui, name, element,
            )
            self._gps_widgets[name] = element
            self._last_gps_frame = None

    def _remove_ui_elements(self, ui):
        with self._ui_structure_lock(ui), self._lifecycle_lock:
            for name in tuple(self._ui_elements):
                self._remove_owned_element(ui, name)

    def on_ui_setup(self, ui):
        with self._ui_structure_lock(ui), self._lifecycle_lock:
            if self._unloading:
                return
            self._ui = ui
            bat_position, charging_icon_position = self._battery_positions(ui)
            self._add_owned_element(
                ui,
                UI_CHARGING_ELEMENT,
                ChargingIcon(
                    position=charging_icon_position,
                    color=BLACK,
                ),
            )
            self._add_owned_element(
                ui,
                UI_BAT_ELEMENT,
                LabeledValue(
                    color=BLACK,
                    label="BAT",
                    value="-",
                    position=bat_position,
                    label_font=fonts.Bold,
                    text_font=fonts.Medium,
                ),
            )
            self._sync_ui_elements_locked(ui)
        self._start_gps_refresh()

    def on_ui_update(self, ui):
        with self._lifecycle_lock:
            if self._unloading:
                return
            self._update_ui(ui)

    def _update_ui(self, ui):
        server = self.ps
        status = server.status() if server is not None else None
        if status is None or status.state not in ("ready", "running"):
            if self._log_limiter.allow("service-not-ready"):
                logging.warning(
                    "[PwnagotchiHat] service state is %s",
                    "missing" if status is None else status.state,
                )
        power = status.power if status is not None else None
        if power is None:
            battery_value = "-"
            charging_value = False
        else:
            if self._config.rotation_enabled:
                if time.monotonic() >= self._next_rotation:
                    self._rotation_index = (self._rotation_index + 1) % 2
                    self._next_rotation = time.monotonic() + 5.0
                display = (
                    "voltage" if self._rotation_index == 0 else "percentage"
                )
            else:
                display = self._config.default_display
            battery_value = (
                "%.1fV" % power.voltage
                if display == "voltage"
                else "%d%%" % power.soc
            )
            charging_value = bool(power.adapter_present)
        if UI_BAT_ELEMENT in self._ui_elements:
            ui.set(UI_BAT_ELEMENT, battery_value)
        if UI_CHARGING_ELEMENT in self._ui_elements:
            ui.set(UI_CHARGING_ELEMENT, charging_value)

        values, stale = self._gps_frame(status)
        for name, value in zip(UI_GPS_ELEMENTS, values):
            if name in self._ui_elements:
                self._gps_widgets[name].stale = stale
                ui.set(name, value)
        self._last_gps_frame = values, stale

    @staticmethod
    def _format_power_source(power):
        if power is None:
            return "-"
        if power.adapter_present:
            return "external"
        return "charging" if power.charging else "battery"

    @staticmethod
    def _format_lowpower(status):
        if status is None or not status.lowpower_enabled:
            return "disabled"
        return "enabled below %d%% for %.0fs; cutoff delay %ds" % (
            status.lowpower_level,
            status.lowpower_confirm_seconds,
            status.shutdown_delay,
        )

    def _web_context(self):
        with self._lifecycle_lock:
            server = self.ps
        status = server.status() if server is not None else None
        power = status.power if status is not None else None
        gps = status.gps if status is not None else None
        fix, stale = self._display_fix(gps)
        return {
            "state": status.state if status is not None else "not-loaded",
            "model": status.model if status is not None else "unavailable",
            "soc": "-" if power is None else "%d%%" % power.soc,
            "voltage": "-" if power is None else "%.3fV" % power.voltage,
            "power_source": self._format_power_source(power),
            "usb_mode": "-" if power is None else ("HUB" if power.usb_mode == 0 else "OTG"),
            "lowpower": self._format_lowpower(status),
            "gps_state": "disabled" if gps is None else gps.state,
            "gps_device": "-" if gps is None or gps.device is None else gps.device,
            "gps_position_status": (
                "unavailable" if fix is None else ("last known" if stale else "current")
            ),
            "latitude": "-" if fix is None else "%.6f" % fix.latitude,
            "longitude": "-" if fix is None else "%.6f" % fix.longitude,
            "altitude": "-" if fix is None else "%.1fm" % fix.altitude_m,
        }

    def on_webhook(self, path, request):
        if request.method != "GET":
            return "Method Not Allowed", 405, {"Allow": "GET"}
        if path not in (None, "", "/"):
            abort(404)
        try:
            return render_template_string(WEB_STATUS_TEMPLATE, **self._web_context())
        except Exception:
            logging.exception("[PwnagotchiHat] Web status failed")
            return "PwnagotchiHat status unavailable", 500
