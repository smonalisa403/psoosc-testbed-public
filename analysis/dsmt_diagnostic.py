"""Cache diagnostic for the bimodal Register / Revoke-1 latencies at N = 10^6 (DIAGNOSTIC, not a main
result). Reads results/raw/diagnostic/ (bench_dsmt --diagnostic ... --count-pages K) and the main
tuned run, writes results/tables/diagnostic/dsmt_cache_diagnostic.{md,tex}.

Not run for M4: the diagnostic run was stopped before it saved any data (see DEVIATIONS.md).

Slow sample: latency > SLOW_MS (the gap between the two clusters, about 0.3-0.8 ms, in every run).

Usage: python -m analysis.dsmt_diagnostic [--host LABEL]
"""

from __future__ import annotations

import argparse
import statistics
from pathlib import Path

from analysis.common import TABLE_DIR, merged_rows, ms, read_rows, write_table
from analysis.make_figures import DIAG_DIR, row_samples_ms
from analysis.make_tables import _main_dsmt
from bench.common import RAW_DIR, default_host

SLOW_MS = 0.5
N = 10**6
OPS = ("register", "revoke_1", "revoke_3")
LABEL = {"register": "Register", "revoke_1": "Revoke, 1 pseudonym", "revoke_3": "Revoke, 3 pseudonyms"}


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}"


def _mean(rows, key) -> float:
    vals = [float(r[key]) for r in rows if r.get(key) not in (None, "")]
    return statistics.fmean(vals) if vals else float("nan")


def diagnostic_table(host: str, raw_dir: Path = RAW_DIR, diag_dir: Path = DIAG_DIR,
                     out_dir: Path = TABLE_DIR / "diagnostic") -> str:
    main_rows, _, cache = _main_dsmt(merged_rows("dsmt", host, raw_dir))
    timed = [(f"main run ({cache})", raw_dir,
              next(r["source_csv"] for r in main_rows if r["name"] == "register" and int(r["N"]) == N))]
    for f in sorted(diag_dir.glob(f"dsmt_{host}_*_N{N}.csv")):
        rows = read_rows(f)
        if rows and rows[0].get("diagnostic"):
            timed.append((f"diagnostic ({rows[0]['sqlite_cache_mb']} MB)", diag_dir, f.name))
    pages = {}
    for f in sorted(diag_dir.glob(f"dsmt_pages_{host}_*_N{N}.csv")):
        rows = read_rows(f)
        if rows:
            pages[rows[0]["sqlite_cache_mb"]] = (f, rows)

    # Timed rows: median, p95, share of slow samples.
    t_rows, sources = [], []
    for label, d, name in timed:
        sources.append(d / name)
        for op in OPS:
            x = row_samples_ms(d, name, op, N)
            x_sorted = sorted(x)
            p95 = x_sorted[int(0.95 * (len(x_sorted) - 1))]
            t_rows.append([label, LABEL[op], ms(statistics.median(x) * 1e6), ms(p95 * 1e6),
                           f"{100 * sum(v > SLOW_MS for v in x) / len(x):.1f}%"])
    md = write_table("dsmt_cache_diagnostic", ["Run", "Operation", "Median (ms)", "p95 (ms)",
                                               f"Samples > {SLOW_MS} ms"],
                     t_rows, caption="DIAGNOSTIC: timed rows at N = 10^6, main run vs page-cache diagnostic runs",
                     sources=sources, out_dir=out_dir,
                     notes=["Timed rows: 100 warm-up + 5 × 1000 samples each, rollback after every sample. "
                            "Diagnostic runs measured only register, revoke_1 and revoke_3."])

    # Page counters, per configuration and operation; fast vs slow samples.
    p_rows, p_src = [], []
    for mb, (f, rows) in sorted(pages.items(), key=lambda kv: int(kv[0])):
        p_src.append(f)
        for op in OPS:
            sel = [r for r in rows if r["op"] == op]
            for part, sub in (("all", sel), ("fast", [r for r in sel if float(r["ns"]) / 1e6 <= SLOW_MS]),
                              ("slow", [r for r in sel if float(r["ns"]) / 1e6 > SLOW_MS])):
                if not sub:
                    continue
                p_rows.append([f"{mb} MB", LABEL[op], part, len(sub),
                               ms(statistics.median(float(r["ns"]) for r in sub)),
                               _f(_mean(sub, "ledger_miss")), _f(_mean(sub, "index_miss")),
                               _f(_mean(sub, "ledger_hit") + _mean(sub, "index_hit"), 1),
                               _f(_mean(sub, "ledger_write") + _mean(sub, "index_write"), 1),
                               _f(_mean(sub, "inblock")), _f(_mean(sub, "oublock")),
                               _f(_mean(sub, "wal_ledger_bytes") / 1e6), _f(_mean(sub, "wal_index_bytes") / 1e6)])
    md += "\n" + write_table(
        "dsmt_cache_diagnostic",
        ["Cache", "Operation", "Samples", "n", "Median (ms)", "Ledger misses/op", "Index misses/op",
         "Cache hits/op", "Pages written/op", "Block reads/op", "Block writes/op", "Ledger WAL (MB)",
         "Index WAL (MB)"],
        p_rows, caption="DIAGNOSTIC: SQLite page-cache counters per operation at N = 10^6 (untimed pass)",
        sources=p_src, out_dir=out_dir, append=True, label="dsmt-cache-pages",
        notes=["Untimed pass after the timed rows: 1000 samples per operation, rollback after every sample. "
               "Misses / hits / pages written: sqlite3_db_status CACHE_MISS / CACHE_HIT / CACHE_WRITE of the ledger "
               "and RTA-index connections, reset before each sample. Block reads / writes: getrusage "
               "ru_inblock / ru_oublock deltas (physical I/O). WAL: size of the -wal file before the sample.",
               f"fast / slow: samples at most / above {SLOW_MS} ms in this pass."])
    return md


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=default_host())
    ns = ap.parse_args(argv)
    print(diagnostic_table(ns.host))


if __name__ == "__main__":
    main()
