#!/usr/bin/env bash
# Laptop (MacBook) side of the PS-OOSC testbed: starts the RTA server and the RSU server (one command).
#
#   bash scripts/mac_start_servers.sh            listen on the router Wi-Fi (run day)
#   bash scripts/mac_start_servers.sh --local    listen on 127.0.0.1 only (localhost test)
#   bash scripts/mac_start_servers.sh --demo     --demo evidence mode for the paper's console figure
#                                                (net/demo.py; the Pi runs  bash scripts/pi_demo.sh <MAC_IP>)
#   add --no-tests to skip the pytest check at start
#
# What it does: runs pytest (all tests must pass), prints the Mac's IP address on the Wi-Fi and the exact
# command for the Pi, then runs  python -m net.mac_servers  under caffeinate (no sleep while it runs).
# The console output is also saved in results/testbed_mac/servers_<time>.log, and Ctrl-C writes
# results/testbed_mac/servers_<time>_summary.json. Stop it with Ctrl-C when the Pi has finished.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || { echo "No .venv: python3 -m venv .venv && .venv/bin/pip install -e '.[test,analysis]'"; exit 1; }

HOST=0.0.0.0; TESTS=1; DEMO=0
for a in "$@"; do
    case "$a" in
        --local) HOST=127.0.0.1 ;;
        --no-tests) TESTS=0 ;;
        --demo) DEMO=1 ;;
        *) echo "usage: $0 [--local] [--demo] [--no-tests]" >&2; exit 2 ;;
    esac
done

if [ $TESTS = 1 ]; then
    echo "== pytest (must pass before any measurement)"
    "$PY" -m pytest -q -p no:cacheprovider || { echo "pytest FAILED: not starting the servers"; exit 1; }
fi

WIFI_DEV=$(networksetup -listallhardwareports 2>/dev/null | awk '/Hardware Port: (Wi-Fi|AirPort)/ {getline; print $2; exit}')
WIFI_DEV=${WIFI_DEV:-en0}
IP=$(ipconfig getifaddr "$WIFI_DEV" 2>/dev/null || true)
SSID=$(ipconfig getsummary "$WIFI_DEV" 2>/dev/null | awk -F' SSID : ' '/ SSID : / {print $2; exit}' || true)
POWER=$(pmset -g batt 2>/dev/null | head -1 | sed "s/.*'\(.*\)'.*/\1/")

LINE="=================================================================================="
echo
echo "$LINE"
if [ "$HOST" = "127.0.0.1" ] && [ $DEMO = 1 ]; then
    echo "  LOCAL TEST MODE (--demo): listening on 127.0.0.1 only"
    echo "  In another Terminal:  bash scripts/pi_demo.sh 127.0.0.1"
elif [ "$HOST" = "127.0.0.1" ]; then
    echo "  LOCAL TEST MODE: listening on 127.0.0.1 only"
    echo "  In another Terminal:  bash scripts/pi_run_all.sh 127.0.0.1 --quick"
    echo "                   or:  .venv/bin/python -m net.scenario --server 127.0.0.1"
elif [ -n "$IP" ] && [ $DEMO = 1 ]; then
    echo "  --demo evidence mode. MAC IP ADDRESS ON THE WI-FI ($WIFI_DEV${SSID:+, network \"$SSID\"}):"
    echo
    echo "        $IP"
    echo
    echo "  On the Raspberry Pi, type:"
    echo "        cd ~/ps-oosc-pi && bash scripts/pi_demo.sh $IP"
    echo "  (the console is cleared in 5 s; the IP stays visible in the server header)"
elif [ -n "$IP" ]; then
    echo "  MAC IP ADDRESS ON THE WI-FI ($WIFI_DEV${SSID:+, network \"$SSID\"}):"
    echo
    echo "        $IP"
    echo
    echo "  On the Raspberry Pi, type:"
    echo "        cd ~/ps-oosc-pi && bash scripts/pi_run_all.sh $IP"
    echo "  (or, for the console screenshots only:  bash scripts/pi_scenario.sh $IP)"
else
    echo "  WARNING: the Wi-Fi interface $WIFI_DEV has no IPv4 address."
    echo "  Join the TP-Link router's Wi-Fi first (menu bar > Wi-Fi), then run this again."
    echo "  Addresses on this Mac:"
    ifconfig | awk '/inet / && $2 != "127.0.0.1" {print "        " $2}'
fi
echo "$LINE"
echo "  power: ${POWER:-unknown}   (keep the charger connected and the lid open for the whole run)"
[ "${POWER:-}" = "AC Power" ] || echo "  WARNING: not on AC power - the Pi's benchmarks will be discarded (--require-ac)"
if /usr/libexec/ApplicationFirewall/socketfilterfw --getglobalstate 2>/dev/null | grep -q enabled; then
    echo "  macOS firewall is ON: click 'Allow' if macOS asks whether Python may accept incoming connections."
fi
echo "$LINE"
echo

LOGDIR=results/testbed_mac
mkdir -p "$LOGDIR"
TS=$(date -u +%Y%m%dT%H%M%SZ)
if [ $DEMO = 1 ]; then
    # Evidence mode: console only (never run benchmarks against it). Clear the screen for the screenshot.
    LABEL=${IP:-$HOST}; [ "$HOST" = "127.0.0.1" ] && LABEL=127.0.0.1
    LOG="$LOGDIR/demo_$TS.log"
    echo "log: $LOG"
    sleep 5
    clear 2>/dev/null || true
    caffeinate -dimsu "$PY" -u -m net.mac_servers --demo --host "$HOST" --ip-label "$LABEL" \
        --summary "$LOGDIR/demo_${TS}_summary.json" 2>&1 | tee -i "$LOG"
    exit 0
fi
LOG="$LOGDIR/servers_$TS.log"
echo "log: $LOG"
# tee -i ignores Ctrl-C, so the servers' final summary still reaches the log.
caffeinate -dimsu "$PY" -u -m net.mac_servers --host "$HOST" --summary "$LOGDIR/servers_${TS}_summary.json" 2>&1 \
    | tee -i "$LOG"
