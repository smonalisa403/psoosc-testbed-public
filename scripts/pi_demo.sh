#!/usr/bin/env bash
# Raspberry Pi: --demo evidence mode for the paper's console figure (vehicle OBU side).
#
#   bash scripts/pi_demo.sh <MAC_IP> [--mode optimized|faithful]
#
# The laptop must run  bash scripts/mac_start_servers.sh --demo  first.
# Sets the Pi's clock from the laptop (the RSU checks |now - Ts| <= ΔT), clears the screen, then runs ONE
# vehicle session with one short timestamped line per step (net/demo.py):
#   RG1 -> RG2 -> RG3 -> IV-F Register; Off-SignCryption token; On-SignCryption; gamma sent; ACCEPT; RTT;
#   SESSION COMPLETE summary; tampered and replayed gamma rejected; revocation; next gamma rejected; Trace.
# Console values are for the figure only; paper numbers come from bench/ raw CSVs via analysis/.
# Output: results/demo_<UTC time>/demo_console.txt (+ the clock-sync record).
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || { echo "no .venv here: run  bash scripts/pi_setup.sh  first"; exit 1; }
MAC_IP="${1:?usage: bash scripts/pi_demo.sh <MAC_IP> [--mode optimized|faithful]}"
shift
TMP=$(mktemp -d)
if command -v vcgencmd >/dev/null 2>&1 && [ "$(uname -s)" = "Linux" ]; then
    sudo "$PY" -m scripts.clock_sync --server "$MAC_IP" --out "$TMP" || exit 1
else
    "$PY" -m scripts.clock_sync --server "$MAC_IP" --out "$TMP" || exit 1
fi
OUT="results/demo_$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT"
mv "$TMP"/*.json "$OUT/" 2>/dev/null; rmdir "$TMP" 2>/dev/null
clear 2>/dev/null || true
"$PY" -m net.scenario --demo --server "$MAC_IP" --log "$OUT/demo_console.txt" "$@"
rc=$?
echo
echo "saved: $OUT/demo_console.txt"
exit $rc
