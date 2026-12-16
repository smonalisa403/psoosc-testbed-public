"""Correct the ``methodology`` block of an env.json written before per-row iteration counts
were recorded (bench/common.py before "M2: fixes").

Older env.json files gave the harness defaults (100 / 5 x 1000) as the methodology even
when a benchmark (bench_batch) used other counts per row. The CSV next to the env.json
always had the true per-row counts; this script copies them into the env.json in the
current format and records that it did so. No measurement is changed.

Usage: python -m scripts.fix_env_iterations results/raw/batch_<host>_<ts>_env.json [--rule TEXT]
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path


def per_row_methodology(csv_path: Path) -> dict:
    with csv_path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    id_keys = [k for k in ("mode", "n", "k", "variant") if k in rows[0]]
    per_row = [{"name": r["name"], **{k: (int(r[k]) if k in ("n", "k") else r[k]) for k in id_keys},
                "warmup": int(r["warmup"]), "runs": int(r["runs"]), "iters": int(r["iters"]),
                "inner": int(r["inner"])} for r in rows]
    distinct = {(r["warmup"], r["runs"], r["iters"]) for r in per_row}
    m = {"timer": "time.perf_counter_ns", "gc_disabled_in_timed_loops": True}
    if len(distinct) == 1:
        w, ru, it = distinct.pop()
        m.update({"warmup": w, "runs": ru, "iters": it})
    else:
        m.update({"warmup": "varies", "runs": "varies", "iters": "varies"})
    m["iterations_per_row"] = per_row
    return m


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("env_json", type=Path)
    ap.add_argument("--rule", default=None, help="iterations_rule text to record")
    ns = ap.parse_args(argv)
    env = json.loads(ns.env_json.read_text())
    csv_path = ns.env_json.with_name(env["csv"])
    old = env.get("methodology")
    env["methodology"] = per_row_methodology(csv_path)
    if ns.rule:
        env["iterations_rule"] = ns.rule
    env["methodology_corrected"] = {
        "by": "scripts/fix_env_iterations.py",
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "reason": "the original methodology block gave the harness defaults, not the per-row counts in the CSV",
        "original": old,
    }
    ns.env_json.write_text(json.dumps(env, indent=2) + "\n")
    print(f"updated {ns.env_json}: {env['methodology']['warmup']}/{env['methodology']['runs']}/"
          f"{env['methodology']['iters']}, {len(env['methodology']['iterations_per_row'])} rows")


if __name__ == "__main__":
    main()
