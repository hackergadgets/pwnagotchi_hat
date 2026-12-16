#!/usr/bin/env bash
# Persistent native-dwc2 Bluetooth driver fix for Pwnagotchi HAT MT7921 (0e8d:7961).
# Keeps native dwc2 (dr_mode=otg) intact so HAT HUB <-> OTG switching continues to work
# and persists automatically across reboots via /lib/modules/<kver>/updates/btusb.ko.xz.
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
PATCH_FILE="$SCRIPT_DIR/btusb-mt7921-dwc2.patch"
KVER=$(uname -r)
KBUILD="/lib/modules/${KVER}/build"
TARGET_DIR="/lib/modules/${KVER}/updates"
AUTO_PREBUILT="$SCRIPT_DIR/prebuilt/${KVER}/btusb.ko.xz"

AUTO_MODE=0
SOURCE_DIR=""
PREBUILT=""
DISABLE_ONBOARD_BT=0
REMOVE_MODE=0
DRY_RUN=0

usage() {
    cat <<'EOF'
Usage:
  sudo bash ./install-mt7921-bt-fix.sh --auto [--disable-onboard-bt]
  sudo bash ./install-mt7921-bt-fix.sh --prebuilt /path/to/btusb.ko[.xz] [--disable-onboard-bt]
  sudo bash ./install-mt7921-bt-fix.sh --source-dir /path/to/btusb-source [--disable-onboard-bt]
  sudo bash ./install-mt7921-bt-fix.sh --remove

Options:
  --auto                Automatically install bundled prebuilt btusb.ko.xz matching uname -r
  --prebuilt FILE       Install an already-built btusb.ko or btusb.ko.xz (vermagic checked)
  --source-dir DIR      Build from kernel-matching btusb.c and helper headers
                        (btbcm.h, btintel.h, btmtk.h, btrtl.h) for the running kernel
  --disable-onboard-bt  Add dtoverlay=disable-bt to boot config.txt so hci0 is always MT7921
  --remove              Remove override module and restore stock btusb
  --dry-run             Simulate actions without modifying the system
  -h, --help            Show this help message
EOF
}

while (($#)); do
    case "$1" in
        --auto) AUTO_MODE=1 ;;
        --source-dir) shift; SOURCE_DIR="${1:-}" ;;
        --prebuilt) shift; PREBUILT="${1:-}" ;;
        --disable-onboard-bt) DISABLE_ONBOARD_BT=1 ;;
        --remove) REMOVE_MODE=1 ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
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
    echo "[ERROR] Run with sudo." >&2
    exit 1
fi

if ((REMOVE_MODE)); then
    run_cmd rm -f "${TARGET_DIR}/btusb.ko" "${TARGET_DIR}/btusb.ko.xz"
    run_cmd depmod -a "$KVER"
    echo "[INFO] Removed persistent btusb override for ${KVER}."
    if ((DRY_RUN == 0)); then
        modinfo btusb | grep -E 'filename:|version:' || true
    fi
    echo "[INFO] Reboot to activate the stock btusb module."
    exit 0
fi

install_module_file() {
    local mod_file="$1"
    if ((DRY_RUN == 0)); then
        local actual_vermagic
        actual_vermagic=$(modinfo -F vermagic "$mod_file" 2>/dev/null || true)
        if [[ -z "$actual_vermagic" || "$actual_vermagic" != "${KVER} "* ]]; then
            echo "[ERROR] Module vermagic mismatch! Running kernel: ${KVER}, module: ${actual_vermagic:-unknown}" >&2
            exit 1
        fi
    fi
    run_cmd rm -f "${TARGET_DIR}/btusb.ko" "${TARGET_DIR}/btusb.ko.xz"
    if [[ "$mod_file" == *.xz ]]; then
        run_cmd install -D -m 0644 "$mod_file" "${TARGET_DIR}/btusb.ko.xz"
    elif command -v xz >/dev/null 2>&1; then
        if ((DRY_RUN)); then
            printf '[DRY-RUN] xz -c %s > /tmp/btusb.ko.xz && install -D -m 0644 /tmp/btusb.ko.xz %s/btusb.ko.xz\n' "$mod_file" "$TARGET_DIR"
        else
            local tmp_xz
            tmp_xz=$(mktemp /tmp/btusb.XXXXXX.ko.xz)
            trap 'rm -f "$tmp_xz"' EXIT
            xz -c "$mod_file" > "$tmp_xz"
            install -D -m 0644 "$tmp_xz" "${TARGET_DIR}/btusb.ko.xz"
        fi
    else
        run_cmd install -D -m 0644 "$mod_file" "${TARGET_DIR}/btusb.ko"
    fi
    run_cmd depmod -a "$KVER"
}

if [[ -z "$PREBUILT" && -z "$SOURCE_DIR" && "$AUTO_MODE" -eq 1 ]]; then
    if [[ -f "$AUTO_PREBUILT" ]]; then
        echo "[INFO] Found bundled prebuilt module for kernel ${KVER}: $AUTO_PREBUILT"
        PREBUILT="$AUTO_PREBUILT"
    else
        echo "[WARN] No bundled prebuilt btusb.ko.xz for kernel ${KVER}." >&2
        echo "[WARN] Supply --source-dir with kernel-matching btusb.c + headers to build for ${KVER}." >&2
        exit 3
    fi
fi

if [[ -n "$PREBUILT" ]]; then
    [[ -f "$PREBUILT" ]] || { echo "[ERROR] Prebuilt file not found: $PREBUILT" >&2; exit 1; }
    install_module_file "$PREBUILT"
elif [[ -n "$SOURCE_DIR" ]]; then
    [[ -f "$SOURCE_DIR/btusb.c" ]] || { echo "[ERROR] btusb.c not found in: $SOURCE_DIR" >&2; exit 1; }
    [[ -f "$PATCH_FILE" ]] || { echo "[ERROR] Patch file not found: $PATCH_FILE" >&2; exit 1; }
    if ((DRY_RUN == 0)) && [[ ! -d "$KBUILD" ]]; then
        echo "[ERROR] Kernel headers not found: $KBUILD" >&2
        exit 1
    fi
    if ((DRY_RUN)); then
        printf '[DRY-RUN] patch + make -C %s + strip + install to %s/btusb.ko.xz + depmod -a\n' "$KBUILD" "$TARGET_DIR"
    else
        WORK_DIR=$(mktemp -d /tmp/mt7921-btusb-build.XXXXXX)
        trap 'rm -rf "$WORK_DIR"' EXIT
        cp -a "$SOURCE_DIR"/* "$WORK_DIR/"
        printf 'obj-m += btusb.o\n' > "$WORK_DIR/Makefile"

        echo "[INFO] Applying native-dwc2 MT7921 patch..."
        patch -d "$WORK_DIR" -p1 < "$PATCH_FILE"

        echo "[INFO] Building btusb.ko for kernel ${KVER}..."
        make -C "$KBUILD" M="$WORK_DIR" modules
        if command -v strip >/dev/null 2>&1; then
            strip --strip-debug "$WORK_DIR/btusb.ko"
        fi
        install_module_file "$WORK_DIR/btusb.ko"
    fi
else
    echo "[ERROR] Specify --auto, --prebuilt FILE, --source-dir DIR, or --remove." >&2
    usage >&2
    exit 2
fi

if ((DISABLE_ONBOARD_BT)); then
    BOOT_CFG="/boot/firmware/config.txt"
    [[ -f "$BOOT_CFG" ]] || BOOT_CFG="/boot/config.txt"
    CONFIG_HELPER="$SCRIPT_DIR/../config-helper.py"
    if [[ -f "$CONFIG_HELPER" && -f "$BOOT_CFG" ]]; then
        dry_arg=()
        ((DRY_RUN)) && dry_arg=(--dry-run)
        python3 "$CONFIG_HELPER" patch-boot --config "$BOOT_CFG" --disable-bt ${dry_arg[@]+"${dry_arg[@]}"}
    elif [[ -f "$BOOT_CFG" ]] && ! grep -Eq '^\s*dtoverlay=disable-bt\b' "$BOOT_CFG"; then
        run_cmd cp -a "$BOOT_CFG" "${BOOT_CFG}.bak.$(date +%Y%m%d-%H%M%S)"
        if ((DRY_RUN)); then
            printf '[DRY-RUN] append dtoverlay=disable-bt to %s\n' "$BOOT_CFG"
        else
            printf '\ndtoverlay=disable-bt\n' >> "$BOOT_CFG"
            echo "[INFO] Added dtoverlay=disable-bt to $BOOT_CFG"
        fi
    fi
fi

echo ""
echo "[INFO] Persistent MT7921 native-dwc2 btusb override installed!"
if ((DRY_RUN == 0)); then
    modinfo btusb | grep -E 'filename:|version:|vermagic:' || true
fi
echo "[INFO] Native dwc2 HUB <-> OTG switching is preserved. Reboot to activate."
