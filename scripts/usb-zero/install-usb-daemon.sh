#!/bin/bash
# Install/remove only the independent USB daemon. Never flash the MCU.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run with sudo bash install-usb-daemon.sh' >&2; exit 1; }
command -v python3 >/dev/null || { echo 'Install python3 first.' >&2; exit 1; }
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec python3 "$source_dir/usb-daemon-setup.py" "$@"
