# Pwnagotchi: MT7921 Bluetooth Fix & Built-in `bt-tether` Guide (Native `dwc2`, Zero UART)

[Back to README](../README.md) · [简体中文](bluetooth-lan-guide-cn.md)

This guide enables the HAT's onboard **MT7921 (`0e8d:7961`) Bluetooth** on **Raspberry Pi Zero 2 W** and connects it directly to **Pwnagotchi's built-in `bt-tether` plugin** (for Android, iPhone, or Windows Bluetooth tethering) — **without a UART serial cable and without breaking HAT HUB ↔ OTG switching**:

- **Preserves native `dwc2` HUB ↔ OTG switching:** Never switches to `dwc_otg`; switching between HUB (Wi-Fi / Bluetooth / GPS) and OTG (USB SSH / Web) works cleanly in both directions.
- **Persistent across reboots:** Installs the patched 22 KB `btusb.ko.xz` into `/lib/modules/$(uname -r)/updates/` (leaving the stock kernel module untouched).
- **Zero UART required:** Complete the entire installation and first-time phone/PC pairing using only **USB OTG SSH (`10.12.194.1`)** + the HAT's `USB` button.
- **Verified baseline:** Raspberry Pi Zero 2 W + jayofelony Pwnagotchi `2.9.5.8` 64-bit (`arm64`), kernel `6.18.39+rpt-rpi-v8`, BlueZ 5.82. Verified across cold boot, `bt-tether` Web UI (`/plugins/bt-tether`), `l2ping` (0% loss), concurrent `mt7921u` (`wlan0mon`) + GPS, and full HUB → OTG → HUB round trips.

---

## 1. Install the Persistent Native-`dwc2` MT7921 Fix (Over OTG SSH)

### Option A: During Main Installation (Recommended)

Simply run `sudo bash ./install.sh` over USB OTG SSH (`ssh pi@10.12.194.1`) and answer **`Y`** when asked to install the **MT7921 Bluetooth fix** and enable **`bt-tether`**. On official `v2.9.5.8` (`6.18.39+rpt-rpi-v8`), the bundled 22 KB prebuilt module installs offline in under 1 second!

### Option B: Standalone Install / Custom Kernel / Remove

Run inside the repository directory over OTG SSH:

```bash
# Automatic offline install for stock v2.9.5.8 kernel (6.18.39+rpt-rpi-v8):
sudo bash ./scripts/mt7921-bt-fix/install-mt7921-bt-fix.sh --auto --disable-onboard-bt

# Or build from kernel-matching btusb.c + headers on another kernel version:
sudo bash ./scripts/mt7921-bt-fix/install-mt7921-bt-fix.sh \
  --source-dir /path/to/matching-btusb-source \
  --disable-onboard-bt

# Revert cleanly to the untouched stock btusb module at any time:
sudo bash ./scripts/mt7921-bt-fix/install-mt7921-bt-fix.sh --remove
```

`--disable-onboard-bt` adds `dtoverlay=disable-bt` under `[all]` in `/boot/firmware/config.txt` so `hci0` is always the HAT's MT7921 Bluetooth controller.

---

## 2. Connect Using Pwnagotchi's Built-in `bt-tether` Plugin (Zero UART)

Pwnagotchi `v2.9.5.8` ships a redesigned **`bt-tether`** plugin with a built-in Web UI (`/plugins/bt-tether`), automatic `KeyboardDisplay` passkey confirmation, `fast_dhcp`, and automatic reconnect.

Because MT7921 Bluetooth runs in **HUB mode** (when USB OTG SSH is disconnected), use our zero-UART one-shot helper once to pair your first phone or Windows PC:

1. Find your **phone's or Windows PC's Bluetooth MAC address** (e.g., `AA:BB:CC:DD:EE:FF`).
2. While connected over **USB OTG SSH**, arm the one-shot pairing helper:
   ```bash
   sudo bash ./scripts/mt7921-bt-fix/bt-pair-on-hub.sh AA:BB:CC:DD:EE:FF MyPhone
   sudo reboot
   ```
   *(This safely enables `[main.plugins.bt-tether]` in `/etc/pwnagotchi/config.toml` and schedules a self-cleaning one-shot pairing trigger.)*
3. On your phone (or Windows PC):
   - Turn **ON Bluetooth** and keep the **Bluetooth settings screen open** (discoverable).
   - Enable **Bluetooth Tethering** (Android: *Settings → Hotspot & tethering → Bluetooth tethering*; iPhone: *Personal Hotspot ON*; Windows: *Mobile Hotspot → Share over Bluetooth*).
4. Make sure the HAT is in **HUB mode (blue LED)** (after reboot it boots into HUB mode automatically).
5. Within ~30 seconds, a **6-digit pairing popup** appears on your phone/PC — tap **Pair** (the Pi auto-confirms on its side!).
6. Wait ~15 seconds: `bt-tether` trusts your device, connects Bluetooth NAP, acquires a DHCP IP (`bnep0`), removes the one-shot helper, and displays **`BT` + IP address** right on the Pwnagotchi screen!

### Daily Management via Browser (`/plugins/bt-tether`)

Once connected over Bluetooth tethering (in **HUB mode** while `wlan0mon` captures handshakes):

- Open the Pwnagotchi Web UI: `http://<BT_IP>:8080/`
- Open the HAT Power & GPS page: `http://<BT_IP>:8080/plugins/pwnagotchihat`
- Open the built-in Bluetooth manager: **`http://<BT_IP>:8080/plugins/bt-tether`** (scan/pair additional devices, disconnect, or run the built-in internet connectivity test)
- SSH over Bluetooth: `ssh pi@<BT_IP>`

After every future reboot — or whenever you switch **HUB → OTG** for USB SSH and switch back **OTG → HUB** — `bt-tether` automatically reconnects to your trusted phone/PC!

### `config.toml` Reference (`[main.plugins.bt-tether]`)

```toml
[main.plugins.bt-tether]
enabled = true
auto_reconnect = true
fast_dhcp = true
mac = "AA:BB:CC:DD:EE:FF"   # Preferred paired device MAC (optional)
```

> **Important:** After editing `/etc/pwnagotchi/config.toml`, always run `sudo systemctl restart bettercap pwnagotchi` (or `sudo reboot`). Do **not** restart `pwnagotchi` alone — it can lose sync with `bettercap` (`127.0.0.1:8081`), leaving the Waveshare e-ink display frozen on the initial `BT:Init` frame when `ui.fps = 0`.

### Windows 10/11 Bluetooth Tethering & Local Management (Verified Workflow)

In addition to Android and iPhone hotspots, you can connect the Pi directly to a Windows 10/11 PC over Bluetooth PAN while keeping the HAT in **HUB mode** (with MT7921 5 GHz Wi-Fi monitoring and GPS active):

1. **Find your Windows Bluetooth PAN MAC address** in PowerShell:
   ```powershell
   Get-NetAdapter | Where-Object { $_.InterfaceDescription -like 'Bluetooth Device (Personal Area Network)*' } |
     Format-Table Name, MacAddress, Status -AutoSize
   ```
   Replace `-` with `:` (e.g., `58:02:05:B4:AC:37`) when passing it to `bt-pair-on-hub.sh` or setting `mac` in `config.toml`.
2. **Enable Windows Bluetooth Tethering (activates the Bluetooth NAP role):**
   - Open **Settings → Network & internet → Mobile hotspot**, turn it **On**, and enable sharing over **Bluetooth**.
   - To provide **full Layer-3 DHCP (`192.168.137.x`) + internet access** over Bluetooth, share your active internet adapter to **Bluetooth Network Connection** in `ncpa.cpl`. *(On Windows 11 PCs with WSL 2 / Docker where `hns` locks `SharedAccess` or throws `0x80040201`, run `Stop-Service -Name hns, icssvc, SharedAccess -Force -ErrorAction SilentlyContinue; Start-Service SharedAccess` in an Administrator PowerShell first, then re-toggle Sharing in `ncpa.cpl`.)*
3. **Direct SSH / Web UI management with Mobile Hotspot only (Link-Local mode without ICS):**
   - Even without configuring `ncpa.cpl` ICS, once Mobile Hotspot is On and `bt-tether` connects to Windows, the **Bluetooth Network Connection** adapter transitions to `Up` with an APIPA link-local IP (`169.254.x.y/16`). With `bnep0` on a matching `169.254.x.z/16` address, Windows reaches **SSH (`22`)** and **Web UI (`:8080`)** directly over Bluetooth while the Pi continues capturing handshakes on `wlan0mon`.
   - Check the Windows Bluetooth PAN IPv4 address:
     ```powershell
     Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -like '*Bluetooth*' } |
       Format-Table InterfaceAlias, IPAddress, PrefixLength -AutoSize
     ```
4. **Windows system proxy note:** If your PC uses a system proxy, opening `http://<BT_IP>:8080` may return `502 Bad Gateway`. Add `169.254.*` and `192.168.137.*` to your proxy bypass list (or use `curl.exe --noproxy "*"` in terminal).

---

## 3. Why Stock `btusb` Failed on `dwc2` (Technical Summary)

[`scripts/mt7921-bt-fix/btusb-mt7921-dwc2.patch`](../scripts/mt7921-bt-fix/btusb-mt7921-dwc2.patch) fixes three `0e8d:7961`-specific issues under BCM2837 `dwc2`:

1. **ACL TX endpoint:** Skips command-only Bulk OUT `EP 0x01` and selects ACL TX `EP 0x02`.
2. **`dwc2` periodic interrupt stall:** Uses single-packet `wMaxPacketSize` (16 B) instead of 260 B `HCI_MAX_EVENT_SIZE` on `EP 0x81` and relaxes `bInterval` from 1 (125 µs) to `4` (1 ms), eliminating `dwc2_hc_halt() Channel can't be halted` and `Opcode 0x0c03` / `0x0c56` timeouts.
3. **ISO-over-Interrupt contention:** Skips claiming LE Audio Interface 2 (`EP 0x8a`), eliminating `command 0xfd98 tx timeout` and freeing a scarce `dwc2` host channel.

---

## 4. Manual Windows Bluetooth PAN LAN (Advanced / Without DHCP)

If you want a static-IP Windows LAN link without using `bt-tether`'s DHCP (for example on Windows where Bluetooth NAP does not hand out a DHCP lease automatically):

1. Pair and trust your Windows PC (either via Section 2 or `bluetoothctl`), enable Windows **Mobile Hotspot → Share over Bluetooth**, and check the Windows Bluetooth PAN IPv4 address (e.g., `192.168.138.1/24`) in PowerShell:
   ```powershell
   Get-NetAdapter | Where-Object {$_.InterfaceDescription -like 'Bluetooth Device (Personal Area Network)*'} |
     Format-Table Name,ifIndex,MacAddress,Status
   Get-NetIPAddress -AddressFamily IPv4 | Format-Table InterfaceAlias,IPAddress,PrefixLength
   ```
2. Create a persistent NetworkManager profile on the Pi:
   ```bash
   sudo nmcli connection add type bluetooth \
     con-name pwnagotchi-bt-pan \
     bluetooth.type panu \
     bluetooth.bdaddr 58:02:05:B4:AC:37 \
     ipv4.method manual \
     ipv4.addresses 192.168.138.2/24 \
     ipv4.never-default yes \
     ipv6.method disabled \
     connection.autoconnect yes
   sudo nmcli -w 45 connection up pwnagotchi-bt-pan
   ```
3. Verify from Windows PowerShell: `ssh pi@192.168.138.2` and `http://192.168.138.2:8080/plugins/pwnagotchihat`.

---

## 5. Troubleshooting

| Symptom | Resolution |
| --- | --- |
| `btusb` version doesn't end in `-mt7921-dwc2` | Check `modinfo btusb`, ensure `depmod -a` succeeded and `df -h /` has free space, then reboot |
| Pairing popup never appears on phone | Ensure Bluetooth Tethering is ON, the phone's Bluetooth settings screen is open (discoverable), and HAT is in **HUB mode (blue LED)** |
| Need to cancel a pending one-shot pair | Run `sudo bash ./scripts/mt7921-bt-fix/bt-pair-on-hub.sh --cancel` |
| Two controllers (`hci0`, `hci1`) appear | Ensure `dtoverlay=disable-bt` is present under `[all]` in `/boot/firmware/config.txt` and reboot |
| Pairing disappears after reboot | Check `df -h /` — prune `/etc/pwnagotchi/backups` if root partition is 100% full |
| E-ink screen stuck on `BT:Init` after editing config | Do not restart `pwnagotchi` alone; run `sudo systemctl restart bettercap pwnagotchi` (or `sudo reboot`) |
| Windows browser gets `502 Bad Gateway` on `:8080` | Add `169.254.*` and `192.168.137.*` to the Windows system proxy bypass list (or test with `curl.exe --noproxy "*"`) |
| Need to switch to OTG for USB SSH | Hold the HAT `USB` button as normal — switching back to HUB restores MT7921 Bluetooth and `bt-tether` automatically |

For HAT I²C USB path inspection (`0x03`, `0x12`, `0x17`, `0x18`), see [GPIO & I²C Reference](gpio-and-i2c.md#i2c-registers).
