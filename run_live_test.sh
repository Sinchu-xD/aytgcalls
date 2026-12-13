#!/usr/bin/env bash
set -euo pipefail

aytgcalls_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec "${AYTGCALLS_PYTHON:-python3}" "$aytgcalls_root/examples/scripts/live_check.py" "$@"
