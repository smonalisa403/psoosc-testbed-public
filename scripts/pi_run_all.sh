#!/usr/bin/env bash
# Runs ALL vehicle-side (Raspberry Pi) measurements of the PS-OOSC testbed, in order, with no internet.
# The laptop must already be running:  bash scripts/mac_start_servers.sh
#
#   bash scripts/pi_run_all.sh <MAC_IP> [--quick] [--clock 600] [--skip-local] [--e2e-testbed-only]
#
#     <MAC_IP>      the laptop's address on the router Wi-Fi (mac_start_servers.sh prints it)
#     --quick       testing only: short runs (results/quick style, NOT for the paper)
#     --clock 600   start directly at a fixed 600 MHz instead of the normal clock
#     --skip-local  skip bench_primitives and bench_phases (network steps only)
#     --e2e-testbed-only
#                   re-run ONLY bench_e2e and bench_testbed (each after a clock sync), with the same settings
#                   as a full run; no primitives, phases or scenario. Implies --clock 600 (the clock of the
#                   12 Dec 2026 run) unless --clock is given. pytest still runs first.
#     --baseline-prims-only
#                   run ONLY bench_baseline_prims (pairing and modular exponentiation for pricing the compared
#                   schemes, M6), at a fixed 600 MHz unless --clock is given. Needs py_arkworks_bls12381 in
#                   .venv (PI_README.txt). The laptop servers are still needed for the clock sync.
#
# Order: preflight -> clock sync -> pytest (abort if it fails) -> bench_primitives -> bench_phases
#        -> clock sync -> bench_e2e -> clock sync -> bench_testbed (registration, revocation, trace)
#        -> clock sync -> scenario (console figure)
#
# Throttling (same rule as the B-FAIL testbed): a monitor logs get_throttled, temperature and the ARM clock
# every second. If throttling occurs at the normal clock, that attempt is moved to discarded_normal_clock/,
# the clock is fixed at 600 MHz with the performance governor, and every benchmark step is run again, so all
# Pi numbers come from one clock. The decision is recorded in run_info.json.
#
# Everything is saved in results/pi_run_<UTC time>/ and packed into results/pi_run_<UTC time>.tar.gz
# (copy that one file to the pendrive). --quick runs go to results/quick/ instead.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
PY=.venv/bin/python

MAC_IP=""; QUICK=""; CLOCK="normal"; CLOCK_GIVEN=0; SKIP_LOCAL=0; NET_ONLY=0; BASE_ONLY=0
while [ $# -gt 0 ]; do
    case "$1" in
        --quick) QUICK="--quick" ;;
        --clock) CLOCK="${2:?--clock needs a value in MHz, e.g. 600}"; CLOCK_GIVEN=1; shift ;;
        --skip-local) SKIP_LOCAL=1 ;;
        --e2e-testbed-only) NET_ONLY=1; SKIP_LOCAL=1 ;;
        --baseline-prims-only) BASE_ONLY=1 ;;
        -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
        -*) echo "unknown option $1" >&2; exit 2 ;;
        *) MAC_IP="$1" ;;
    esac
    shift
done
if [ -z "$MAC_IP" ]; then
    echo "usage: bash scripts/pi_run_all.sh <MAC_IP> [--quick] [--clock 600] [--skip-local] [--e2e-testbed-only] [--baseline-prims-only]" >&2
    exit 2
fi
STEPS="all"
if [ $NET_ONLY = 1 ]; then
    STEPS="bench_e2e+bench_testbed only (--e2e-testbed-only)"
    [ $CLOCK_GIVEN = 0 ] && CLOCK=600
    echo "re-running only bench_e2e and bench_testbed, at ${CLOCK} MHz"
fi
if [ $BASE_ONLY = 1 ]; then
    [ $NET_ONLY = 1 ] && { echo "--baseline-prims-only and --e2e-testbed-only cannot be combined" >&2; exit 2; }
    STEPS="bench_baseline_prims only (--baseline-prims-only)"
    [ $CLOCK_GIVEN = 0 ] && CLOCK=600
    echo "running only bench_baseline_prims, at ${CLOCK} MHz"
fi

say() { echo; echo "######## $(date '+%H:%M:%S') $*"; }
die() { echo; echo "!!!!!!!! $*"; exit 1; }

# ------------------------------------------------------------------ preflight
say "preflight"
[ -x "$PY" ] || die "no .venv here: run  bash scripts/pi_setup.sh  first"
IS_PI=0
command -v vcgencmd >/dev/null 2>&1 && IS_PI=1
if [ "$(uname -s)" = "Linux" ]; then
    ARCH=$(dpkg --print-architecture 2>/dev/null || uname -m)
    BITS=$("$PY" -c 'import struct; print(struct.calcsize("P") * 8)')
    echo "architecture $ARCH, Python $("$PY" -V 2>&1 | cut -d' ' -f2) $BITS-bit"
fi
"$PY" -c "import gmpy2, Crypto, numpy" 2>/dev/null \
    || die "gmpy2 / pycryptodome / numpy cannot be imported in .venv. On college Wi-Fi run  bash scripts/pi_setup.sh  again (32-bit OS: it installs python3-gmpy2 with apt)."
if [ $BASE_ONLY = 1 ]; then
    "$PY" -c "import py_arkworks_bls12381" 2>/dev/null \
        || die "py_arkworks_bls12381 is not in .venv. Install it from the bundle (no internet needed):  .venv/bin/pip install --no-index --find-links wheels py_arkworks_bls12381==0.5.0"
fi
if [ $IS_PI = 0 ]; then
    echo "NOTE: vcgencmd not found - not a Raspberry Pi. Skipping governor, clock setting, Wi-Fi power-save"
    echo "      and the throttling monitor (localhost test mode)."
fi
for port in 5555 5556; do
    "$PY" -c "import socket,sys; socket.create_connection(('$MAC_IP', $port), timeout=5).close()" 2>/dev/null \
        || die "cannot reach the laptop at $MAC_IP:$port. Is scripts/mac_start_servers.sh running, are both devices on the router Wi-Fi, and was the IP typed correctly?"
done
echo "laptop servers reachable at $MAC_IP (RSU 5555, RTA 5556)"

KEEPALIVE_PID=""
ORIG_PS=""
CLOCK_FIXED=0
if [ $IS_PI = 1 ]; then
    echo "sudo is needed for the governor, the CPU clock, Wi-Fi power-save and setting the time:"
    sudo -v || die "sudo failed"
    ( while true; do sudo -n true 2>/dev/null; sleep 60; done ) &
    KEEPALIVE_PID=$!
    bash scripts/pi_setup.sh governor
    if command -v iw >/dev/null 2>&1 && [ -e /sys/class/net/wlan0 ]; then
        ORIG_PS=$(iw dev wlan0 get power_save 2>/dev/null | awk '{print $NF}')
        sudo iw dev wlan0 set power_save off && echo "Wi-Fi power save: $ORIG_PS -> off (restored at the end)"
    fi
fi

cleanup() {
    [ -n "${MON_PID:-}" ] && kill "$MON_PID" 2>/dev/null
    if [ $IS_PI = 1 ]; then
        [ $CLOCK_FIXED = 1 ] && bash scripts/pi_setup.sh restore-clock
        [ "$ORIG_PS" = "on" ] && sudo iw dev wlan0 set power_save on
    fi
    [ -n "$KEEPALIVE_PID" ] && kill "$KEEPALIVE_PID" 2>/dev/null
}
trap cleanup EXIT

clock_sync() {   # $1 = output dir
    if [ $IS_PI = 1 ]; then
        sudo "$PY" -m scripts.clock_sync --server "$MAC_IP" --out "$1"
    else
        "$PY" -m scripts.clock_sync --server "$MAC_IP" --out "$1"
    fi
}

# The Pi has no real-time clock: set the time first, so the run's timestamps are right.
say "clock sync with the laptop"
TMP_CS=$(mktemp -d)
clock_sync "$TMP_CS" || die "clock sync failed (see above)"

TS=$(date -u +%Y%m%dT%H%M%SZ)
RESULTS="$ROOT/results"
[ -n "$QUICK" ] && RESULTS="$ROOT/results/quick"     # quick runs are for testing only
RUN="$RESULTS/pi_run_$TS"
mkdir -p "$RUN/system" "$RUN/clock_sync"
mv "$TMP_CS"/*.json "$RUN/clock_sync/" 2>/dev/null; rmdir "$TMP_CS" 2>/dev/null
echo "results folder: $RUN"

# system record
{ uname -a; } > "$RUN/system/uname.txt"
cat /etc/os-release > "$RUN/system/os-release.txt" 2>/dev/null
"$PY" -m pip freeze --disable-pip-version-check > "$RUN/system/pip_freeze.txt" 2>/dev/null
cp BUNDLE_INFO.json "$RUN/system/" 2>/dev/null
cp .venv/gmpy2_source.txt "$RUN/system/" 2>/dev/null
"$PY" -c "import json; from scripts.env_report import library_details as d; print(json.dumps(d(), indent=2))" \
    > "$RUN/system/libraries.json"
"$PY" - "$RUN/system/libraries.json" <<'PY'
import json, sys
for dist, d in json.load(open(sys.argv[1])).items():
    flag = "   (differs from the laptop's pin; recorded in env.json)" if d.get("differs_from_pin") else ""
    print(f"  {dist:<13} {d.get('version')} from {d.get('source')}{flag}")
PY
bash scripts/pi_setup.sh check > "$RUN/system/check_start.txt" 2>&1
cat /proc/device-tree/model > "$RUN/system/model.txt" 2>/dev/null
LINK="unspecified"
if [ "$MAC_IP" = "127.0.0.1" ] || [ "$MAC_IP" = "localhost" ]; then
    LINK="loopback"
elif command -v iw >/dev/null 2>&1 && [ -e /sys/class/net/wlan0 ]; then
    iw dev wlan0 link > "$RUN/system/wifi_link.txt" 2>&1
    iw dev wlan0 info > "$RUN/system/wifi_info.txt" 2>&1
    FREQ=$(awk '/freq:/ {print int($2)}' "$RUN/system/wifi_link.txt")
    if [ -n "$FREQ" ]; then
        if [ "$FREQ" -ge 5000 ]; then LINK="wifi-5GHz"; else LINK="wifi-2.4GHz"; fi
    fi
    WIFI_CHANNEL=$(awk '/channel/ {print; exit}' "$RUN/system/wifi_info.txt" | sed 's/^[[:space:]]*//')
fi
echo "network link label: $LINK"
[ -n "${WIFI_CHANNEL:-}" ] && echo "Wi-Fi: $WIFI_CHANNEL  (paper network results: channel 36, 5180 MHz, 5 GHz)"
REQ_AC="--require-ac"
[ -n "$QUICK" ] && REQ_AC=""

# ------------------------------------------------------------------ pytest (rule 2: correctness first)
say "pytest (all tests must pass before any benchmark)"
"$PY" -m pytest -q -p no:cacheprovider 2>&1 | tee "$RUN/system/pytest.log"
[ "${PIPESTATUS[0]}" = 0 ] || die "pytest failed: no benchmark is run. See $RUN/system/pytest.log"

# ------------------------------------------------------------------ one attempt = every benchmark step
run_step() {   # name, command...
    local name=$1; shift
    local t0 t1 rc
    say "[$name] $*"
    t0=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    "$@" 2>&1 | tee "$ATT/logs/$name.log"
    rc=${PIPESTATUS[0]}
    t1=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    echo "$name,$rc,$t0,$t1" >> "$ATT/steps.csv"
    [ "$rc" = 0 ] || echo "!!!!!!!! step $name FAILED (exit $rc); continuing with the next step"
    return 0
}

monitor() {   # 1-second throttling / temperature / clock log
    echo "utc,temp_c,throttled,arm_hz" > "$1"
    while true; do
        echo "$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ),$(vcgencmd measure_temp | sed 's/temp=//; s/.C$//'),$(vcgencmd get_throttled | cut -d= -f2),$(vcgencmd measure_clock arm | cut -d= -f2)" >> "$1"
        sleep 1
    done
}

run_attempt() {   # $1 = label (normal | 600MHz)
    ATT="$RUN/attempt_$1"
    mkdir -p "$ATT/raw" "$ATT/logs" "$ATT/clock_sync"
    echo "step,exit,start_utc,end_utc" > "$ATT/steps.csv"
    MON_PID=""
    if [ $IS_PI = 1 ]; then
        monitor "$ATT/throttle_log.csv" &
        MON_PID=$!
        bash scripts/pi_setup.sh check > "$ATT/check_before.txt" 2>&1
    fi
    if [ $BASE_ONLY = 1 ]; then
        run_step bench_baseline_prims "$PY" -m bench.bench_baseline_prims $QUICK --out "$ATT/raw"
        if [ -n "$MON_PID" ]; then
            kill "$MON_PID" 2>/dev/null; wait "$MON_PID" 2>/dev/null; MON_PID=""
            bash scripts/pi_setup.sh check > "$ATT/check_after.txt" 2>&1
        fi
        return 0
    fi
    if [ $SKIP_LOCAL = 0 ]; then
        run_step bench_primitives "$PY" -m bench.bench_primitives $QUICK --out "$ATT/raw"
        run_step bench_phases     "$PY" -m bench.bench_phases $QUICK --out "$ATT/raw"
    fi
    run_step clock_sync_e2e      clock_sync "$ATT/clock_sync"
    run_step bench_e2e           "$PY" -m bench.bench_e2e --server "$MAC_IP" --link "$LINK" $REQ_AC $QUICK --out "$ATT/raw"
    run_step clock_sync_testbed  clock_sync "$ATT/clock_sync"
    run_step bench_testbed       "$PY" -m bench.bench_testbed --server "$MAC_IP" --link "$LINK" $REQ_AC $QUICK --out "$ATT/raw"
    if [ $NET_ONLY = 0 ]; then
        run_step clock_sync_scenario clock_sync "$ATT/clock_sync"
        run_step scenario            "$PY" -m net.scenario --server "$MAC_IP" --log "$ATT/logs/scenario_console.txt"
    fi
    if [ -n "$MON_PID" ]; then
        kill "$MON_PID" 2>/dev/null; wait "$MON_PID" 2>/dev/null; MON_PID=""
        bash scripts/pi_setup.sh check > "$ATT/check_after.txt" 2>&1
    fi
}

attempt_throttled() {   # 0 = throttled (or ThrottledError), 1 = clean
    local rc=0
    grep -l "ThrottledError\|throttling detected" "$ATT"/logs/*.log >/dev/null 2>&1 && return 0
    if [ -f "$ATT/throttle_log.csv" ]; then
        "$PY" -m scripts.pi_run_helpers throttle-check "$ATT/throttle_log.csv" > "$ATT/throttle_summary.json"
        rc=$?
        if [ $rc = 3 ]; then
            echo "!!!!!!!! UNDER-VOLTAGE detected: use the official 5.1 V / 3 A USB-C power supply and a short cable."
            return 0
        fi
        [ $rc = 1 ] && return 0
    fi
    return 1
}

DECISION="normal clock, no throttling"
if [ "$CLOCK" = "normal" ]; then
    say "ATTEMPT 1: normal clock (performance governor)"
    run_attempt normal
    if [ $IS_PI = 1 ] && attempt_throttled; then
        say "THROTTLING occurred at the normal clock -> discarding this attempt, fixing the clock at 600 MHz"
        mkdir -p "$RUN/discarded_normal_clock"
        mv "$ATT" "$RUN/discarded_normal_clock/"
        bash scripts/pi_setup.sh fix-clock 600000 && CLOCK_FIXED=1
        say "ATTEMPT 2: fixed 600 MHz (performance governor), all benchmark steps again"
        run_attempt 600MHz
        DECISION="throttling at the normal clock; all steps re-run at a fixed 600 MHz"
        if attempt_throttled; then
            DECISION="$DECISION; THROTTLING ALSO AT 600 MHz (results flagged; improve cooling and re-run)"
            echo "!!!!!!!! throttling also at 600 MHz: improve cooling (fan/heatsink) and run again"
        fi
    fi
else
    [ $IS_PI = 1 ] && bash scripts/pi_setup.sh fix-clock "$((CLOCK * 1000))" && CLOCK_FIXED=1
    say "single attempt at a fixed $CLOCK MHz (--clock)"
    run_attempt "${CLOCK}MHz"
    DECISION="fixed $CLOCK MHz requested with --clock"
    if [ $IS_PI = 1 ] && attempt_throttled; then
        DECISION="$DECISION; THROTTLING OCCURRED (results flagged)"
    fi
fi

# ------------------------------------------------------------------ record and pack
bash scripts/pi_setup.sh check > "$RUN/system/check_end.txt" 2>&1
"$PY" -m scripts.pi_run_helpers run-info "$RUN" "mac_ip=$MAC_IP" "quick=${QUICK:-no}" "link=$LINK" "wifi_channel=${WIFI_CHANNEL:-n/a}" \
    "clock_requested=$CLOCK" "clock_decision=$DECISION" "steps=$STEPS" "is_pi=$IS_PI" "wifi_power_save_before=$ORIG_PS" \
    "wifi_power_save_during=$([ $IS_PI = 1 ] && echo off || echo n/a)" "started_utc=$TS" \
    "finished_utc=$(date -u +%Y%m%dT%H%M%SZ)" >/dev/null
tar czf "$RUN.tar.gz" -C "$RESULTS" "pi_run_$TS"

say "DONE"
echo "clock decision : $DECISION"
echo "step results   :"
for s in "$RUN"/attempt_*/steps.csv; do
    echo "  $(basename "$(dirname "$s")"):"
    tail -n +2 "$s" | while IFS=, read -r name rc t0 t1; do
        if [ "$rc" = 0 ]; then echo "    OK      $name"; else echo "    FAILED  $name (exit $rc)"; fi
    done
done
echo "results folder : $RUN"
echo "copy this file : $RUN.tar.gz   (to the pendrive - see PI_README.txt step 8)"
