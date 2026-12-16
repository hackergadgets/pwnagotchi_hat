#!/usr/bin/env bash
# Install or remove the standalone systemd PWR-button graceful shutdown daemon.
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
DAEMON_SRC="${SCRIPT_DIR}/pwnagotchihat-button-shutdown"
SERVICE_SRC="${SCRIPT_DIR}/pwnagotchihat-button-shutdown.service"
DAEMON_DST="/usr/local/bin/pwnagotchihat-button-shutdown"
SERVICE_DST="/etc/systemd/system/pwnagotchihat-button-shutdown.service"
CONF_DST="/etc/pwnagotchihat-shutdown.conf"

ACTION="install"
DELAY_SECONDS=""
DRY_RUN=0

usage() {
    cat <<'EOF'
Usage: sudo bash ./install-button-shutdown.sh [OPTIONS]

Options:
  --delay SECONDS   Optional shutdown delay to write to config & MCU flash (0..255, default MCU flash = 8)
  --remove          Stop, disable, and remove the systemd button-shutdown service
  --dry-run         Show actions without modifying system files
  -h, --help        Show this help message
EOF
}

while (($#)); do
    case "$1" in
        --delay)
            shift
            [[ $# -gt 0 ]] || { echo "[ERROR] --delay requires an integer 0..255" >&2; exit 2; }
            if ! [[ "$1" =~ ^[0-9]+$ ]] || (( $1 < 0 || $1 > 255 )); then
                echo "[ERROR] --delay must be an integer from 0 to 255" >&2
                exit 2
            fi
            DELAY_SECONDS="$1"
            ;;
        --remove) ACTION="remove" ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "[ERROR] Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

run_cmd() {
    if ((DRY_RUN)); then
        printf '[DRY-RUN] %s\n' "$*"
        return 0
    fi
    "$@"
}

if ((DRY_RUN == 0 && EUID != 0)); then
    echo "[ERROR] Please run as root (sudo)." >&2
    exit 1
fi

if [[ "$ACTION" == "remove" ]]; then
    if command -v systemctl >/dev/null 2>&1; then
        run_cmd systemctl disable --now pwnagotchihat-button-shutdown.service 2>/dev/null || true
    fi
    run_cmd rm -f "$SERVICE_DST" "$DAEMON_DST"
    if command -v systemctl >/dev/null 2>&1; then
        run_cmd systemctl daemon-reload || true
    fi
    echo "[INFO] Removed pwnagotchihat-button-shutdown.service."
    exit 0
fi

[[ -f "$DAEMON_SRC" && -f "$SERVICE_SRC" ]] || {
    echo "[ERROR] Missing daemon or service file in ${SCRIPT_DIR}" >&2
    exit 1
}

run_cmd install -D -m 0755 "$DAEMON_SRC" "$DAEMON_DST"
run_cmd install -D -m 0644 "$SERVICE_SRC" "$SERVICE_DST"

if [[ -n "$DELAY_SECONDS" ]]; then
    if ((DRY_RUN)); then
        printf '[DRY-RUN] write SHUTDOWN_DELAY=%s to %s\n' "$DELAY_SECONDS" "$CONF_DST"
    else
        cat > "$CONF_DST" <<EOF
# Pwnagotchi HAT button graceful shutdown configuration
I2C_BUS=1
I2C_ADDR=0x50
POLL_INTERVAL=0.5
SHUTDOWN_DELAY=${DELAY_SECONDS}
EOF
        chmod 0644 "$CONF_DST"
    fi
elif [[ ! -f "$CONF_DST" ]]; then
    if ((DRY_RUN)); then
        printf '[DRY-RUN] create default %s (preserving MCU flash default 8s)\n' "$CONF_DST"
    else
        cat > "$CONF_DST" <<'EOF'
# Pwnagotchi HAT button graceful shutdown configuration
I2C_BUS=1
I2C_ADDR=0x50
POLL_INTERVAL=0.5
# Leave SHUTDOWN_DELAY empty to use the value persisted in MCU flash (default: 8s).
# Uncomment and set 0..255 to sync a specific delay on boot, or run:
#   sudo pwnagotchihat-button-shutdown --set-delay 10
# SHUTDOWN_DELAY=8
EOF
        chmod 0644 "$CONF_DST"
    fi
fi

if command -v systemctl >/dev/null 2>&1; then
    run_cmd systemctl daemon-reload
    run_cmd systemctl enable --now pwnagotchihat-button-shutdown.service
fi

if [[ -n "$DELAY_SECONDS" ]]; then
    run_cmd "$DAEMON_DST" --set-delay "$DELAY_SECONDS" || true
fi

echo "[INFO] Installed and enabled pwnagotchihat-button-shutdown.service."
