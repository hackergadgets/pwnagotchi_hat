#!/usr/bin/env python3
"""Safe, idempotent configuration helper for Pwnagotchi HAT.

Updates Raspberry Pi boot config.txt and /etc/pwnagotchi/config.toml with
automatic timestamped backups, duplicate-section protection, and --dry-run
support. Compatible with Python 3.8+ using only the standard library.
"""
import argparse
from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

try:
    import tomllib as _toml_parser
except ImportError:
    try:
        import tomli as _toml_parser
    except ImportError:
        try:
            import toml as _toml_parser
        except ImportError:
            _toml_parser = None


DEFAULT_PLUGIN_TOML_BLOCK = """\
[main.plugins.pwnagotchihat]
enabled = true                          # Enable the Pwnagotchi HAT plugin
rotation = false                        # Alternate between battery percentage and voltage
default_display = "percentage"          # Default display: percentage or voltage

# GPS settings
gps_enabled = true                      # Enable GPS serial collection
gps_display_enable = true               # Show latitude, longitude, and altitude on the display
gps_serial_port = "/dev/pwnagotchi-gps" # Stable GPS device alias (udev)
gps_baud_rate = 9600                    # GPS serial baud rate
gps_autodiscovery = true                # Search serial ports if the fixed path is unavailable
gps_reconnect_delay = 1.0               # Wait time before reconnecting after GPS disconnects (s)
gps_stale_timeout = 5.0                 # Mark data as historical after this many seconds without fix
gps_position_log = false                # Write precise coordinates to log

# Low-battery automatic shutdown settings
lowpower_shutdown = false               # Enable automatic shutdown at low battery
lowpower_shutdown_level = 10            # Trigger threshold (battery percentage)
lowpower_confirm_seconds = 15           # Duration below threshold before shutdown (s)
lowpower_shutdown_delay = 15            # MCU hard power-cut countdown (s)

# PWR-button graceful shutdown (set true ONLY if NOT using the systemd service)
button_shutdown_enabled = false         # Listen for HAT PWR-button I2C shutdown event (0x09=1)
# button_shutdown_delay = 8             # Optional: override MCU flash delay (0..255s, default 8s)
"""


def _backup_file(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = path.with_name(f"{path.name}.bak.{stamp}")
    counter = 1
    while backup.exists():
        backup = path.with_name(f"{path.name}.bak.{stamp}.{counter}")
        counter += 1
    shutil.copy2(path, backup)
    return backup


def _parse_boot_sections(lines):
    """Return list of (section_name_lower, line_index, stripped_line)."""
    section = None
    parsed = []
    header_re = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")
    for idx, raw in enumerate(lines):
        stripped = raw.strip()
        m = header_re.match(stripped)
        if m:
            section = m.group(1).strip().lower()
        parsed.append((section, idx, stripped))
    return parsed


def _normalize_boot_entry(line: str) -> str:
    """Strip inline comment and surrounding whitespace for comparison."""
    code = line.split("#", 1)[0].strip()
    return re.sub(r"\s*=\s*", "=", code)


def patch_boot_config(
    config_path: Path,
    disable_wifi: bool = False,
    disable_bt: bool = False,
    dry_run: bool = False,
):
    """Idempotently ensure HAT entries exist in an effective [all] section."""
    if not config_path.is_file():
        raise FileNotFoundError(f"Boot config not found: {config_path}")

    original = config_path.read_text(encoding="utf-8", errors="replace")
    newline = "\r\n" if "\r\n" in original else "\n"
    lines = original.splitlines()

    required = [
        ("dtparam=i2c_arm=on", re.compile(r"^dtparam=i2c_arm=(on|true|1)$", re.I)),
        ("dtoverlay=pcf85063a-custom", re.compile(r"^dtoverlay=pcf85063a-custom(\b|,|$)", re.I)),
    ]
    if disable_wifi:
        required.append(
            ("dtoverlay=disable-wifi", re.compile(r"^dtoverlay=disable-wifi(\b|,|$)", re.I))
        )
    if disable_bt:
        required.append(
            ("dtoverlay=disable-bt", re.compile(r"^dtoverlay=disable-bt(\b|,|$)", re.I))
        )

    parsed = _parse_boot_sections(lines)

    # Check entries that are active globally (before any section header or inside [all]).
    active_entries = []
    last_all_start = None
    last_all_end = None
    for section, idx, stripped in parsed:
        if section == "all":
            if last_all_start is None or (idx > 0 and parsed[idx - 1][0] != "all"):
                last_all_start = idx
            last_all_end = idx
        if section in (None, "all") and stripped and not stripped.startswith("#") and not stripped.startswith("["):
            active_entries.append(_normalize_boot_entry(stripped))

    missing = []
    for canonical, pattern in required:
        if not any(pattern.match(entry) for entry in active_entries):
            missing.append(canonical)

    if not missing:
        return {"changed": False, "added": [], "backup": None}

    new_lines = list(lines)
    if last_all_end is not None:
        insert_pos = last_all_end + 1
        # Insert right after the last non-empty line in the last [all] block.
        while insert_pos > last_all_start + 1 and not new_lines[insert_pos - 1].strip():
            insert_pos -= 1
        new_lines[insert_pos:insert_pos] = missing
    else:
        if new_lines and new_lines[-1].strip():
            new_lines.append("")
        new_lines.append("[all]")
        new_lines.extend(missing)

    updated = newline.join(new_lines) + newline
    backup = None
    if not dry_run:
        backup = _backup_file(config_path)
        config_path.write_text(updated, encoding="utf-8")

    return {"changed": True, "added": missing, "backup": str(backup) if backup else None}


def _has_hat_plugin_section(text: str) -> bool:
    """Detect whether [main.plugins.pwnagotchihat] is already configured."""
    if _toml_parser is not None:
        try:
            data = _toml_parser.loads(text)
            main = data.get("main") if isinstance(data, dict) else None
            plugins = main.get("plugins") if isinstance(main, dict) else None
            if isinstance(plugins, dict) and "pwnagotchihat" in plugins:
                return True
        except Exception:
            # Fall back to regex inspection if user's TOML has non-standard edits.
            pass

    header_re = re.compile(
        r"^\s*\[\s*main\.plugins\.pwnagotchihat(?:\.[^\]]+)?\s*\]\s*(?:#.*)?$",
        re.MULTILINE,
    )
    dotted_re = re.compile(
        r"^\s*main\.plugins\.pwnagotchihat\.[A-Za-z0-9_-]+\s*=",
        re.MULTILINE,
    )
    return bool(header_re.search(text) or dotted_re.search(text))


def patch_pwnagotchi_config(config_path: Path, dry_run: bool = False):
    """Idempotently ensure [main.plugins.pwnagotchihat] exists in config.toml."""
    existed = config_path.is_file()
    original = config_path.read_text(encoding="utf-8", errors="replace") if existed else ""

    if existed and _has_hat_plugin_section(original):
        return {
            "changed": False,
            "created": False,
            "preserved_existing": True,
            "backup": None,
        }

    block = DEFAULT_PLUGIN_TOML_BLOCK.strip() + "\n"
    if existed and original.strip():
        sep = "\n\n" if not original.endswith("\n\n") else ""
        if original.endswith("\n") and not original.endswith("\n\n"):
            sep = "\n"
        updated = original + sep + block
    else:
        updated = block

    if _toml_parser is not None:
        # Validate resulting TOML before writing to avoid corrupting Pwnagotchi startup.
        _toml_parser.loads(updated)

    backup = None
    if not dry_run:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        if existed:
            backup = _backup_file(config_path)
        config_path.write_text(updated, encoding="utf-8")

    return {
        "changed": True,
        "created": not existed,
        "preserved_existing": False,
        "backup": str(backup) if backup else None,
    }


def _has_bt_tether_section(text: str) -> bool:
    """Detect whether [main.plugins.bt-tether] is already configured."""
    if _toml_parser is not None:
        try:
            data = _toml_parser.loads(text)
            main = data.get("main") if isinstance(data, dict) else None
            plugins = main.get("plugins") if isinstance(main, dict) else None
            if isinstance(plugins, dict) and "bt-tether" in plugins:
                return True
        except Exception:
            pass
    header_re = re.compile(
        r"^\s*\[\s*main\.plugins\.(?:bt-tether|\"bt-tether\"|'bt-tether')(?:\.[^\]]+)?\s*\]\s*(?:#.*)?$",
        re.MULTILINE,
    )
    dotted_re = re.compile(
        r"^\s*main\.plugins\.(?:bt-tether|\"bt-tether\")\.[A-Za-z0-9_-]+\s*=",
        re.MULTILINE,
    )
    return bool(header_re.search(text) or dotted_re.search(text))


def patch_bt_tether_config(config_path: Path, mac: str = "", dry_run: bool = False):
    """Idempotently enable [main.plugins.bt-tether] in Pwnagotchi config.toml."""
    if mac and not re.match(r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$", mac):
        raise ValueError(f"Invalid Bluetooth MAC address: {mac}")

    existed = config_path.is_file()
    original = config_path.read_text(encoding="utf-8", errors="replace") if existed else ""

    if existed and _has_bt_tether_section(original):
        return {
            "changed": False,
            "created": False,
            "preserved_existing": True,
            "backup": None,
        }

    lines = [
        "[main.plugins.bt-tether]",
        "enabled = true",
        "auto_reconnect = true",
        "fast_dhcp = true",
    ]
    if mac:
        lines.append(f'mac = "{mac.upper()}"')
    block = "\n".join(lines) + "\n"

    if existed and original.strip():
        sep = "\n\n" if not original.endswith("\n\n") else ""
        if original.endswith("\n") and not original.endswith("\n\n"):
            sep = "\n"
        updated = original + sep + block
    else:
        updated = block

    if _toml_parser is not None:
        _toml_parser.loads(updated)

    backup = None
    if not dry_run:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        if existed:
            backup = _backup_file(config_path)
        config_path.write_text(updated, encoding="utf-8")

    return {
        "changed": True,
        "created": not existed,
        "preserved_existing": False,
        "backup": str(backup) if backup else None,
    }


def set_button_shutdown_config(
    config_path: Path,
    enabled: bool,
    delay=None,
    dry_run: bool = False,
):
    """Idempotently set button_shutdown_enabled (and optional delay) in [main.plugins.pwnagotchihat]."""
    if delay is not None and (type(delay) is not int or not 0 <= delay <= 255):
        raise ValueError("button_shutdown_delay must be an integer from 0 to 255")

    existed = config_path.is_file()
    if not existed or not _has_hat_plugin_section(
        config_path.read_text(encoding="utf-8", errors="replace")
    ):
        patch_pwnagotchi_config(config_path, dry_run=dry_run)
        if dry_run and not existed:
            return {"changed": True, "backup": None}

    original = config_path.read_text(encoding="utf-8", errors="replace")
    newline = "\r\n" if "\r\n" in original else "\n"
    lines = original.splitlines()

    header_re = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")
    target_start = None
    target_end = len(lines)
    for idx, line in enumerate(lines):
        m = header_re.match(line.strip())
        if m:
            sec = m.group(1).strip()
            if target_start is not None:
                target_end = idx
                break
            if sec == "main.plugins.pwnagotchihat":
                target_start = idx

    val_bool = "true" if enabled else "false"
    desired = [("button_shutdown_enabled", val_bool)]
    if delay is not None:
        desired.append(("button_shutdown_delay", str(delay)))

    new_lines = list(lines)
    changed = False

    if target_start is not None:
        sec_slice = new_lines[target_start + 1 : target_end]
        for key, val in desired:
            key_re = re.compile(rf"^(\s*){re.escape(key)}\s*=\s*([^#]*?)(#.*)?$")
            found = False
            for i, line in enumerate(sec_slice):
                m = key_re.match(line)
                if m:
                    found = True
                    comment = (" " + m.group(3).strip()) if m.group(3) else ""
                    replacement = f"{m.group(1)}{key} = {val}{comment}"
                    if line != replacement:
                        sec_slice[i] = replacement
                        changed = True
                    break
            if not found:
                insert_idx = len(sec_slice)
                while insert_idx > 0 and not sec_slice[insert_idx - 1].strip():
                    insert_idx -= 1
                sec_slice.insert(insert_idx, f"{key} = {val}")
                changed = True
        new_lines[target_start + 1 : target_end] = sec_slice
    else:
        # Dotted-key style config.toml fallback
        for key, val in desired:
            full_key = f"main.plugins.pwnagotchihat.{key}"
            key_re = re.compile(rf"^(\s*){re.escape(full_key)}\s*=\s*([^#]*?)(#.*)?$")
            found = False
            for i, line in enumerate(new_lines):
                m = key_re.match(line)
                if m:
                    found = True
                    comment = (" " + m.group(3).strip()) if m.group(3) else ""
                    replacement = f"{m.group(1)}{full_key} = {val}{comment}"
                    if line != replacement:
                        new_lines[i] = replacement
                        changed = True
                    break
            if not found:
                new_lines.append(f"{full_key} = {val}")
                changed = True

    if not changed:
        return {"changed": False, "backup": None}

    updated = newline.join(new_lines) + newline
    if _toml_parser is not None:
        _toml_parser.loads(updated)

    backup = None
    if not dry_run:
        backup = _backup_file(config_path)
        config_path.write_text(updated, encoding="utf-8")

    return {"changed": True, "backup": str(backup) if backup else None}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    boot_p = sub.add_parser("patch-boot", help="Patch Raspberry Pi boot config.txt")
    boot_p.add_argument("--config", type=Path, required=True, help="Path to config.txt")
    boot_p.add_argument(
        "--disable-wifi",
        action="store_true",
        help="Also add dtoverlay=disable-wifi for HAT external Wi-Fi",
    )
    boot_p.add_argument(
        "--disable-bt",
        action="store_true",
        help="Also add dtoverlay=disable-bt so hci0 is always the HAT MT7921 Bluetooth",
    )
    boot_p.add_argument("--dry-run", action="store_true", help="Preview without writing")

    toml_p = sub.add_parser("patch-pwnagotchi", help="Patch Pwnagotchi config.toml")
    toml_p.add_argument(
        "--config",
        type=Path,
        default=Path("/etc/pwnagotchi/config.toml"),
        help="Path to Pwnagotchi config.toml",
    )
    toml_p.add_argument("--dry-run", action="store_true", help="Preview without writing")

    bt_p = sub.add_parser("patch-bt-tether", help="Enable [main.plugins.bt-tether] in config.toml")
    bt_p.add_argument(
        "--config",
        type=Path,
        default=Path("/etc/pwnagotchi/config.toml"),
        help="Path to Pwnagotchi config.toml",
    )
    bt_p.add_argument("--mac", default="", help="Optional phone/PC Bluetooth MAC address")
    bt_p.add_argument("--dry-run", action="store_true", help="Preview without writing")

    btn_p = sub.add_parser(
        "set-button-shutdown",
        help="Set button_shutdown_enabled (and optional delay) in [main.plugins.pwnagotchihat]",
    )
    btn_p.add_argument(
        "--config",
        type=Path,
        default=Path("/etc/pwnagotchi/config.toml"),
        help="Path to Pwnagotchi config.toml",
    )
    btn_p.add_argument(
        "--enabled",
        choices=("true", "false"),
        required=True,
        help="Enable or disable plugin-side PWR-button graceful shutdown listener",
    )
    btn_p.add_argument(
        "--delay",
        type=int,
        default=None,
        help="Optional button_shutdown_delay in seconds (0..255)",
    )
    btn_p.add_argument("--dry-run", action="store_true", help="Preview without writing")

    args = parser.parse_args(argv)
    try:
        if args.command == "patch-boot":
            result = patch_boot_config(
                args.config,
                disable_wifi=args.disable_wifi,
                disable_bt=args.disable_bt,
                dry_run=args.dry_run,
            )
            if result["changed"]:
                action = "[DRY-RUN] Would add" if args.dry_run else "Added"
                print(f"{action} to {args.config}: {', '.join(result['added'])}")
                if result["backup"]:
                    print(f"Backup saved to: {result['backup']}")
            else:
                print(f"Boot config already up to date: {args.config}")
        elif args.command == "patch-pwnagotchi":
            result = patch_pwnagotchi_config(args.config, dry_run=args.dry_run)
            if result["changed"]:
                if result["created"]:
                    action = "[DRY-RUN] Would create" if args.dry_run else "Created"
                else:
                    action = "[DRY-RUN] Would append [main.plugins.pwnagotchihat] to" if args.dry_run else "Appended [main.plugins.pwnagotchihat] to"
                print(f"{action} {args.config}")
                if result["backup"]:
                    print(f"Backup saved to: {result['backup']}")
            else:
                print(f"Existing [main.plugins.pwnagotchihat] section preserved in: {args.config}")
        elif args.command == "patch-bt-tether":
            result = patch_bt_tether_config(args.config, mac=args.mac, dry_run=args.dry_run)
            if result["changed"]:
                action = "[DRY-RUN] Would enable [main.plugins.bt-tether] in" if args.dry_run else "Enabled [main.plugins.bt-tether] in"
                print(f"{action} {args.config}")
                if result["backup"]:
                    print(f"Backup saved to: {result['backup']}")
            else:
                print(f"Existing [main.plugins.bt-tether] section preserved in: {args.config}")
        elif args.command == "set-button-shutdown":
            result = set_button_shutdown_config(
                args.config,
                enabled=(args.enabled == "true"),
                delay=args.delay,
                dry_run=args.dry_run,
            )
            if result["changed"]:
                action = "[DRY-RUN] Would update" if args.dry_run else "Updated"
                print(
                    f"{action} button_shutdown_enabled={args.enabled} in {args.config}"
                )
                if result["backup"]:
                    print(f"Backup saved to: {result['backup']}")
            else:
                print(f"button_shutdown_enabled already {args.enabled} in: {args.config}")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
