# Raspberry Pi Zero / Zero W USB Mode Daemon Guide

[Back to README](../README.md) · [简体中文](usb-zero-guide-cn.md)

**For Raspberry Pi Zero / Zero W software USB role adaptation.**

> **Raspberry Pi Zero 2 W does NOT need this daemon.** All supported Raspberry Pi models share the same HAT universal autonomous MCU firmware (protocol version `3`). On Zero 2 W, hardware OTG/HUB switching works natively. On Zero / Zero W, this independent background daemon (`pwnagotchihat-usb.service`) reads MCU status over I²C and switches the Linux DWC2 role, RNDIS USB gadget, and static IP (`10.0.0.2/24`).

---

## 1. Two USB Modes

| Mode | Purpose | Effect |
| --- | --- | --- |
| **USB-C / Device (OTG)** | Connect HAT to a computer over USB networking | Windows detects Raspberry Pi RNDIS adapter; Pi default IP is `10.0.0.2/24` |
| **HUB / Host** | Use onboard GPS, external Wi-Fi/BT, and HUB ports | Peripherals enumerate; active USB-C SSH disconnects |

---

## 2. Prerequisites (Run via Independent UART Serial Console)

> **Important:** Use an **independent hardware UART serial console (`GPIO14/15`, 115200 8N1)** during setup, mode changes, or removal, because switching USB roles drops USB SSH.

1. Confirm dependencies and hardware state:
   ```bash
   command -v python3 dtc dtoverlay ip systemctl udevadm
   python3 -c 'import importlib.util; assert importlib.util.find_spec("smbus2") or importlib.util.find_spec("smbus")'
   sudo modprobe i2c-dev dwc2 libcomposite
   sudo systemctl start sys-kernel-config.mount
   sudo i2ctransfer -y 1 w1@0x50 0x19 r1
   ls -l /sys/bus/platform/drivers/dwc2/
   ```
   - `0x19` must return **`0x03`** (universal autonomous protocol v3 firmware).
   - The `dwc2` directory must list a bound `*.usb` controller.
2. Ensure `/boot/firmware/config.txt` (or `/boot/config.txt`) contains under `[all]`:
   ```ini
   [all]
   dtparam=i2c_arm=on
   dtoverlay=dwc2,dr_mode=otg
   enable_uart=1
   ```
3. Disable conflicting legacy USB networking setups (`g_ether` in `cmdline.txt`, `rpi-usb-gadget-ics.service`, or unknown `configfs` gadgets) before running the installer. The setup script refuses to overwrite unknown gadgets automatically.

---

## 3. Install the Daemon

From your cloned or extracted `pwnagotchi_hat` directory (via the **serial console**):

```bash
sudo bash ./scripts/usb-zero/install-usb-daemon.sh
```

*(Note: `sudo bash ./install.sh` also offers to run this automatically when it detects a Raspberry Pi Zero / Zero W.)*

On success, expect:

```text
INSTALLED: service enabled and active; MCU protocol=3
```

Check status and logs:

```bash
sudo systemctl status pwnagotchihat-usb --no-pager -l
sudo journalctl -u pwnagotchihat-usb -n 20 --no-pager
```

---

## 4. Switch to USB-C & Connect from Windows

1. Connect a data USB-C cable from `CHG-USB` to Windows and request USB-C mode (or press the physical `USB` button):
   ```bash
   sudo i2cset -y 1 0x50 0x12 0x01
   ```
   Wait ~**8 seconds** for the MCU physical transition plus Windows RNDIS enumeration.
2. On the Pi, verify `ip -br address show usb0` shows `10.0.0.2/24`.
3. On Windows, open IPv4 properties for **Raspberry Pi USB Remote NDIS Network Device** and set:
   - **IP address:** `10.0.0.1`
   - **Subnet mask:** `255.255.255.0`
   - **Default gateway / DNS:** leave blank
4. Connect from PowerShell:
   ```powershell
   ping 10.0.0.2
   ssh pi@10.0.0.2
   ```

To switch back to HUB mode by command: `sudo i2cset -y 1 0x50 0x12 0x00`.

---

## 5. Configuration (`/etc/pwnagotchihat-usb.conf`)

Back up before editing (`sudo cp -a /etc/pwnagotchihat-usb.conf /etc/pwnagotchihat-usb.conf.bak`). Always switch to HUB via serial before changing IP/MAC settings, restart `pwnagotchihat-usb`, then switch back to USB-C.

| Key | Default | Notes |
| --- | --- | --- |
| `max_speed` | `full-speed` | Validated 12 Mbps compatibility setting for device mode (does not throttle HUB peripherals) |
| `ipv4` | `10.0.0.2/24` | Match Windows adapter to the same subnet |
| `dev_addr` / `host_addr` | Empty | Auto-derived stably from Pi serial number |
| `overlay_dir` | `/usr/local/share/pwnagotchihat/overlays` | Leave unchanged |

---

## 6. Removal

Run from the **serial console** (USB SSH will disconnect):

```bash
sudo bash ./scripts/usb-zero/install-usb-daemon.sh --remove
```

The script backs up files to `/var/backups/pwnagotchihat-usb-setup.*`, requests HUB mode, stops/disables the service, and cleans up the gadget/overlay/IP without deleting Pwnagotchi settings.

---

## 7. Troubleshooting

| Symptom | Check |
| --- | --- |
| `0x19` does not return `0x03` | Verify I²C connection and ensure MCU runs APP v3 (`physical-iap` or autonomous v3) |
| Conflict with `g_ether` / `rpi-usb-gadget-ics` | Disable legacy gadget via serial console before installing |
| Adapter appears on Windows, ping fails | Verify `10.0.0.1/24` vs `10.0.0.2/24` and subnet conflicts |
| Log shows `USB preparation failed` | Inspect `sudo journalctl -u pwnagotchihat-usb -n 50 --no-pager`, resolve cause, and request mode again |
