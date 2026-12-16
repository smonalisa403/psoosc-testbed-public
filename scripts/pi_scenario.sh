#!/usr/bin/env bash
# Raspberry Pi: the full-scheme scenario only (for the paper's console screenshots).
#
#   bash scripts/pi_scenario.sh <MAC_IP> [--mode faithful|optimized] [--messages 10]
#
# Sets the Pi's clock from the laptop, then runs: registration -> 10 messages accepted -> tampered message
# rejected -> replayed message rejected -> RTA revokes the vehicle -> next message rejected -> RTA traces the PID.
# Output: results/scenario_<UTC time>/ (console text + clock-sync record).
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || { echo "no .venv here: run  bash scripts/pi_setup.sh  first"; exit 1; }
MAC_IP="${1:?usage: bash scripts/pi_scenario.sh <MAC_IP> [--mode faithful|optimized] [--messages N]}"
shift
TMP=$(mktemp -d)
if command -v vcgencmd >/dev/null 2>&1 && [ "$(uname -s)" = "Linux" ]; then
    sudo "$PY" -m scripts.clock_sync --server "$MAC_IP" --out "$TMP" || exit 1
else
    "$PY" -m scripts.clock_sync --server "$MAC_IP" --out "$TMP" || exit 1
fi
OUT="results/scenario_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"
mv "$TMP"/*.json "$OUT/" 2>/dev/null; rmdir "$TMP" 2>/dev/null
clear 2>/dev/null || true
"$PY" -m net.scenario --server "$MAC_IP" --log "$OUT/scenario_console.txt" "$@"
rc=$?
echo
echo "saved: $OUT/scenario_console.txt"
exit $rc
