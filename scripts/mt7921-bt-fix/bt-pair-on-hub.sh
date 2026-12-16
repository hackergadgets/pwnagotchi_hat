#!/usr/bin/env bash
# Zero-UART Bluetooth pairing helper for Pwnagotchi HAT (MT7921 + bt-tether).
# Run ONCE over USB OTG SSH with your phone or PC's Bluetooth MAC address:
#   sudo bash ./scripts/mt7921-bt-fix/bt-pair-on-hub.sh AA:BB:CC:DD:EE:FF
# Then switch the HAT to HUB mode (blue LED) and accept the pairing popup on your phone/PC!
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
CONFIG_HELPER="$SCRIPT_DIR/../config-helper.py"
SERVICE_NAME="pwnagotchihat-bt-pair-once.service"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}"
HELPER_BIN="/usr/local/sbin/pwnagotchihat-bt-pair-once"

usage() {
    cat <<'EOF'
Usage:
  sudo bash ./bt-pair-on-hub.sh <BLUETOOTH_MAC> [DEVICE_NAME]
  sudo bash ./bt-pair-on-hub.sh --cancel

What it does (ZERO UART serial console required):
  1. Enables [main.plugins.bt-tether] with your target MAC in /etc/pwnagotchi/config.toml.
  2. Installs a one-shot systemd helper that waits for MT7921 hci0 after you switch
     the HAT to HUB mode (blue LED), triggers Pwnagotchi's bt-tether pairing & auto-confirm
     agent, trusts the device, connects Bluetooth NAP, and then disables itself automatically.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" || $# -lt 1 ]]; then
    usage
    exit 0
fi

if ((EUID != 0)); then
    echo "[ERROR] Run with sudo." >&2
    exit 1
fi

if [[ "$1" == "--cancel" ]]; then
    systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
    rm -f "$SERVICE_FILE" "$HELPER_BIN"
    systemctl daemon-reload
    echo "[INFO] Cancelled pending one-shot Bluetooth pairing helper."
    exit 0
fi

TARGET_MAC=$(printf '%s' "$1" | tr '[:lower:]' '[:upper:]')
DEVICE_NAME="${2:-Phone}"

if [[ ! "$TARGET_MAC" =~ ^([0-9A-F]{2}:){5}[0-9A-F]{2}$ ]]; then
    echo "[ERROR] Invalid Bluetooth MAC address: $TARGET_MAC (expected format AA:BB:CC:DD:EE:FF)" >&2
    exit 2
fi

# 1. Enable [main.plugins.bt-tether] in /etc/pwnagotchi/config.toml safely
if [[ -f "$CONFIG_HELPER" ]]; then
    python3 "$CONFIG_HELPER" patch-bt-tether --config /etc/pwnagotchi/config.toml --mac "$TARGET_MAC"
fi

# 2. Create one-shot HUB-mode pairing runner
cat > "$HELPER_BIN" <<EOF
#!/usr/bin/env bash
set -euo pipefail
TARGET_MAC="${TARGET_MAC}"
DEVICE_NAME="${DEVICE_NAME}"

log() { echo "[bt-pair-once] \$*"; }

# Wait up to 10 minutes for HUB mode (MT7921 hci0) and Pwnagotchi web UI to come online
for _ in \$(seq 1 120); do
    if bluetoothctl list 2>/dev/null | grep -qi 'Controller' && \
       curl -sf http://127.0.0.1:8080/plugins/bt-tether/status 2>/dev/null | grep -q '"initialized":true'; then
        break
    fi
    sleep 5
done

if ! bluetoothctl list 2>/dev/null | grep -qi 'Controller'; then
    log "Timed out waiting for Bluetooth controller (is HAT in HUB mode?)."
    exit 0
fi

log "MT7921 controller and bt-tether are ready. Requesting pairing with \${TARGET_MAC}..."
curl -sfG "http://127.0.0.1:8080/plugins/bt-tether/pair-device" \
    --data-urlencode "mac=\${TARGET_MAC}" \
    --data-urlencode "name=\${DEVICE_NAME}" || true

# Wait up to 90s for pairing & trust to complete, then self-clean
for _ in \$(seq 1 30); do
    if bluetoothctl info "\${TARGET_MAC}" 2>/dev/null | grep -q 'Trusted: yes'; then
        log "Device \${TARGET_MAC} paired and trusted! Removing one-shot helper."
        systemctl disable "${SERVICE_NAME}" 2>/dev/null || true
        rm -f "${SERVICE_FILE}" "${HELPER_BIN}"
        systemctl daemon-reload
        exit 0
    fi
    sleep 3
done
log "Pairing window elapsed; will retry on next boot until paired or cancelled with --cancel."
EOF
chmod 0755 "$HELPER_BIN"

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=One-shot Pwnagotchi HAT MT7921 Bluetooth pairing on HUB mode
After=bluetooth.service pwnagotchi.service
Wants=bluetooth.service pwnagotchi.service

[Service]
Type=simple
ExecStart=${HELPER_BIN}
Restart=no

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "$SERVICE_NAME"
# Also start in background right now so switching OTG -> HUB works even without rebooting
systemctl start --no-block "$SERVICE_NAME"

echo ""
echo "[INFO] Zero-UART pairing helper armed for: ${TARGET_MAC} (${DEVICE_NAME})"
echo "[INFO] Next steps:"
echo "  1. Turn ON Bluetooth and Bluetooth Tethering (Personal Hotspot) on your phone/PC."
echo "     Make sure your phone's Bluetooth settings screen is open (discoverable)."
echo "  2. Switch Pwnagotchi HAT to HUB mode (hold USB button -> wait ~8s for blue LED)"
echo "     (or reboot if you just installed the MT7921 btusb fix)."
echo "  3. Accept the 6-digit pairing popup on your phone/PC (the Pi auto-confirms!)."
echo "  4. Wait ~15s: bt-tether will connect NAP, obtain IP, and display BT status on screen."
