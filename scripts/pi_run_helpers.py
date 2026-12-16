"""Helpers for scripts/pi_run_all.sh (standard library only).

    python -m scripts.pi_run_helpers throttle-check <throttle_log.csv>
        Reads the 1-second monitor log (utc, temp_c, throttled, arm_hz). Prints a JSON summary.
        Exit 0: no throttling seen; 1: throttling / frequency capping / soft temperature limit seen
        (bits 1-3 of get_throttled, or bits 17-19 newly set); 3: under-voltage seen (bit 0 or bit 16 newly set).

    python -m scripts.pi_run_helpers run-info <run dir> key=value ...
        Writes <run dir>/run_info.json: the key=value pairs, every attempt's steps.csv and throttle summary,
        and the files collected in <run dir>/system/.

get_throttled bits: 0 under-voltage now, 1 ARM frequency capped now, 2 throttled now, 3 soft temperature
limit now; 16-19 the same "has occurred since boot".
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path


def throttle_summary(path: Path) -> dict:
    rows = []
    with path.open() as f:
        for r in csv.DictReader(f):
            try:
                rows.append((r["utc"], float(r["temp_c"]), int(r["throttled"], 16), int(r["arm_hz"])))
            except (KeyError, ValueError):
                continue
    if not rows:
        return {"samples": 0, "throttled": False, "under_voltage": False}
    first = rows[0][2]
    now_bits = 0
    for _, _, th, _ in rows:
        now_bits |= th & 0xF
    new_sticky = 0
    for _, _, th, _ in rows:
        new_sticky |= (th & ~first) & 0xF0000
    under_voltage = bool(now_bits & 0x1 or new_sticky & 0x10000)
    throttled = bool(now_bits & 0xE or new_sticky & 0xE0000)
    temps = [t for _, t, _, _ in rows]
    hz = [h for _, _, _, h in rows]
    events = [{"utc": u, "temp_c": t, "throttled": hex(th), "arm_hz": h}
              for u, t, th, h in rows if th & 0xF][:20]
    return {"samples": len(rows), "first_utc": rows[0][0], "last_utc": rows[-1][0],
            "throttled_first": hex(first), "throttled_last": hex(rows[-1][2]),
            "current_bits_seen": hex(now_bits), "sticky_bits_newly_set": hex(new_sticky),
            "throttled": throttled, "under_voltage": under_voltage,
            "temp_c_max": max(temps), "temp_c_min": min(temps),
            "arm_hz_min": min(hz), "arm_hz_max": max(hz), "first_events": events}


def cmd_throttle_check(path: str) -> int:
    s = throttle_summary(Path(path))
    print(json.dumps(s, indent=2))
    if s["under_voltage"]:
        return 3
    return 1 if s["throttled"] else 0


def cmd_run_info(run_dir: str, pairs: list[str]) -> int:
    run = Path(run_dir)
    info: dict = {}
    for kv in pairs:
        k, _, v = kv.partition("=")
        info[k] = v
    attempts = {}
    for att in sorted(list(run.glob("attempt_*")) + list(run.glob("discarded_*/attempt_*"))):
        a: dict = {"path": str(att.relative_to(run))}
        steps = att / "steps.csv"
        if steps.exists():
            with steps.open() as f:
                a["steps"] = list(csv.DictReader(f))
        log = att / "throttle_log.csv"
        if log.exists():
            a["throttle"] = throttle_summary(log)
        a["raw_files"] = sorted(q.name for q in (att / "raw").glob("*.csv")) if (att / "raw").exists() else []
        attempts[a["path"]] = a
    info["attempts"] = attempts
    sysdir = run / "system"
    if sysdir.exists():
        info["system"] = {q.name: q.read_text(errors="replace") for q in sorted(sysdir.iterdir()) if q.is_file()}
    (run / "run_info.json").write_text(json.dumps(info, indent=2) + "\n")
    print(f"wrote {run / 'run_info.json'}")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) >= 2 and argv[0] == "throttle-check":
        return cmd_throttle_check(argv[1])
    if len(argv) >= 2 and argv[0] == "run-info":
        return cmd_run_info(argv[1], argv[2:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
