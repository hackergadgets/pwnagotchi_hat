#!/usr/bin/env bash
# Backward-compatible Chinese entry point delegating to install.sh.
set -euo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec bash "$SCRIPT_DIR/install.sh" --cn "$@"
