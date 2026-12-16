# Pwnagotchi HAT

**English** · [简体中文](README_CN.md)

Pwnagotchi HAT adds UPS battery power, dual-constellation GPS, an RTC with scheduled wake-up, dual-band Wi-Fi / Bluetooth, and a USB hub to the Raspberry Pi Zero family for portable and offline use.

> **Recommended setup:** **Raspberry Pi Zero 2 W** + **jayofelony Pwnagotchi `v2.9.5.8` 64-bit (`arm64`)**.

[Quick Start](#quick-start) · [Hardware & Assembly](#hardware-assembly) · [USB Modes & IP](#usb-modes) · [Daily Use](#daily-use) · [Manual Setup](#manual-setup) · [FAQ](#faq) · [Advanced Docs](#documentation-hub)

![Pwnagotchi HAT overview](image/pwnagotchi-hat-hero.jpg)

---

## Features & Compatibility

- **UPS Power**: 5V supply to the Raspberry Pi, simultaneous charging and operation, battery percentage/voltage on screen & web UI, and clean power-cut after software shutdown.
- **GPS Positioning**: GPS + BeiDou or GPS + GLONASS, active antenna support, and PPS output (`GPIO6`). Connected over internal USB serial (`/dev/pwnagotchi-gps`), leaving the Pi's hardware UART (`GPIO14/15`) free for a serial console.
- **Dual-Band Wi-Fi & Bluetooth**: Onboard M7921AU1 module supporting 2.4 GHz / 5 GHz Wi-Fi with external antenna connectors (Bluetooth uses onboard antenna).
- **4-Port USB Hub**: Two internal ports (GPS + wireless module) and two external ports (USB-A and USB-C, 1A combined limit; ≤ 500mA per port recommended).
- **RTC Clock**: Onboard PCF85063A with rechargeable backup battery for offline timekeeping and scheduled alarm power-on.

| Raspberry Pi Model | Verified Pwnagotchi Image Versions | USB Switching Mode |
| --- | --- | --- |
| **Raspberry Pi Zero 2 W (Recommended)** | **`2.9.5.8` 64-bit (demonstrated)**; also verified `2.9.5.6`, `2.9.5.5`, `2.9.5.4` (64-bit) | Native hardware OTG (no extra daemon needed) |
| Raspberry Pi Zero | `2.9.5.4` (32-bit); `2.9.5.6` (32-bit) | Independent USB daemon ([Zero USB Guide](docs/usb-zero-guide.md)) |
| Raspberry Pi Zero W | `2.9.5.4` (32-bit); `2.9.5.6` (32-bit) | Independent USB daemon ([Zero USB Guide](docs/usb-zero-guide.md)) |

All three models share the **same HAT MCU firmware**.

---

<a id="hardware-assembly"></a>

## Hardware Overview & Assembly

### Connectors, Buttons, and Indicators

The two USB-C ports serve different roles — connect them according to function:

| Port / Control | Function |
| --- | --- |
| **Power / OTG USB-C (`CHG-USB`)** | Power input & battery charging; connect to a computer in OTG mode (USB networking / SSH / Web); also used for MCU IAP firmware updates |
| **HUB Expansion USB-C / USB-A** | Connect USB peripherals in HUB mode (1A combined max; ≤ 500mA per port recommended) |
| **JST-PH Battery Port** | Connect a matching lithium battery pack or the optional 18650 battery board |
| **GPS / Wi-Fi Antenna Ports** | 1× active GPS antenna connector; 2× external Wi-Fi antenna connectors |
| **`PWR` Button** | Hold ~2 seconds and release to power on; hold ~2 seconds while running for **graceful safe shutdown** (MCU notifies the Pi over I²C, then cuts power after a configurable Flash-persisted delay, default 8 s) |
| **`USB` Button** | Hold and release to toggle HUB / OTG mode (~8 s transition); hold while powering on for [IAP firmware update](docs/iap-firmware-update.md) |
| **LED Indicators** | **Green**: power (blinks during shutdown countdown) · **Blue**: HUB mode · **Yellow**: OTG mode · **Red**: battery reverse-polarity warning (disconnect immediately!) |

![Pwnagotchi HAT rear connectors](image/board-02-annotated.jpg)
![Pwnagotchi HAT front connectors](image/board-01-annotated.jpg)

### Assembly Steps

> **Disconnect the battery and all USB cables before assembly.**

1. Align the HAT underneath the Raspberry Pi so the pogo pins match the Raspberry Pi pads cleanly, then fasten with the supplied screws.
2. Attach the GPS antenna and external Wi-Fi antennas (avoid pinching cables).
3. *(Optional)* Install a display on top of the Raspberry Pi according to the display's guide.
4. Connect a JST-PH lithium battery pack, or mount the optional **18650 battery board** underneath the HAT and insert a matching 18650 cell observing polarity.
5. Hold `PWR` for ~2 seconds and release to boot.

![Approximate assembly illustration](image/hardware-install-proview.jpg)
![HAT assembly side view](image/hat-install.jpg)
![Powering the HAT through the JST battery connector](image/battery-in.jpg)
![18650 battery installation](image/18650-install.jpg)
![IPEX (U.FL) antenna cable routing](image/pcie-board.jpg)

---

<a id="quick-start"></a>

## Quick Start (5 Minutes)

### Step 1: Flash Pwnagotchi & Enable USB Networking

1. Download `pwnagotchi-64bit-2.9.5.8.img.xz` from the [jayofelony Pwnagotchi v2.9.5.8 Release](https://github.com/jayofelony/pwnagotchi/releases/tag/v2.9.5.8) and flash it to a microSD card (for Zero / Zero W, pick a matching 32-bit image).
2. Open the microSD `bootfs` partition on your computer, back up `config.txt` (and `cmdline.txt` if editing), and verify USB OTG configuration:
   - In an effective `[all]` section of `config.txt`, confirm `dtoverlay=dwc2` (or `dtoverlay=dwc2,dr_mode=otg`) is present:
     ```ini
     [all]
     dtoverlay=dwc2
     ```
   - **On Pwnagotchi `v2.9.5.4+` (including `v2.9.5.8`):** USB networking is managed automatically by `rpi-usb-gadget` (`rpi-usb-gadget-ics.service`) — you do **not** need to add `modules-load=dwc2,g_ether` to `cmdline.txt`.
   - **Only on older legacy images without `rpi-usb-gadget`:** in `cmdline.txt` (must remain a **single line**), after `rootwait` add a space and `modules-load=dwc2,g_ether` (merging with any existing `modules-load=`).
3. Safely eject the card, boot the Pi, switch the HAT to **OTG mode (yellow LED)**, and connect **Power / OTG USB-C (`CHG-USB`)** to your computer with a data cable.
4. Log in over SSH (e.g., `ssh pi@10.12.194.1` on `v2.9.5.8` USB Gadget SHARED mode — see [USB IP Addresses](#usb-network-addresses)).

### Step 2: Choose Your Installation Method

The unified installer (`install.sh`) runs completely over **USB OTG SSH (no UART serial cable required)**. Because the repository directly bundles the `2.9.5.8` arm64 offline dependency pack and `IAP/` tools, `install.sh` automatically detects local offline packages (or online `apt`), backs up and updates `config.txt` and `/etc/pwnagotchi/config.toml` without overwriting existing settings, compiles the RTC overlay, installs `plugin/pwnagotchihat.py`, configures `/dev/pwnagotchi-gps` and `power-shutdown`, lets you choose the **PWR-button graceful shutdown listener** (`systemd` service by default, or plugin built-in), and optionally installs the **persistent native-`dwc2` MT7921 Bluetooth fix** plus Pwnagotchi's built-in `bt-tether` plugin.

| Scenario | Recommended Method |
| --- | --- |
| **Pi has internet access** (ICS / Wi-Fi) | **Option A (`git clone`)** — one command, includes offline deps & IAP tools, easy to update via `git pull` |
| **Download on PC, install offline on Pi (Easiest)** | **Option B (GitHub Direct ZIP)** — click **Code → Download ZIP** (`pwnagotchi_hat-main.zip`), already bundles `2.9.5.8` offline `.deb` packages and `IAP/` tools for 100% offline install |
| **Versioned release archive + SHA-256** | **Option C (GitHub Releases ZIP)** — download `PwnagotchiHat_Install_File.zip` or standalone IAP / dependency archives from [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) |

#### Option A: `git clone` on the Raspberry Pi (When Pi Has Internet)

Run in the **Raspberry Pi terminal**:

```bash
git clone --depth 1 https://github.com/hackergadgets/pwnagotchi_hat.git
cd pwnagotchi_hat
sudo bash ./install.sh
```

#### Option B: Direct GitHub ZIP (`Code → Download ZIP` — Works 100% Offline!)

1. Download [`pwnagotchi_hat-main.zip`](https://github.com/hackergadgets/pwnagotchi_hat/archive/refs/heads/main.zip) on your computer (or click **Code → Download ZIP** on [GitHub](https://github.com/hackergadgets/pwnagotchi_hat)) and transfer it to the Pi via SFTP. The repository directly includes `dependencies-2.9.5.8-trixie-arm64/` and `IAP/`, so **no Pi internet connection is required**.
2. Extract and run the installer on the **Raspberry Pi** (automatically detects and uses the bundled offline dependencies):

```bash
unzip pwnagotchi_hat-main.zip
cd pwnagotchi_hat-main
sudo bash ./install.sh
```

#### Option C: Versioned Release ZIP (With `SHA256SUMS.txt`)

1. On your computer, download [`PwnagotchiHat_Install_File.zip`](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest/download/PwnagotchiHat_Install_File.zip) from [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) (same contents as the repository plus versioned release checksums; standalone `PwnagotchiHat_IAP_Firmware_v3.zip` and `PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip` are also published there).
2. Transfer `PwnagotchiHat_Install_File.zip` to the Raspberry Pi via SFTP, then run:

```bash
unzip PwnagotchiHat_Install_File.zip
cd PwnagotchiHat_Install_File
sudo bash ./install.sh
```

*(For Simplified Chinese installer prompts, run `sudo bash ./install.sh --cn` or `sudo bash ./HG-install.sh`. Run `sudo bash ./install.sh --help` for advanced flags such as `--dry-run`, `--skip-config`, `--online`, `--offline`, or `--keep-onboard-wifi`.)*

### Step 3: Reboot & Verify

1. Confirm the reboot prompt at the end of `install.sh` (or run `sudo reboot`).
2. Open the HAT status page in your browser (replace the IP if yours differs):
   ```text
   http://10.12.194.1:8080/plugins/pwnagotchihat
   ```
3. Confirm battery percentage, voltage, and charging status appear. Switch to **HUB mode (blue LED)** to use the HAT's external dual-band Wi-Fi and outdoor GPS.

![Pwnagotchi HAT web power status page](image/web-data.png)

> **Optional first-time Pwnagotchi settings:** If you use an e-ink/LCD display or have not initialized `[main]` in `/etc/pwnagotchi/config.toml` yet, edit `sudo nano /etc/pwnagotchi/config.toml` to set `[ui.display]` (`rotation = 0`, distinct from the HAT plugin's `rotation = false` for battery/voltage cycling) and `[main]` (`name`, `whitelist`). Never duplicate existing TOML sections.

---

<a id="usb-modes"></a>

## USB Mode Switching & Connection

| Mode | LED | Use Case | Physical Connection |
| --- | --- | --- | --- |
| **HUB** | Blue | Onboard GPS, HAT Wi-Fi/Bluetooth, external USB devices | Peripherals on HUB USB-A / USB-C |
| **OTG** | Yellow | Connect to a computer/phone for USB networking, SSH, Web UI | Data cable on Power / OTG USB-C (`CHG-USB`) |

```mermaid
flowchart LR
    subgraph HUB_MODE["HUB Mode (Blue LED)"]
        PI_H["Raspberry Pi"] --> HUB_CHIP["HAT USB HUB"]
        HUB_CHIP --> RADIO["Wi-Fi / Bluetooth Module"]
        HUB_CHIP --> GPS_DEVICE["GPS (CH340)"]
        HUB_CHIP --> USB_A["HUB Expansion USB-A"]
        HUB_CHIP --> USB_C["HUB Expansion USB-C"]
    end
    subgraph OTG_MODE["OTG Mode (Yellow LED)"]
        PI_O["Raspberry Pi"] --> CHG["CHG-USB<br/>Power / OTG USB-C"]
        CHG --> COMPUTER["Computer / Phone<br/>USB Network, SSH, Web, ICS"]
    end
```

- Hold the **`USB`** button and release to switch modes. Both mode LEDs being on or off simultaneously indicates switching is in progress (**takes ~8 seconds**). Do not press repeatedly.
- Both modes share one USB data path: switching to **HUB disconnects USB SSH**; switching to **OTG disconnects GPS, HAT Wi-Fi/BT, and HUB peripherals**. Use a separate UART serial console (`GPIO14/15`) if you need uninterrupted terminal access during mode switches.

![Pwnagotchi HAT in HUB mode](image/hub-mode.jpg)
![Pwnagotchi HAT in USB-C mode](image/usb-c-mode.jpg)

<a id="usb-network-addresses"></a>

### USB Network IP Addresses & Fast Stable Internet Sharing (Zero UART)

On Pwnagotchi `v2.9.5.8` (Zero 2 W), you do **not** need a UART serial cable to configure SSH, internet sharing, or Bluetooth:

| Image / USB Network Setup | Raspberry Pi IP | Computer Adapter Setup |
| --- | --- | --- |
| 64-bit `v2.9.5.4+` (`rpi-usb-gadget` SHARED mode — **default, no ICS**) | `10.12.194.1/28` | Leave on **Automatic IP (DHCP)**; connect via `ssh pi@10.12.194.1` or `ssh pi@pwnagotchi.local` |
| Windows ICS enabled (`rpi-usb-gadget` CLIENT mode — **with internet**) | Assigned via DHCP (usually `192.168.137.x`) | Connect via `ssh pi@pwnagotchi.local` or find IP with PowerShell below |
| Legacy static USB config (`v2.9.5.3` / 32-bit) or Zero/Zero W HAT daemon | `10.0.0.2/24` | Manual `10.0.0.1` / `255.255.255.0`, Gateway/DNS blank |

#### Making Windows ICS Fast & Reliable Over OTG (No Serial Cable)

1. **Leave the Raspberry Pi RNDIS adapter on Automatic IP (DHCP)** — do not manually type a static IP on Windows when using `v2.9.5.8`.
2. In Windows **Network Connections (`ncpa.cpl`)**, open **Properties → Sharing** on your internet-connected Wi-Fi/Ethernet adapter, check **Allow other network users to connect...**, and select the **Raspberry Pi USB Remote NDIS Network Device** adapter.
3. Within ~5 seconds, `rpi-usb-gadget-ics.service` detects Windows DHCP (`192.168.137.1`) and automatically switches `usb0` from `10.12.194.1` to `192.168.137.x` with full Layer-3 internet + DNS (verified `ping 8.8.8.8` and 60+ Mbps downloads from Debian mirrors).
4. **Reconnect without guessing the new IP:** use `ssh pi@pwnagotchi.local` (mDNS is enabled by default), or run this one-liner in Windows PowerShell to read the exact IP immediately:
   ```powershell
   Get-NetNeighbor -AddressFamily IPv4 | Where-Object { $_.IPAddress -like '192.168.137.*' -and $_.State -ne 'Unreachable' }
   ```
5. **Windows 11 with WSL 2 / Docker / Hyper-V (Important Verified Fix):**
   - If `ncpa.cpl` sets the RNDIS adapter to `192.168.137.1`, yet the Pi never receives a `192.168.137.x` lease or cannot `ping 8.8.8.8`, Windows' `hns` (Host Network Service, used by WSL 2) is locking `SharedAccess` and preventing ICS DHCP (`UDP 67`) and NAT from starting.
   - **One-line fix:** ensure no active WSL session needs to stay open, then run in an **Administrator PowerShell**:
     ```powershell
     Stop-Service -Name hns, icssvc, SharedAccess -Force -ErrorAction SilentlyContinue; Start-Service SharedAccess
     ```
     Then return to `ncpa.cpl`, uncheck Sharing → OK, and re-check Sharing targeting the RNDIS adapter → OK. Within ~5 seconds the Pi acquires `192.168.137.x` with full internet access.
6. **Never run `sudo rpi-usb-gadget on` on Pwnagotchi HAT** — that command writes `dtoverlay=dwc2,dr_mode=peripheral`, which breaks HUB mode. Always keep `dtoverlay=dwc2` (or `dr_mode=otg`).
7. **Three alternatives with zero Windows ICS headaches:**
   - **First-time installation:** stay on default `10.12.194.1` (no ICS needed) and transfer either GitHub's direct **Code → Download ZIP** (`pwnagotchi_hat-main.zip`, which already bundles the offline dependency pack) or Releases' `PwnagotchiHat_Install_File.zip`.
   - **Zero-Admin SSH reverse proxy for `git` / `apt`:** if your computer already runs a local HTTP proxy (e.g., `127.0.0.1:7897`), connect with `ssh -R 7897:127.0.0.1:7897 pi@10.12.194.1`, then on the Pi run `export http_proxy=http://127.0.0.1:7897 https_proxy=http://127.0.0.1:7897` to use `git clone` and `sudo -E apt update` with zero ICS changes *(HTTP proxies forward HTTP/HTTPS only, not ICMP `ping`)*.
   - **Everyday internet & Web UI in HUB mode** (while capturing Wi-Fi handshakes on `wlan0mon`): use **Pwnagotchi's built-in `bt-tether` plugin** with your Android, iPhone, or Windows Bluetooth hotspot — see [MT7921 Bluetooth & `bt-tether` Guide](docs/bluetooth-lan-guide.md).
8. **HTTP `502 Bad Gateway` when opening `:8080` on Windows:** if your PC uses a system proxy, add `10.12.194.*`, `192.168.137.*`, `169.254.*`, and `*.local` to the proxy bypass list (or pass `--noproxy "*"` to `curl.exe`).

---

<a id="daily-use"></a>

## Daily Use: GPS, Safe Shutdown & RTC Alarm

### GPS Positioning

Attach the GPS antenna, switch to **HUB mode (blue LED)**, and place the device outdoors with a clear sky view:

- `-` on screen: waiting for first valid fix.
- Coordinates + altitude: live GPS fix acquired.
- Small clock icon after values: showing **last known** fix (stale or GPS disconnected; preserved across service restarts during the same boot, cleared after reboot/power-off).

![GPS data on the display](image/display-data1.jpg)

### Safe Shutdown (`PWR` Long-Press & `power-shutdown`)

#### 1. Physical `PWR` Button Graceful Shutdown (Default 8 s Delay, Flash-Persisted)

With the updated MCU firmware, holding the HAT's **`PWR`** button triggers a clean Linux shutdown before cutting power, protecting your SD card:

1. Hold **`PWR`** for ~**2 seconds** → the power LED fast-blinks to confirm;
2. The MCU sets I²C register `0x09 = 1`, pulls `Pi_INT` (`GPIO22`) low to notify the Raspberry Pi, and starts its non-blocking power-cut countdown (**default 8 real seconds**, slow-blinking at 1 Hz);
3. The Raspberry Pi immediately runs a graceful OS shutdown (`systemctl poweroff` / `pwnagotchi.shutdown()`, typically completing within 4–6 seconds on Zero 2 W);
4. When the countdown expires, the HAT cuts 5V and battery power (even if Linux is frozen or no listener is installed, the HAT still powers off reliably after the delay).

- **Two listener options (choose ONE during `install.sh`):**
  - **Standalone `systemd` service (Default / Recommended):** `pwnagotchihat-button-shutdown.service` polls `0x09` over I²C without claiming `GPIO22`, so it coexists cleanly with the plugin and **keeps working even when `pwnagotchi` is stopped**;
  - **Pwnagotchi plugin built-in listener:** set `button_shutdown_enabled = true` under `[main.plugins.pwnagotchihat]` in `/etc/pwnagotchi/config.toml` (no extra background service; active while Pwnagotchi runs).
  - Non-interactive installer flags: `--button-shutdown systemd` (or `plugin` / `skip`) and optional `--shutdown-delay <0..255>`.
- **Customize shutdown delay (persisted in MCU internal Flash across reboots, power-offs, and IAP upgrades):**
  ```bash
  # Option 1: Read or update via the helper CLI (0..255 real seconds)
  sudo pwnagotchihat-button-shutdown --get-delay
  sudo pwnagotchihat-button-shutdown --set-delay 10

  # Option 2: Write register 0x14 directly over I2C (e.g., 12 seconds; MCU persists after 200 ms idle)
  sudo i2cset -y 1 0x50 0x14 12 b
  ```
  *(In plugin mode, you can also set `button_shutdown_delay = 10` in `config.toml` so it syncs automatically on startup.)*

#### 2. Command-Line Safe Shutdown (`power-shutdown`)

You can also shut down cleanly from SSH at any time so the HAT cuts power after Linux finishes halting:

```bash
sudo power-shutdown          # Shut down immediately
sudo power-shutdown -s 300   # Wait 300 seconds, then shut down (Ctrl+C cancels during wait)
```

*(Use `-s` for delay seconds; `--seconds` is not implemented. To power back on, hold `PWR` for ~2 seconds and release.)*

### RTC Clock & Scheduled Power-On

Sync the RTC once your system clock is accurate:

```bash
date
sudo hwclock -w -f /dev/rtc0
```

Schedule automatic power-on in 5 minutes (300 seconds) and shut down immediately:

```bash
sudo rtcwake -m no -s 300 -d /dev/rtc0 && sudo power-shutdown
```

Keep the main battery or external USB power connected so the HAT can power the Raspberry Pi back on.

---

<a id="manual-setup"></a>

## Manual & Individual Feature Setup (Reference)

Skip this section if you already ran `sudo bash ./install.sh`. All commands below run inside the cloned/extracted repository directory:

- **Online dependencies (`2.9.5.8` arm64 / Debian 13 trixie):**
  ```bash
  sudo apt update
  sudo apt install -y python3 device-tree-compiler i2c-tools util-linux util-linux-extra \
    usbutils iproute2 kmod python3-smbus python3-smbus2 python3-serial python3-rpi-lgpio
  ```
  *(Do not install the conflicting `python3-rpi.gpio` alongside `python3-rpi-lgpio`.)*
- **Boot config (`/boot/firmware/config.txt` under `[all]`):**
  ```ini
  dtparam=i2c_arm=on
  dtoverlay=pcf85063a-custom
  dtoverlay=disable-wifi
  ```
- **Plugin only:** `sudo install -D -m 0644 ./plugin/pwnagotchihat.py /etc/pwnagotchi/custom-plugins/pwnagotchihat.py`
- **RTC overlay only:** `sudo dtc -@ -I dts -O dtb -o /boot/firmware/overlays/pcf85063a-custom.dtbo ./scripts/HG-pcf85063a.dts`
- **GPS udev rule only:** `sudo install -m 0644 ./scripts/99-pwnagotchi-gps.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=tty`
- **Shutdown command only:** `sudo install -m 0755 ./scripts/power-shutdown /usr/local/bin/`
- **Zero / Zero W USB daemon:** Follow [Zero / Zero W USB Guide](docs/usb-zero-guide.md), then run `sudo bash ./scripts/usb-zero/install-usb-daemon.sh`.

---

<a id="faq"></a>

## FAQ & Troubleshooting

| Symptom | Resolution |
| --- | --- |
| **Red reverse-polarity LED is on** | Disconnect power immediately, verify battery polarity and JST connector orientation, then reconnect. |
| **Plugin missing or Web page won't open** | Check `main.custom_plugins` matches where `pwnagotchihat.py` was installed (`/etc/pwnagotchi/custom-plugins` on `2.9.5.8`), ensure `enabled = true`, and check for duplicate TOML sections. |
| **Cannot connect over USB SSH** | Verify `config.txt` (`dtoverlay=dwc2` or `dr_mode=otg`), data-capable USB cable on `CHG-USB`, OTG mode (yellow LED), Windows RNDIS driver, and IP (`v2.9.5.4+` defaults to `10.12.194.1` / `pwnagotchi.local` without needing `g_ether` in `cmdline.txt`; legacy `v2.9.5.3` uses `10.0.0.2`). |
| **Windows ICS enabled (`192.168.137.1`) but Pi has no DHCP / no internet** | Common on Windows 11 with WSL 2 / Docker / Hyper-V because `hns` locks `SharedAccess`. Run `Stop-Service -Name hns, icssvc, SharedAccess -Force -ErrorAction SilentlyContinue; Start-Service SharedAccess` in Admin PowerShell, then re-toggle Sharing in `ncpa.cpl`. |
| **E-ink screen stuck on `BT:Init` after editing config** | Restarting `pwnagotchi` alone can desync it from `bettercap` (`127.0.0.1:8081`), freezing the initial frame under `ui.fps = 0`. Always restart both via `sudo systemctl restart bettercap pwnagotchi` (or `sudo reboot`). |
| **Browser gets `502 Bad Gateway` opening `:8080`** | A Windows system proxy is intercepting local/Bluetooth IPs. Add `10.12.194.*`, `192.168.137.*`, `169.254.*`, and `*.local` to the proxy bypass list. |
| **SSH disconnects when switching to HUB** | Expected — USB data path switches from OTG to HUB. Switch back to OTG or use a hardware UART console. |
| **GPS shows `-` / no fix** | Confirm HUB mode (blue LED), active antenna connected, move outdoors with open sky, and ensure no other service holds `/dev/pwnagotchi-gps`. |
| **Wi-Fi / Bluetooth unavailable** | Confirm HUB mode (blue LED) and antennas; verify `dtoverlay=disable-wifi` if using HAT Wi-Fi; check kernel/service logs. |
| **RTC time is wrong** | Set accurate system time first, then write it to RTC with `sudo hwclock -w -f /dev/rtc0`. |
| **Root disk 100% full (`No space left on device`)** | Check `df -h /` and `du -sh /etc/pwnagotchi/backups`. Pwnagotchi's `auto-backup` plugin can accumulate large archives; prune old backups in `/etc/pwnagotchi/backups` to restore free space. |

Inspect Pwnagotchi plugin logs:

```bash
sudo journalctl -u pwnagotchi -b -n 50 --no-pager
```

Need help? Open an issue on [GitHub Issues](https://github.com/hackergadgets/pwnagotchi_hat/issues) with your Raspberry Pi model, Pwnagotchi image version, current USB mode, and redacted logs (remove passwords and private GPS coordinates before posting).

---

<a id="documentation-hub"></a>

## Advanced Documentation

| Guide | English | 简体中文 |
| --- | --- | --- |
| **GPIO Pinout & I²C Register Reference** | [docs/gpio-and-i2c.md](docs/gpio-and-i2c.md) | [docs/gpio-and-i2c-cn.md](docs/gpio-and-i2c-cn.md) |
| **GPS Data Flow & Custom Plugin API** | [docs/gps-integration.md](docs/gps-integration.md) | [docs/gps-integration-cn.md](docs/gps-integration-cn.md) |
| **MCU IAP Firmware Update Tutorial** | [docs/iap-firmware-update.md](docs/iap-firmware-update.md) | [docs/iap-firmware-update-cn.md](docs/iap-firmware-update-cn.md) |
| **Raspberry Pi Zero / Zero W USB Daemon Guide** | [docs/usb-zero-guide.md](docs/usb-zero-guide.md) | [docs/usb-zero-guide-cn.md](docs/usb-zero-guide-cn.md) |
| **MT7921 Bluetooth PAN LAN Guide** | [docs/bluetooth-lan-guide.md](docs/bluetooth-lan-guide.md) | [docs/bluetooth-lan-guide-cn.md](docs/bluetooth-lan-guide-cn.md) |
| **Offline Dependency Bundle Details** | [docs/offline-deps.md](docs/offline-deps.md) | [docs/offline-deps-cn.md](docs/offline-deps-cn.md) |

---

## License & Open-Source Scope

- The Pwnagotchi plugin (`plugin/pwnagotchihat.py`), installation scripts, standalone button-shutdown daemon, device tree overlay source, configuration helpers, and documentation in this repository are licensed under the **[MIT License](LICENSE)**.
- The Linux kernel `btusb` patch and prebuilt module in `scripts/mt7921-bt-fix/` follow the Linux kernel's **GPL-2.0** license (see [`scripts/mt7921-bt-fix/README.md`](scripts/mt7921-bt-fix/README.md)).
- **Hardware schematics, PCB layouts, and MCU firmware source code are closed-source** and are not included in this repository. Precompiled MCU IAP firmware binaries (`.bin` / `.hex`) and the WCH flashing utility in [`IAP/`](IAP/) and [GitHub Releases](https://github.com/hackergadgets/pwnagotchi_hat/releases/latest) are provided solely for updating official Pwnagotchi HAT hardware.
