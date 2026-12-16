#!/usr/bin/env bash
# Unified one-command installer for Pwnagotchi HAT.
# Works identically across all three distribution flows:
#   1) git clone https://github.com/hackergadgets/pwnagotchi_hat.git
#   2) GitHub Code -> Download ZIP (pwnagotchi_hat-main.zip)
#   3) GitHub Releases archive (PwnagotchiHat_Install_File.zip)
set -euo pipefail

REPO_URL="https://github.com/hackergadgets/pwnagotchi_hat"
RELEASES_URL="${REPO_URL}/releases/latest"
PWNAGOTCHI_CONFIG="/etc/pwnagotchi/config.toml"

# CLI option defaults
LANG_MODE="en"
DEPS_MODE="auto"        # auto | online | offline | skip
DEPS_DIR=""
SKIP_CONFIG=0
WIFI_CHOICE="ask"       # ask | disable | keep
BT_FIX_CHOICE="ask"     # ask | install | skip
BT_TETHER_CHOICE="ask"  # ask | enable | skip
BTN_SHUTDOWN_MODE="ask" # ask | systemd | plugin | skip
BTN_SHUTDOWN_DELAY=""
BT_SOURCE_DIR=""
BT_PREBUILT=""
NO_REBOOT=0
ASSUME_YES=0
DRY_RUN=0

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

# ---------------------------------------------------------------------------
# Logging, localization, and command execution helpers
# ---------------------------------------------------------------------------
msg() {
    local en="$1"
    local cn="$2"
    if [[ "$LANG_MODE" == "cn" ]]; then
        printf '%s' "$cn"
    else
        printf '%s' "$en"
    fi
}

info_msg()  { printf '\033[32m[INFO]\033[0m %s\n' "$1"; }
warn_msg()  { printf '\033[33m[WARN]\033[0m %s\n' "$1"; }
error_msg() { printf '\033[31m[ERROR]\033[0m %s\n' "$1" >&2; }

run_cmd() {
    if ((DRY_RUN)); then
        printf '[DRY-RUN] %s\n' "$*"
        return 0
    fi
    "$@"
}

# Run scripts/config-helper.py, printing a dry-run preview if python3 is absent.
run_config_helper() {
    local config_py="$1"
    shift
    if ((DRY_RUN)) && ! command -v python3 >/dev/null 2>&1; then
        printf '[DRY-RUN] python3 %s %s --dry-run\n' "$config_py" "$*"
        return 0
    fi
    if ((DRY_RUN)); then
        python3 "$config_py" "$@" --dry-run
    else
        python3 "$config_py" "$@"
    fi
}

usage() {
    cat <<'EOF'
Usage: sudo bash ./install.sh [OPTIONS]

Options:
  --en                 Use English prompts (default)
  --cn                 Use Simplified Chinese prompts
  --online             Force online apt dependency installation
  --offline            Force offline dependency installation from local bundle
  --deps-dir PATH      Path to dependencies-2.9.5.8-trixie-arm64 directory
  --skip-deps          Skip system dependency checks and installation
  --skip-config        Do not modify config.txt or /etc/pwnagotchi/config.toml
  --disable-wifi       Add dtoverlay=disable-wifi (recommended for HAT Wi-Fi)
  --keep-onboard-wifi  Keep Raspberry Pi onboard Wi-Fi enabled
  --install-bt-fix     Install persistent native-dwc2 MT7921 Bluetooth fix
  --skip-bt-fix        Skip optional MT7921 Bluetooth fix
  --bt-source-dir DIR  Kernel-matching btusb source dir (for custom kernels)
  --bt-prebuilt FILE   Prebuilt btusb.ko[.xz] for the running kernel
  --enable-bt-tether   Also enable Pwnagotchi built-in bt-tether plugin
  --button-shutdown M  PWR-button graceful shutdown handler: systemd (default) | plugin | skip
  --shutdown-delay N   Set & persist MCU button shutdown delay in seconds (0..255, default 8)
  --no-reboot          Do not prompt to reboot when installation finishes
  -y, --yes            Non-interactive mode (accept recommended defaults)
  --dry-run            Simulate installation without modifying system files
  -h, --help           Show this help message

Environment overrides:
  HAT_PLUGIN_DIR       Override detected Pwnagotchi custom plugin directory
  HAT_BOOT_DIR         Override detected boot directory (/boot/firmware or /boot)
EOF
}

parse_args() {
    while (($#)); do
        case "$1" in
            --en) LANG_MODE="en" ;;
            --cn) LANG_MODE="cn" ;;
            --online) DEPS_MODE="online" ;;
            --offline) DEPS_MODE="offline" ;;
            --deps-dir)
                shift
                [[ $# -gt 0 ]] || { error_msg "--deps-dir requires a path"; exit 2; }
                DEPS_DIR="$1"
                ;;
            --skip-deps) DEPS_MODE="skip" ;;
            --skip-config) SKIP_CONFIG=1 ;;
            --disable-wifi) WIFI_CHOICE="disable" ;;
            --keep-onboard-wifi) WIFI_CHOICE="keep" ;;
            --install-bt-fix) BT_FIX_CHOICE="install" ;;
            --skip-bt-fix) BT_FIX_CHOICE="skip" ;;
            --bt-source-dir)
                shift
                [[ $# -gt 0 ]] || { error_msg "--bt-source-dir requires a path"; exit 2; }
                BT_SOURCE_DIR="$1"
                BT_FIX_CHOICE="install"
                ;;
            --bt-prebuilt)
                shift
                [[ $# -gt 0 ]] || { error_msg "--bt-prebuilt requires a file"; exit 2; }
                BT_PREBUILT="$1"
                BT_FIX_CHOICE="install"
                ;;
            --enable-bt-tether) BT_TETHER_CHOICE="enable" ;;
            --button-shutdown)
                shift
                [[ $# -gt 0 ]] || { error_msg "--button-shutdown requires systemd, plugin, or skip"; exit 2; }
                case "$1" in
                    systemd|plugin|skip) BTN_SHUTDOWN_MODE="$1" ;;
                    *) error_msg "--button-shutdown must be systemd, plugin, or skip"; exit 2 ;;
                esac
                ;;
            --shutdown-delay)
                shift
                [[ $# -gt 0 ]] || { error_msg "--shutdown-delay requires an integer 0..255"; exit 2; }
                if ! [[ "$1" =~ ^[0-9]+$ ]] || (( $1 < 0 || $1 > 255 )); then
                    error_msg "--shutdown-delay must be an integer from 0 to 255"
                    exit 2
                fi
                BTN_SHUTDOWN_DELAY="$1"
                ;;
            --no-reboot) NO_REBOOT=1 ;;
            -y|--yes) ASSUME_YES=1 ;;
            --dry-run) DRY_RUN=1 ;;
            -h|--help) usage; exit 0 ;;
            *)
                error_msg "Unknown option: $1"
                usage >&2
                exit 2
                ;;
        esac
        shift
    done
}

# ---------------------------------------------------------------------------
# Asset and path resolution
# ---------------------------------------------------------------------------
resolve_asset() {
    local rel_new="$1"
    local rel_legacy="$2"
    if [[ -f "$SCRIPT_DIR/$rel_new" ]]; then
        printf '%s\n' "$SCRIPT_DIR/$rel_new"
    elif [[ -f "$SCRIPT_DIR/$rel_legacy" ]]; then
        printf '%s\n' "$SCRIPT_DIR/$rel_legacy"
    else
        error_msg "$(msg "Required file not found: $rel_new" "找不到必需文件：$rel_new")"
        exit 1
    fi
}

find_offline_script() {
    local candidate
    if [[ -n "$DEPS_DIR" ]]; then
        [[ -f "$DEPS_DIR/install-offline.sh" ]] || return 1
        printf '%s\n' "$DEPS_DIR/install-offline.sh"
        return 0
    fi
    for candidate in \
        "$SCRIPT_DIR/dependencies-2.9.5.8-trixie-arm64/install-offline.sh" \
        "$SCRIPT_DIR"/dependencies-*/install-offline.sh \
        "$SCRIPT_DIR/../dependencies-2.9.5.8-trixie-arm64/install-offline.sh"; do
        if [[ -f "$candidate" ]]; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    return 1
}

detect_plugin_dir() {
    local paths_py="$1"
    local dir="${HAT_PLUGIN_DIR:-}"
    if [[ -z "$dir" ]]; then
        if ((DRY_RUN)); then
            dir=$(python3 "$paths_py" 2>/dev/null || printf '/etc/pwnagotchi/custom-plugins')
        elif ! dir=$(python3 "$paths_py"); then
            error_msg "$(msg \
                "Could not detect Pwnagotchi plugin directory. Re-run with: sudo env HAT_PLUGIN_DIR=/path/to/custom-plugins bash ./install.sh" \
                "无法识别 Pwnagotchi 插件目录，请检查配置或使用：sudo env HAT_PLUGIN_DIR=/实际插件目录 bash ./install.sh")"
            exit 1
        fi
    fi
    if [[ "$dir" != /* ]]; then
        error_msg "$(msg "HAT_PLUGIN_DIR must be an absolute path." "HAT_PLUGIN_DIR 必须使用绝对路径。")"
        exit 1
    fi
    printf '%s\n' "$dir"
}

detect_boot_dir() {
    local dir="${HAT_BOOT_DIR:-}"
    if [[ -z "$dir" ]]; then
        if [[ -f /boot/firmware/config.txt ]]; then
            dir="/boot/firmware"
        else
            dir="/boot"
        fi
    fi
    if ((DRY_RUN == 0)) && [[ "$dir" != /* || ! -f "$dir/config.txt" || ! -d "$dir/overlays" ]]; then
        error_msg "$(msg \
            "Valid boot config.txt and overlays directory not found under: $dir" \
            "未在 $dir 下找到有效的 config.txt 和 overlays 目录，请检查 HAT_BOOT_DIR。")"
        exit 1
    fi
    printf '%s\n' "$dir"
}

# ---------------------------------------------------------------------------
# Step 1: System dependencies (bundled offline APT repo or online apt)
# ---------------------------------------------------------------------------
dependencies_ready() {
    local cmd
    for cmd in python3 dtc i2cdetect i2cset i2ctransfer hwclock rtcwake lsusb ip modprobe; do
        command -v "$cmd" >/dev/null 2>&1 || return 1
    done
    python3 -c 'import smbus, smbus2, serial, RPi.GPIO' >/dev/null 2>&1 || return 1
    return 0
}

install_dependencies() {
    info_msg "$(msg "[1/8] Checking and installing dependencies..." "[1/8] 检查并安装系统依赖...")"
    if [[ "$DEPS_MODE" == "skip" ]]; then
        info_msg "$(msg "Skipping dependency installation (--skip-deps)." "已跳过依赖安装（--skip-deps）。")"
        return 0
    fi
    if ((DRY_RUN == 0)) && dependencies_ready; then
        info_msg "$(msg "All required HAT system dependencies are already installed." "所需 HAT 系统依赖均已就绪，跳过重复安装。")"
        return 0
    fi

    local offline_script=""
    offline_script=$(find_offline_script) || offline_script=""

    if [[ "$DEPS_MODE" == "offline" ]]; then
        if [[ -z "$offline_script" ]]; then
            error_msg "$(msg \
                "Offline mode requested, but dependencies-2.9.5.8-trixie-arm64/install-offline.sh was not found." \
                "已指定离线模式，但未找到 dependencies-2.9.5.8-trixie-arm64/install-offline.sh。")"
            printf '%s\n' "$(msg \
                "Download the full repository ZIP or PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip from: ${RELEASES_URL}" \
                "请从 ${RELEASES_URL} 下载完整包或 PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip，解压后放入本目录再重试。")" >&2
            exit 1
        fi
        info_msg "$(msg "Installing dependencies offline via: $offline_script" "正在使用本地离线包安装依赖：$offline_script")"
        run_cmd bash "$offline_script"
        return 0
    fi

    if [[ "$DEPS_MODE" == "auto" && -n "$offline_script" ]]; then
        info_msg "$(msg "Detected bundled offline dependencies: $offline_script" "检测到本地离线依赖包，自动采用离线安装：$offline_script")"
        run_cmd bash "$offline_script"
        return 0
    fi

    # Fall back to online apt when no local offline bundle is present.
    info_msg "$(msg "Installing system dependencies online via apt..." "正在通过 apt 在线安装系统依赖...")"
    if ! run_cmd apt-get update || ! run_cmd apt-get install -y \
        python3 device-tree-compiler i2c-tools util-linux util-linux-extra \
        usbutils iproute2 kmod python3-smbus python3-smbus2 python3-serial python3-rpi-lgpio; then
        error_msg "$(msg \
            "Online apt installation failed (the Raspberry Pi may not have internet access)." \
            "在线 apt 安装失败（树莓派可能尚未成功共享网络）。")"
        printf '\n%s\n' "$(msg \
            "Offline alternative (no internet required on the Raspberry Pi):" \
            "离线替代方案（树莓派无需联网）：")" >&2
        printf '  1. %s\n     %s/download/PwnagotchiHat_Install_File.zip\n' \
            "$(msg "Download the all-in-one offline ZIP from GitHub Releases:" "从 GitHub Releases 下载完整离线安装包：")" \
            "$RELEASES_URL" >&2
        printf '  2. %s\n     %s/download/PwnagotchiHat_Dependencies_2.9.5.8_trixie_arm64.zip\n' \
            "$(msg "Or place dependencies-2.9.5.8-trixie-arm64/ into this directory and re-run sudo bash ./install.sh:" "或下载独立离线依赖包并将 dependencies-2.9.5.8-trixie-arm64/ 放入本目录后重新执行 sudo bash ./install.sh：")" \
            "$RELEASES_URL" >&2
        exit 1
    fi
}

# ---------------------------------------------------------------------------
# Step 2: Idempotent boot config.txt and Pwnagotchi config.toml updates
# ---------------------------------------------------------------------------
configure_boot_and_pwnagotchi() {
    local hat_boot_dir="$1"
    local config_py="$2"

    if ((SKIP_CONFIG)); then
        info_msg "$(msg "[2/8] Skipping config.txt and config.toml updates (--skip-config)." "[2/8] 已跳过 config.txt 与 config.toml 自动修改（--skip-config）。")"
        return 0
    fi

    info_msg "$(msg "[2/8] Updating boot config.txt and ${PWNAGOTCHI_CONFIG} (with backup)..." "[2/8] 安全更新 config.txt 与 ${PWNAGOTCHI_CONFIG}（自动备份）...")"
    local disable_wifi_flag=()
    if [[ "$WIFI_CHOICE" == "disable" ]]; then
        disable_wifi_flag=(--disable-wifi)
    elif [[ "$WIFI_CHOICE" == "ask" ]]; then
        if ((ASSUME_YES)); then
            disable_wifi_flag=(--disable-wifi)
        else
            echo ""
            warn_msg "$(msg \
                "Disabling onboard Wi-Fi (dtoverlay=disable-wifi) lets Pwnagotchi use the HAT's dual-band external Wi-Fi. Note: any SSH session over onboard Wi-Fi will disconnect after reboot; use USB OTG SSH or UART." \
                "建议禁用树莓派板载 Wi-Fi（dtoverlay=disable-wifi），以使用 HAT 的双频外置无线模块。注意：重启后依赖板载 Wi-Fi 的 SSH 会断开，请使用 USB OTG SSH 或独立串口。")"
            local wifi_ans=""
            read -r -p "$(msg "Disable Raspberry Pi onboard Wi-Fi? [Y/n]: " "是否禁用板载 Wi-Fi 并使用 HAT 外置无线？[Y/n]: ")" wifi_ans
            [[ ! "$wifi_ans" =~ ^[Nn]$ ]] && disable_wifi_flag=(--disable-wifi)
        fi
    fi

    if [[ -f "$hat_boot_dir/config.txt" ]]; then
        run_config_helper "$config_py" patch-boot --config "$hat_boot_dir/config.txt" \
            ${disable_wifi_flag[@]+"${disable_wifi_flag[@]}"}
    elif ((DRY_RUN)); then
        printf '[DRY-RUN] python3 %s patch-boot --config %s/config.txt %s --dry-run\n' \
            "$config_py" "$hat_boot_dir" "${disable_wifi_flag[*]:-}"
    fi

    run_config_helper "$config_py" patch-pwnagotchi --config "$PWNAGOTCHI_CONFIG"
}

# ---------------------------------------------------------------------------
# Step 6: PWR-button graceful shutdown listener (mutually exclusive choice)
# ---------------------------------------------------------------------------
configure_button_shutdown() {
    local config_py="$1"
    local btn_install_sh="$SCRIPT_DIR/scripts/button-shutdown/install-button-shutdown.sh"
    local mode="$BTN_SHUTDOWN_MODE"

    info_msg "$(msg "[6/8] Configuring PWR-button graceful shutdown listener (default 8s MCU delay)..." "[6/8] 配置长按 PWR 按键安全关机监听（MCU 默认延时 8 秒）...")"

    if [[ "$mode" == "ask" ]]; then
        if ((ASSUME_YES)); then
            mode="systemd"
        else
            echo ""
            info_msg "$(msg \
                "Choose how the Raspberry Pi handles HAT PWR-button long-press graceful shutdown (install only ONE):" \
                "请选择树莓派响应 HAT 长按 PWR 安全关机的方式（只需安装一种）：")"
            printf '  [1] %s\n' "$(msg "Standalone systemd service (Default / Recommended: works even if pwnagotchi is stopped)" "独立 systemd 服务（默认推荐：即使停掉 pwnagotchi 服务也能响应按键安全关机）")"
            printf '  [2] %s\n' "$(msg "Pwnagotchi plugin built-in listener (no extra service; active while pwnagotchi runs)" "Pwnagotchi 插件内置监听（不新增后台服务，仅 Pwnagotchi 运行时生效）")"
            printf '  [3] %s\n' "$(msg "Skip / disable both" "暂不启用 / 跳过")"
            local btn_choice=""
            read -r -p "$(msg "Select [1/2/3] (default 1): " "请选择 [1/2/3]（默认 1）: ")" btn_choice
            case "${btn_choice:-1}" in
                1) mode="systemd" ;;
                2) mode="plugin" ;;
                3) mode="skip" ;;
                *) mode="systemd" ;;
            esac
        fi
    fi

    local dry_flag=()
    ((DRY_RUN)) && dry_flag=(--dry-run)
    local delay_flag=()
    [[ -n "$BTN_SHUTDOWN_DELAY" ]] && delay_flag=(--delay "$BTN_SHUTDOWN_DELAY")

    case "$mode" in
        systemd)
            if [[ -f "$btn_install_sh" ]]; then
                bash "$btn_install_sh" ${delay_flag[@]+"${delay_flag[@]}"} ${dry_flag[@]+"${dry_flag[@]}"}
            else
                warn_msg "$(msg "Missing scripts/button-shutdown/install-button-shutdown.sh; skipped systemd service." "未找到 scripts/button-shutdown/install-button-shutdown.sh，跳过 systemd 服务安装。")"
            fi
            # Keep plugin listener disabled so only the systemd service handles 0x09.
            if ((SKIP_CONFIG == 0)); then
                run_config_helper "$config_py" set-button-shutdown --config "$PWNAGOTCHI_CONFIG" --enabled false
            fi
            ;;
        plugin)
            # Remove any previously installed systemd service to keep handlers mutually exclusive.
            if [[ -f "$btn_install_sh" && -f /etc/systemd/system/pwnagotchihat-button-shutdown.service ]]; then
                bash "$btn_install_sh" --remove ${dry_flag[@]+"${dry_flag[@]}"}
            fi
            if ((SKIP_CONFIG == 0)); then
                run_config_helper "$config_py" set-button-shutdown --config "$PWNAGOTCHI_CONFIG" --enabled true \
                    ${delay_flag[@]+"${delay_flag[@]}"}
            fi
            info_msg "$(msg "Enabled PWR-button graceful shutdown inside Pwnagotchi HAT plugin." "已启用 Pwnagotchi HAT 插件内置长按安全关机监听。")"
            ;;
        *)
            info_msg "$(msg "Skipped PWR-button graceful shutdown listener." "已跳过长按安全关机监听安装。")"
            ;;
    esac
}

# ---------------------------------------------------------------------------
# Step 7: Optional persistent native-dwc2 MT7921 Bluetooth fix + bt-tether
# ---------------------------------------------------------------------------
configure_mt7921_bluetooth() {
    local config_py="$1"
    local bt_fix_sh="$SCRIPT_DIR/scripts/mt7921-bt-fix/install-mt7921-bt-fix.sh"
    local kver
    kver=$(uname -r 2>/dev/null || echo "unknown")
    local has_prebuilt=0
    [[ -f "$SCRIPT_DIR/scripts/mt7921-bt-fix/prebuilt/${kver}/btusb.ko.xz" ]] && has_prebuilt=1

    info_msg "$(msg "[7/8] Optional MT7921 Bluetooth fix (native dwc2, persistent)..." "[7/8] 可选：安装 MT7921 蓝牙原生 dwc2 持久化修复...")"

    if [[ "$BT_FIX_CHOICE" == "skip" || ! -f "$bt_fix_sh" ]]; then
        info_msg "$(msg "Skipped optional MT7921 Bluetooth fix." "已跳过可选 MT7921 蓝牙修复。")"
        return 0
    fi

    local do_bt_fix=0
    if [[ "$BT_FIX_CHOICE" == "install" ]]; then
        do_bt_fix=1
    elif ((ASSUME_YES)); then
        ((has_prebuilt)) && do_bt_fix=1 || do_bt_fix=0
    else
        echo ""
        if ((has_prebuilt)); then
            info_msg "$(msg \
                "Bundled persistent MT7921 Bluetooth driver fix is available for your kernel (${kver}). Keeps native dwc2 HUB <-> OTG switching intact and survives reboots." \
                "检测到适配当前内核（${kver}）的 MT7921 蓝牙预编译修复模块，可保留原生 dwc2 HUB <-> OTG 切换且重启自动生效。")"
            local bt_ans=""
            read -r -p "$(msg "Install persistent MT7921 Bluetooth fix & disable onboard BT? [Y/n]: " "是否安装 MT7921 蓝牙持久化修复并禁用板载蓝牙？[Y/n]: ")" bt_ans
            [[ ! "$bt_ans" =~ ^[Nn]$ ]] && do_bt_fix=1
        else
            info_msg "$(msg \
                "No prebuilt MT7921 btusb.ko.xz bundled for kernel ${kver} (prebuilt targets 6.18.39+rpt-rpi-v8). See docs/bluetooth-lan-guide.md to build from source." \
                "当前内核（${kver}）无内置预编译 MT7921 蓝牙模块（内置版本适配 6.18.39+rpt-rpi-v8）；如需启用请参考 docs/bluetooth-lan-guide-cn.md 从源码编译。")"
        fi
    fi

    ((do_bt_fix)) || return 0

    local bt_args=(--disable-onboard-bt)
    ((DRY_RUN)) && bt_args+=(--dry-run)
    if [[ -n "$BT_PREBUILT" ]]; then
        bt_args+=(--prebuilt "$BT_PREBUILT")
    elif [[ -n "$BT_SOURCE_DIR" ]]; then
        bt_args+=(--source-dir "$BT_SOURCE_DIR")
    else
        bt_args+=(--auto)
    fi

    if ! bash "$bt_fix_sh" "${bt_args[@]}"; then
        warn_msg "$(msg \
            "MT7921 Bluetooth fix was not applied (kernel mismatch or missing source). Continuing main HAT installation." \
            "MT7921 蓝牙修复未应用（内核版本不匹配或缺少源码），继续完成主 HAT 安装。")"
        return 0
    fi

    local do_bt_tether=0
    if [[ "$BT_TETHER_CHOICE" == "enable" ]]; then
        do_bt_tether=1
    elif [[ "$BT_TETHER_CHOICE" == "ask" && "$SKIP_CONFIG" -eq 0 ]]; then
        if ((ASSUME_YES)); then
            do_bt_tether=1
        else
            local tether_ans=""
            read -r -p "$(msg "Also enable Pwnagotchi's built-in bt-tether plugin in config.toml? [Y/n]: " "是否同时在 config.toml 中启用 Pwnagotchi 内置 bt-tether 插件？[Y/n]: ")" tether_ans
            [[ ! "$tether_ans" =~ ^[Nn]$ ]] && do_bt_tether=1
        fi
    fi

    if ((do_bt_tether)); then
        run_config_helper "$config_py" patch-bt-tether --config "$PWNAGOTCHI_CONFIG"
    fi
}

# ---------------------------------------------------------------------------
# Step 8: Raspberry Pi model check and optional Zero / Zero W USB daemon
# ---------------------------------------------------------------------------
configure_zero_usb_daemon() {
    local usb_daemon_sh=""
    if [[ -f "$SCRIPT_DIR/scripts/usb-zero/install-usb-daemon.sh" ]]; then
        usb_daemon_sh="$SCRIPT_DIR/scripts/usb-zero/install-usb-daemon.sh"
    elif [[ -f "$SCRIPT_DIR/install-usb-daemon.sh" ]]; then
        usb_daemon_sh="$SCRIPT_DIR/install-usb-daemon.sh"
    fi

    info_msg "$(msg "[8/8] Detecting Raspberry Pi model for USB mode support..." "[8/8] 检测树莓派型号以确认 USB 切换适配方案...")"
    local rpi_model="Unknown"
    if [[ -r /proc/device-tree/model ]]; then
        rpi_model=$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || echo "Unknown")
    fi
    info_msg "$(msg "Detected device: $rpi_model" "检测到设备：$rpi_model")"

    if [[ "$rpi_model" =~ "Zero 2" ]]; then
        info_msg "$(msg \
            "Raspberry Pi Zero 2 W natively supports hardware OTG/HUB switching. No extra USB daemon is required." \
            "Zero 2 W 支持硬件 OTG/HUB 切换，物理按键直接生效，无需额外安装 USB 守护进程。")"
    elif [[ "$rpi_model" =~ "Zero" ]]; then
        info_msg "$(msg \
            "Raspberry Pi Zero / Zero W requires the independent USB mode daemon for software switching." \
            "Zero / Zero W 需要独立 USB 模式守护进程来完成系统侧模式跟随。")"
        if [[ -n "$usb_daemon_sh" ]]; then
            local install_usb="y"
            if ((ASSUME_YES == 0)); then
                read -r -p "$(msg "Install the Zero/Zero W USB mode daemon now? [Y/n]: " "是否现在安装 Zero / Zero W 独立 USB 守护进程？[Y/n]: ")" install_usb
            fi
            if [[ ! "$install_usb" =~ ^[Nn]$ ]]; then
                run_cmd bash "$usb_daemon_sh"
            else
                warn_msg "$(msg "Skipped USB daemon installation. See docs/usb-zero-guide.md when ready." "已跳过 USB 守护进程安装，后续可参考 docs/usb-zero-guide-cn.md 手动安装。")"
            fi
        fi
    else
        warn_msg "$(msg \
            "Raspberry Pi Zero family was not detected (Pwnagotchi HAT is designed for Raspberry Pi Zero / Zero W / Zero 2 W)." \
            "未检测到树莓派 Zero 系列设备（Pwnagotchi HAT 专为树莓派 Zero / Zero W / Zero 2 W 设计）。")"
    fi
}

prompt_reboot() {
    echo ""
    info_msg "$(msg "Pwnagotchi HAT installation completed!" "Pwnagotchi HAT 安装已完成！")"
    info_msg "$(msg "After reboot, view battery & GPS status at: http://<PI_IP>:8080/plugins/pwnagotchihat" "重启后可在浏览器查看电量与 GPS 状态：http://<树莓派IP>:8080/plugins/pwnagotchihat")"

    if ((DRY_RUN || NO_REBOOT || ASSUME_YES)); then
        info_msg "$(msg "Please run 'sudo reboot' when ready for all changes to take effect." "请稍后手动执行 sudo reboot 使所有配置生效。")"
        return 0
    fi

    echo ""
    warn_msg "$(msg "A system reboot is required for the device tree and configuration changes to take effect." "需要重启系统以使设备树和启动配置生效。")"
    local reboot_ans=""
    read -n 1 -r -p "$(msg "Reboot system now? [y/N]: " "是否立即重启树莓派？[y/N]: ")" reboot_ans
    echo ""
    if [[ "$reboot_ans" =~ ^[Yy]$ ]]; then
        info_msg "$(msg "Rebooting now..." "正在重启系统...")"
        reboot
    else
        info_msg "$(msg "Reboot skipped. Run 'sudo reboot' manually later." "已取消立即重启，请稍后手动执行 sudo reboot。")"
    fi
}

# ---------------------------------------------------------------------------
# Main installation flow
# ---------------------------------------------------------------------------
main() {
    parse_args "$@"
    cd "$SCRIPT_DIR"

    if ((DRY_RUN == 0 && EUID != 0)); then
        error_msg "$(msg "Please run as root: sudo bash ./install.sh" "请使用 root 权限运行：sudo bash ./install.sh")"
        exit 1
    fi

    local plugin_src dts_src udev_src power_src paths_py config_py
    plugin_src=$(resolve_asset "plugin/pwnagotchihat.py" "pwnagotchihat.py")
    dts_src=$(resolve_asset "scripts/HG-pcf85063a.dts" "HG-pcf85063a.dts")
    udev_src=$(resolve_asset "scripts/99-pwnagotchi-gps.rules" "99-pwnagotchi-gps.rules")
    power_src=$(resolve_asset "scripts/power-shutdown" "power-shutdown")
    paths_py=$(resolve_asset "scripts/install-paths.py" "install-paths.py")
    config_py=$(resolve_asset "scripts/config-helper.py" "config-helper.py")

    # Step 1: Dependencies
    install_dependencies

    local hat_plugin_dir hat_boot_dir
    hat_plugin_dir=$(detect_plugin_dir "$paths_py")
    hat_boot_dir=$(detect_boot_dir)
    info_msg "$(msg "Plugin directory: $hat_plugin_dir" "插件安装目录：$hat_plugin_dir")"
    info_msg "$(msg "Boot directory:   $hat_boot_dir" "系统启动目录：$hat_boot_dir")"

    # Step 2: Safe boot config.txt & Pwnagotchi config.toml updates
    configure_boot_and_pwnagotchi "$hat_boot_dir" "$config_py"

    # Step 3: Compile and install PCF85063A RTC device tree overlay
    info_msg "$(msg "[3/8] Compiling and installing PCF85063A RTC device tree overlay..." "[3/8] 编译并安装 PCF85063A RTC 设备树覆盖文件...")"
    run_cmd dtc -@ -I dts -O dtb -o "$hat_boot_dir/overlays/pcf85063a-custom.dtbo" "$dts_src"

    # Step 4: Install Pwnagotchi HAT plugin
    info_msg "$(msg "[4/8] Installing Pwnagotchi HAT plugin..." "[4/8] 安装 Pwnagotchi HAT 插件...")"
    run_cmd install -D -m 0644 "$plugin_src" "$hat_plugin_dir/pwnagotchihat.py"

    # Step 5: Install stable GPS udev rule and CLI shutdown tool
    info_msg "$(msg "[5/8] Installing GPS udev rule and power-shutdown command..." "[5/8] 安装 GPS 固定设备名规则与 power-shutdown 关机命令...")"
    run_cmd install -o root -g root -m 0644 "$udev_src" /etc/udev/rules.d/99-pwnagotchi-gps.rules
    run_cmd udevadm control --reload-rules
    run_cmd udevadm trigger --subsystem-match=tty
    run_cmd install -D -m 0755 "$power_src" /usr/local/bin/power-shutdown

    # Step 6: Configure PWR-button graceful shutdown handler
    configure_button_shutdown "$config_py"

    # Step 7: Optional persistent native-dwc2 MT7921 Bluetooth fix
    configure_mt7921_bluetooth "$config_py"

    # Step 8: Detect Pi model and install Zero/Zero W USB daemon if needed
    configure_zero_usb_daemon

    prompt_reboot
}

main "$@"
