#!/usr/bin/env bash
# Raspberry Pi 4B (vehicle OBU) setup and checks. Works on the 32-bit Raspbian (armhf) and on 64-bit.
# The install step needs INTERNET (college Wi-Fi); the measurements later do not.
#
#   bash scripts/pi_setup.sh            apt packages, .venv, Python packages, import check, performance
#                                       governor, then the checks below.
#                                       armhf: gmpy2 = Debian's python3-gmpy2 (venv made with
#                                       --system-site-packages), or built from source if apt fails;
#                                       pycryptodome, numpy, pytest from the bundled wheels / piwheels.
#                                       64-bit: everything with pip (PyPI wheels).
#   bash scripts/pi_setup.sh check      CPU temperature, get_throttled, governor, frequency, Wi-Fi
#   bash scripts/pi_setup.sh governor   performance governor on every core (resets at reboot)
#   bash scripts/pi_setup.sh fix-clock <kHz>   performance governor and min = max = <kHz> (e.g. 600000)
#   bash scripts/pi_setup.sh restore-clock     min/max back to the hardware limits
set -euo pipefail
cd "$(dirname "$0")/.."

check() {
    echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    if command -v vcgencmd >/dev/null; then
        echo "temperature:   $(vcgencmd measure_temp)"
        echo "get_throttled: $(vcgencmd get_throttled)   (0x0 = never throttled since boot)"
        echo "arm clock:     $(vcgencmd measure_clock arm)"
    else
        echo "vcgencmd not found (not a Raspberry Pi?)"
    fi
    for c in /sys/devices/system/cpu/cpu[0-9]*/cpufreq; do
        [ -d "$c" ] || continue
        echo "$(basename "$(dirname "$c")"): governor=$(cat "$c/scaling_governor") cur=$(cat "$c/scaling_cur_freq") kHz min=$(cat "$c/scaling_min_freq") max=$(cat "$c/scaling_max_freq") kHz"
    done
    if command -v iw >/dev/null && [ -e /sys/class/net/wlan0 ]; then
        echo "wlan0: $(iw dev wlan0 link 2>/dev/null | grep -E 'SSID|freq|tx bitrate' | tr -s ' \t' ' ' | tr '\n' ';')"
        echo "wlan0 $(iw dev wlan0 get power_save 2>/dev/null || echo 'power_save: unknown')"
    fi
}

governor() {
    for g in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor; do
        echo performance | sudo tee "$g" >/dev/null
    done
    echo "governor set to performance"
}

fix_clock() {
    local khz=$1
    governor
    for pol in /sys/devices/system/cpu/cpufreq/policy*; do
        echo "$khz" | sudo tee "$pol/scaling_max_freq" >/dev/null   # max first (min <= max must hold)
        echo "$khz" | sudo tee "$pol/scaling_min_freq" >/dev/null
    done
    echo "clock fixed at $khz kHz (performance governor)"
}

restore_clock() {
    for pol in /sys/devices/system/cpu/cpufreq/policy*; do
        cat "$pol/cpuinfo_max_freq" | sudo tee "$pol/scaling_max_freq" >/dev/null
        cat "$pol/cpuinfo_min_freq" | sudo tee "$pol/scaling_min_freq" >/dev/null
    done
    echo "clock limits restored to the hardware range"
}

PIWHEELS=https://www.piwheels.org/simple
PYPI=https://pypi.org/simple

platform_info() {
    ARCH=$(dpkg --print-architecture 2>/dev/null || uname -m)
    PYBITS=$(python3 -c 'import struct; print(struct.calcsize("P") * 8)')
    PYVER=$(python3 -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
    echo "OS architecture: $ARCH   python3: $PYVER ($PYBITS-bit)   kernel: $(uname -m)"
}

gmpy2_ok() {
    .venv/bin/python -c "import gmpy2" 2>/dev/null
}

install() {
    platform_info
    echo "== needs internet (college Wi-Fi) for apt and pip; the measurements later need none"
    PKGS="python3-venv python3-pip"
    if [ "$ARCH" = "armhf" ]; then
        # piwheels' numpy for armv7l links against these system libraries
        PKGS="$PKGS libopenblas0-pthread libgfortran5"
    fi
    sudo apt-get update
    # shellcheck disable=SC2086
    sudo apt-get install -y $PKGS

    GMPY2_FROM=pip
    if [ "$ARCH" = "armhf" ]; then
        # No gmpy2 wheel exists for 32-bit ARM (PyPI or piwheels): use Debian's package, seen by the
        # venv through --system-site-packages; if apt cannot install it, build gmpy2 from source below.
        if sudo apt-get install -y python3-gmpy2; then
            GMPY2_FROM=apt
        else
            echo "!! apt could not install python3-gmpy2: gmpy2 will be built from source"
            GMPY2_FROM=source
        fi
        python3 -m venv --clear --system-site-packages .venv
    else
        python3 -m venv --clear .venv
    fi
    PIP=".venv/bin/pip --disable-pip-version-check"
    FIND=""
    [ -d wheels ] && FIND="--find-links wheels"

    echo "== Python packages (bundled wheels / piwheels / PyPI; any package without a wheel is built from source)"
    if [ "$GMPY2_FROM" = "pip" ]; then
        # shellcheck disable=SC2086
        $PIP install $FIND --index-url "$PYPI" --extra-index-url "$PIWHEELS" -r requirements-pi.txt
    else
        grep -v '^gmpy2==' requirements-pi.txt > .venv/requirements-no-gmpy2.txt
        # shellcheck disable=SC2086
        $PIP install $FIND --index-url "$PIWHEELS" --extra-index-url "$PYPI" -r .venv/requirements-no-gmpy2.txt
    fi

    if [ "$GMPY2_FROM" = "source" ] || ! gmpy2_ok; then
        echo "== building gmpy2 from source (a few minutes)"
        sudo apt-get install -y libgmp-dev libmpfr-dev libmpc-dev python3-dev build-essential
        GMPY2_PIN=$(grep '^gmpy2==' requirements-pi.txt | cut -d= -f3)
        $PIP install --index-url "$PYPI" --no-binary gmpy2 "gmpy2==$GMPY2_PIN" || true
        GMPY2_FROM=source
    fi
    if ! gmpy2_ok; then
        echo
        echo "ERROR: gmpy2 cannot be imported in .venv."
        echo "  Try by hand (with internet):  sudo apt install python3-gmpy2"
        echo "  then run  bash scripts/pi_setup.sh  again (it creates .venv with --system-site-packages)."
        exit 1
    fi
    echo "$GMPY2_FROM" > .venv/gmpy2_source.txt
    echo "== installed versions (compared with the laptop's pins)"
    .venv/bin/python - <<'PY'
from scripts.env_report import library_details
for dist, d in library_details().items():
    if "error" in d:
        raise SystemExit(f"ERROR: {d['error']}")
    note = "  <-- differs from the laptop's pin (recorded in every env.json)" if d["differs_from_pin"] else ""
    extra = f" [{d['mp_version']}]" if "mp_version" in d else ""
    print(f"  {dist:<13} {d['version']:<10} pinned {d['pinned']:<8} from {d['source']}{extra}{note}")
print("python deps OK")
PY
}

case "${1:-all}" in
    check)         check ;;
    governor)      governor ;;
    fix-clock)     fix_clock "${2:?usage: $0 fix-clock <kHz>}" ;;
    restore-clock) restore_clock ;;
    all)
        install
        governor
        echo "== clock: the router has no internet, so the Pi's clock is set from the laptop before every run"
        echo "   (scripts/pi_run_all.sh does this; by hand: sudo .venv/bin/python -m scripts.clock_sync --server <MAC_IP>)"
        check
        echo
        echo "Setup done. Next (still on college Wi-Fi): .venv/bin/python -m pytest -q   (see PI_README.txt, step A)"
        ;;
    *) echo "usage: $0 [all|check|governor|fix-clock <kHz>|restore-clock]" >&2; exit 2 ;;
esac
