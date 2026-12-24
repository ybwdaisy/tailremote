#!/bin/bash
# Always resolve the checkout from this script, not the caller's working directory.
set -euo pipefail
cd -- "$(dirname -- "$0")"
exec python3 -I -B scripts/update_lock.py "$@"
