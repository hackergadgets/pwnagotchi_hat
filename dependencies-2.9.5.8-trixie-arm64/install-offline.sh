#!/usr/bin/env bash
# Install missing HAT dependencies using only the adjacent local APT repository.
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

validate_platform() {
    if [[ "$1" != arm64 || "$2" != trixie || "$3" != 3.13 ]]; then
        printf 'This bundle requires Debian 13 (trixie), arm64, and Python 3.13. Detected: %s %s %s\n' "$1" "$2" "$3" >&2
        return 1
    fi
}

missing_packages() {
    local specification package tool
    local -a tools
    for specification in \
        'device-tree-compiler dtc' \
        'i2c-tools i2cdetect i2cget i2cset i2ctransfer' \
        'util-linux rtcwake' \
        'util-linux-extra hwclock' \
        'usbutils lsusb' \
        'iproute2 ip' \
        'kmod modprobe' \
        'unzip unzip' \
        'raspi-utils-dt dtoverlay' \
        'raspi-config-core raspi-config'; do
        read -r -a tools <<< "$specification"
        package=${tools[0]}
        for tool in "${tools[@]:1}"; do
            if ! command -v "$tool" >/dev/null 2>&1; then
                printf '%s\n' "$package"
                break
            fi
        done
    done
    if ! python3 -c 'import smbus' >/dev/null 2>&1; then
        printf 'python3-smbus\n'
    fi
    if ! python3 -c 'import smbus2' >/dev/null 2>&1; then
        printf 'python3-smbus2\n'
    fi
    if ! python3 -c 'import serial' >/dev/null 2>&1; then
        printf 'python3-serial\n'
    fi
    if ! python3 -c 'import RPi.GPIO' >/dev/null 2>&1; then
        printf 'python3-rpi-lgpio\n'
    fi
}

main() {
    if ((EUID != 0)); then
        printf 'Run with sudo bash ./install-offline.sh\n' >&2
        return 1
    fi
    local VERSION_CODENAME='' python_version repository_url
    local -a missing apt_options remaining
    source /etc/os-release
    python_version=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
    validate_platform "$(dpkg --print-architecture)" "$VERSION_CODENAME" "$python_version"
    cd "$SCRIPT_DIR"
    sha256sum --check --strict ./SHA256SUMS
    mapfile -t missing < <(missing_packages)
    if ((${#missing[@]} == 0)); then
        printf 'All HAT system dependencies are already available.\n'
        return 0
    fi
    printf 'Missing packages: %s\n' "${missing[*]}"

    APT_WORK=$(mktemp -d /tmp/pwnagotchihat-offline.XXXXXXXX)
    trap '[[ "$APT_WORK" == /tmp/pwnagotchihat-offline.* ]] && rm -rf -- "$APT_WORK"' EXIT
    mkdir -p "$APT_WORK/lists/partial" "$APT_WORK/archives/partial"
    repository_url=$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).as_uri())' "$SCRIPT_DIR")
    # Offline Pi clocks may predate this static, checksum-verified local archive.
    printf 'deb [trusted=yes check-date=no] %s ./\n' "$repository_url" > "$APT_WORK/sources.list"
    apt_options=(
        -o "Dir::Etc::sourcelist=$APT_WORK/sources.list"
        -o 'Dir::Etc::sourceparts=-'
        -o "Dir::State::lists=$APT_WORK/lists"
        -o "Dir::Cache::archives=$APT_WORK/archives"
        -o 'APT::Sandbox::User=root'
        -o 'Acquire::Languages=none'
    )
    # All configured sources are local file: URLs; no internet repository is used.
    apt-get "${apt_options[@]}" update
    apt-get "${apt_options[@]}" install -y --no-install-recommends --no-remove "${missing[@]}"
    mapfile -t remaining < <(missing_packages)
    if ((${#remaining[@]})); then
        printf 'Dependency checks still fail: %s\n' "${remaining[*]}" >&2
        return 1
    fi
    printf 'HAT system dependencies are ready. Run HG-install.sh or HG-install-en.sh next.\n'
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
