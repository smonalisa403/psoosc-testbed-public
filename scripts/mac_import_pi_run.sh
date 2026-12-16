#!/usr/bin/env bash
# Laptop: import a Pi results tarball (made by scripts/pi_run_all.sh) after the run day.
#
#   bash scripts/mac_import_pi_run.sh /Volumes/<PENDRIVE>/pi_run_<time>.tar.gz
#
# Unpacks it into results/pi_runs/pi_run_<time>/ (kept whole: logs, clock sync, throttle log, run_info.json)
# and copies the benchmark files of the attempt that counts (attempt_normal or attempt_600MHz, never
# discarded_normal_clock/) into results/raw/, where analysis/ reads them.
set -euo pipefail
cd "$(dirname "$0")/.."
TAR="${1:?usage: bash scripts/mac_import_pi_run.sh <path to pi_run_<time>.tar.gz>}"
[ -f "$TAR" ] || { echo "not found: $TAR"; exit 1; }
mkdir -p results/pi_runs results/raw
NAME=$(tar tzf "$TAR" | head -1 | cut -d/ -f1)
case "$NAME" in pi_run_*) ;; *) echo "unexpected tarball content ($NAME)"; exit 1 ;; esac
tar xzf "$TAR" -C results/pi_runs
RUN="results/pi_runs/$NAME"
echo "unpacked: $RUN"
n=0
for att in "$RUN"/attempt_*; do
    [ -d "$att/raw" ] || continue
    for f in "$att"/raw/*; do
        [ -e "results/raw/$(basename "$f")" ] && { echo "  exists, skipped: $(basename "$f")"; continue; }
        cp "$f" results/raw/ && n=$((n + 1))
    done
    echo "  from $(basename "$att"): copied into results/raw/"
done
echo "$n file(s) copied into results/raw/"
python3 - "$RUN/run_info.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print("clock decision:", d.get("clock_decision"))
for name, a in d.get("attempts", {}).items():
    bad = [s["step"] for s in a.get("steps", []) if s.get("exit") != "0"]
    th = a.get("throttle", {})
    print(f"  {name}: failed steps {bad or 'none'}; throttled {th.get('throttled')}; "
          f"max temp {th.get('temp_c_max')} C; ARM clock {th.get('arm_hz_min')}-{th.get('arm_hz_max')} Hz")
PY
