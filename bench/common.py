"""Timing harness (README: Measurement methodology, B-FAIL methodology).

* Timer: ``time.perf_counter_ns()``; garbage collection disabled inside timed loops.
* Each operation: ``warmup`` untimed iterations (default 100), then ``runs`` x ``iters`` timed
  iterations (default 5 x 1000). Fresh random inputs are generated *before* each timed loop.
* Statistics over all samples: mean, std, median, p95, min, max (ns).
* ``inner > 1`` (sub-microsecond primitives only): one sample is the time of ``inner`` calls
  on distinct inputs divided by ``inner``, so the timer's own overhead does not dominate.

Every run writes, under ``results/raw/`` (``results/quick/`` with ``--quick``):
    <bench>_<host>_<UTC timestamp>.csv           one row per measured operation/configuration
    <bench>_<host>_<UTC timestamp>_env.json      environment record (scripts/env_report.py)
    <bench>_<host>_<UTC timestamp>_samples.csv.gz  every raw sample (ns)
"""

from __future__ import annotations

import argparse
import csv
import gc
import gzip
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from datetime import timedelta

from psoosc.units import ms_unit
from scripts.env_report import collect_env, host_label, on_ac_power, power_events_since, throttled

REPO = Path(__file__).resolve().parent.parent
RAW_DIR = REPO / "results" / "raw"
QUICK_DIR = REPO / "results" / "quick"

DEFAULT_WARMUP, DEFAULT_RUNS, DEFAULT_ITERS = 100, 5, 1000
QUICK_WARMUP, QUICK_RUNS, QUICK_ITERS = 10, 1, 100

STAT_FIELDS = ("mean_ns", "std_ns", "median_ns", "p95_ns", "min_ns", "max_ns")


def default_host() -> str:
    """Non-identifying host label, e.g. 'darwin-arm64' or, on the lab's Pi (32-bit armhf Python on the
    64-bit rpi-v8 kernel), 'linux-armv7l-armhf32' (scripts.env_report.host_label; no hostname)."""
    return host_label()


POWER_MAX_ATTEMPTS = 3
POWER_STABLE_S = 120   # AC without a battery or sleep event for this long before a row starts
POWER_POLL_S = 10


class PowerError(RuntimeError):
    """--require-ac: a row could not be measured on uninterrupted AC power."""


class ThrottledError(RuntimeError):
    """The Raspberry Pi reported throttling during the run (vcgencmd get_throttled)."""


# ------------------------------------------------------------------ statistics

def summarize(samples: Sequence[float]) -> dict[str, float]:
    """mean, std (sample), median, p95 (inclusive quantile), min, max."""
    xs = list(samples)
    if not xs:
        raise ValueError("no samples")
    p95 = statistics.quantiles(xs, n=100, method="inclusive")[94] if len(xs) > 1 else xs[0]
    return {
        "mean_ns": statistics.fmean(xs),
        "std_ns": statistics.stdev(xs) if len(xs) > 1 else 0.0,
        "median_ns": statistics.median(xs),
        "p95_ns": p95,
        "min_ns": min(xs),
        "max_ns": max(xs),
    }


def timer_overhead_ns(reps: int = 10_000) -> float:
    """Median of an empty timed region (two back-to-back perf_counter_ns calls)."""
    pc = time.perf_counter_ns
    xs = []
    for _ in range(reps):
        t0 = pc()
        t1 = pc()
        xs.append(t1 - t0)
    return statistics.median(xs)


# ------------------------------------------------------------------ configuration

@dataclass
class BenchConfig:
    bench: str
    host: str
    quick: bool
    warmup: int
    runs: int
    iters: int
    out_dir: Path
    args: dict = field(default_factory=dict)
    only: frozenset[str] | None = None  # measure only these row names (re-runs of single rows)


def parse_args(bench: str, description: str,
               add_args: Callable[[argparse.ArgumentParser], None] | None = None,
               argv: Sequence[str] | None = None) -> tuple[BenchConfig, argparse.Namespace]:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--quick", action="store_true",
                   help=f"testing only: {QUICK_WARMUP} warm-up, {QUICK_RUNS} run x {QUICK_ITERS}; "
                        "writes to results/quick/")
    p.add_argument("--host", default=default_host(), help="host label used in file names")
    p.add_argument("--out", type=Path, default=None, help="output directory")
    p.add_argument("--require-ac", action="store_true",
                   help="macOS: start a row only after AC power has been stable for "
                        f"{POWER_STABLE_S} s, and re-measure it (up to {POWER_MAX_ATTEMPTS} attempts) if "
                        "pmset's log shows the Mac on battery or asleep at any time during it")
    p.add_argument("--only", nargs="+", default=None, metavar="NAME",
                   help="measure only the rows with these names (re-running single rows)")
    if add_args:
        add_args(p)
    ns = p.parse_args(argv)
    if ns.quick:
        warmup, runs, iters = QUICK_WARMUP, QUICK_RUNS, QUICK_ITERS
    else:
        warmup, runs, iters = DEFAULT_WARMUP, DEFAULT_RUNS, DEFAULT_ITERS
    out = ns.out or (QUICK_DIR if ns.quick else RAW_DIR)
    cfg = BenchConfig(bench=bench, host=ns.host, quick=ns.quick, warmup=warmup, runs=runs,
                      iters=iters, out_dir=out,
                      args={k: (str(v) if isinstance(v, Path) else v) for k, v in vars(ns).items()},
                      only=frozenset(ns.only) if ns.only else None)
    return cfg, ns


# ------------------------------------------------------------------ measurement

class Recorder:
    """Collects measured rows and raw samples for one benchmark run, then writes them."""

    def __init__(self, cfg: BenchConfig) -> None:
        self.cfg = cfg
        self.rows: list[dict[str, Any]] = []
        self.samples: list[tuple[int, int, float]] = []  # (row_id, run, ns)
        self.started = datetime.now(timezone.utc)
        self.throttled_before = throttled()
        self.timer_overhead_ns = timer_overhead_ns()
        self.in_warmup = False  # readable by before/after hooks
        self.env_extra: dict[str, Any] = {}  # bench-specific additions to env.json
        self.require_ac = bool(cfg.args.get("require_ac"))
        self.power_remeasured: list[dict[str, Any]] = []  # rows discarded for power/sleep events
        self.power_wait_s = 0.0  # time spent waiting for stable AC before rows (untimed)
        self.suffix = ""  # appended to the file stem (e.g. one file per size in bench_dsmt)

    def _wait_for_stable_ac(self, name: str) -> None:
        waited = False
        t0 = time.monotonic()
        while True:
            since = datetime.now().astimezone() - timedelta(seconds=POWER_STABLE_S)
            if on_ac_power() is not False and not power_events_since(since):
                if waited:
                    self.power_wait_s += time.monotonic() - t0
                    print(f"  [{name}] AC power stable, starting", flush=True)
                return
            if not waited:
                print(f"  [{name}] waiting for {POWER_STABLE_S} s of uninterrupted AC power ...", flush=True)
                waited = True
            time.sleep(POWER_POLL_S)

    def measure(self, name: str, make_inputs: Callable[[int], Sequence[Any]],
                fn: Callable[[Any], Any], *, inner: int = 1,
                before: Callable[[Any], None] | None = None,
                after: Callable[[Any, Any], None] | None = None,
                warmup: int | None = None, runs: int | None = None, iters: int | None = None,
                meta: dict[str, Any] | None = None, verbose: bool = True) -> dict[str, Any] | None:
        """Time ``fn(x)`` for fresh inputs ``x``.

        make_inputs(k) -> k fresh inputs (called before each timed loop, untimed).
        before(x)      -> untimed hook run just before each sample (e.g. set the fake clock);
                          not supported with inner > 1.
        after(x, r)    -> untimed hook run after each sample with fn's result (e.g. record counts,
                          check correctness); not supported with inner > 1.
        """
        cfg = self.cfg
        if cfg.only is not None and name not in cfg.only:
            return None
        warmup = cfg.warmup if warmup is None else warmup
        runs = cfg.runs if runs is None else runs
        iters = cfg.iters if iters is None else iters
        if inner > 1 and (before or after):
            raise ValueError("before/after hooks need inner == 1")
        pc = time.perf_counter_ns

        def loop(inputs: Sequence[Any], out: list[float] | None) -> None:
            if inner == 1:
                for x in inputs:
                    if before:
                        before(x)
                    t0 = pc()
                    r = fn(x)
                    t1 = pc()
                    if out is not None:
                        out.append(float(t1 - t0))
                    if after:
                        after(x, r)
            else:
                for b in range(0, len(inputs), inner):
                    block = inputs[b:b + inner]
                    t0 = pc()
                    for x in block:
                        fn(x)
                    t1 = pc()
                    if out is not None:
                        out.append((t1 - t0) / len(block))

        def guarded(inputs, out) -> None:
            gc.collect()
            gc.disable()
            try:
                loop(inputs, out)
            finally:
                gc.enable()

        for attempt in range(1, POWER_MAX_ATTEMPTS + 1):
            if self.require_ac:
                self._wait_for_stable_ac(name)
            started = datetime.now().astimezone().replace(microsecond=0) - timedelta(seconds=1)
            if warmup:
                self.in_warmup = True
                try:
                    guarded(make_inputs(warmup * inner), None)
                finally:
                    self.in_warmup = False
            all_samples: list[float] = []
            run_medians: list[float] = []
            per_run: list[list[float]] = []
            for run in range(runs):
                inputs = make_inputs(iters * inner)          # fresh random inputs, untimed
                got: list[float] = []
                guarded(inputs, got)
                run_medians.append(statistics.median(got))
                all_samples.extend(got)
                per_run.append(got)
            if not self.require_ac:
                break
            events = power_events_since(started)
            if not events and on_ac_power() is not False:
                break
            self.power_remeasured.append({"name": name, **(meta or {}), "attempt": attempt,
                                          "started": started.isoformat(), "events": events[:10]})
            print(f"  [{name}] battery or sleep during the row ({len(events)} event(s)); "
                  f"discarded, re-measuring", flush=True)
        else:
            raise PowerError(f"{name}: no attempt ran on uninterrupted AC power")
        return self.add_row(name, per_run, meta=meta, warmup=warmup, iters=iters, inner=inner,
                            verbose=verbose)

    def add_row(self, name: str, per_run: Sequence[Sequence[float]], *, meta: dict[str, Any] | None = None,
                warmup: int, iters: int, inner: int = 1, verbose: bool = True,
                extra: dict[str, Any] | None = None) -> dict[str, Any]:
        """Record one row from samples (ns) measured elsewhere, one list per run. ``extra`` columns
        (e.g. counts) are appended after the statistics."""
        row_id = len(self.rows)
        all_samples: list[float] = []
        for run, got in enumerate(per_run):
            self.samples.extend((row_id, run, s) for s in got)
            all_samples.extend(got)
        run_medians = [statistics.median(got) for got in per_run]
        runs = len(per_run)

        row: dict[str, Any] = {"name": name}
        row.update(meta or {})
        row.update(summarize(all_samples))
        row.update({"n_samples": len(all_samples), "warmup": warmup, "runs": runs,
                    "iters": iters, "inner": inner,
                    "run_median_spread_ns": max(run_medians) - min(run_medians)})
        row.update(extra or {})
        self.rows.append(row)
        if verbose:
            desc = " ".join(f"{k}={v}" for k, v in (meta or {}).items())
            print(f"  {name:<28} {desc:<40} median {fmt_ns(row['median_ns']):>10}  "
                  f"p95 {fmt_ns(row['p95_ns']):>10}  (n={len(all_samples)})", flush=True)
        return row

    # -------------------------------------------------------------- output
    def methodology(self) -> dict[str, Any]:
        """Iteration counts actually used. warmup/runs/iters at the top level only when every
        row used the same values; the per-row list is always given."""
        id_keys = [k for k in ("mode", "scenario", "n", "k", "variant", "N", "directory", "sqlite_cache_mb") if any(k in r for r in self.rows)]
        per_row = [{"name": r["name"], **{k: r[k] for k in id_keys if k in r},
                    "warmup": r["warmup"], "runs": r["runs"], "iters": r["iters"], "inner": r["inner"]}
                   for r in self.rows]
        distinct = {(r["warmup"], r["runs"], r["iters"]) for r in per_row}
        m: dict[str, Any] = {"timer": "time.perf_counter_ns", "gc_disabled_in_timed_loops": True}
        if len(distinct) == 1:
            w, ru, it = distinct.pop()
            m.update({"warmup": w, "runs": ru, "iters": it})
        else:
            m.update({"warmup": "varies", "runs": "varies", "iters": "varies"})
        m["iterations_per_row"] = per_row
        return m

    def stem(self) -> str:
        ts = self.started.strftime("%Y%m%dT%H%M%SZ")
        return f"{self.cfg.bench}_{self.cfg.host}_{ts}{self.suffix}"

    def write(self) -> Path:
        if not self.rows:
            raise RuntimeError("nothing measured (check --only)")
        after = throttled()
        if not _throttle_ok(self.throttled_before, after):
            raise ThrottledError(f"throttling detected: before={self.throttled_before} after={after}; "
                                 "run discarded")
        out = self.cfg.out_dir
        out.mkdir(parents=True, exist_ok=True)
        stem = self.stem()
        csv_path = out / f"{stem}.csv"
        keys: list[str] = []
        for r in self.rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with csv_path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for r in self.rows:
                w.writerow(r)
        with gzip.open(out / f"{stem}_samples.csv.gz", "wt", newline="") as f:
            w = csv.writer(f)
            w.writerow(["row_id", "name", "run", "ns"])
            names = [r["name"] for r in self.rows]
            for row_id, run, ns in self.samples:
                w.writerow([row_id, names[row_id], run, f"{ns:.1f}"])
        env = collect_env(self.cfg.args)
        env.update({
            "bench": self.cfg.bench,
            "host_label": self.cfg.host,
            "quick": self.cfg.quick,
            "methodology": self.methodology(),
            "timer_overhead_ns": self.timer_overhead_ns,
            "started_utc": self.started.isoformat(timespec="seconds"),
            "throttled_before": self.throttled_before,
            "throttled_after": after,
            "csv": csv_path.name,
            "only": sorted(self.cfg.only) if self.cfg.only else None,
            "require_ac": self.require_ac,
            "power_remeasured": self.power_remeasured,
            "power_wait_s": round(self.power_wait_s, 1),
        })
        env.update(self.env_extra)
        (out / f"{stem}_env.json").write_text(json.dumps(env, indent=2) + "\n")
        print(f"wrote {csv_path.relative_to(REPO) if csv_path.is_relative_to(REPO) else csv_path}")
        return csv_path


def _throttle_ok(before: str | None, after: str | None) -> bool:
    """No vcgencmd → nothing to check. Otherwise the value must be unchanged and the
    'currently throttled / capped / under-voltage' bits (0-3) must be clear."""
    if after is None:
        return True
    try:
        val = int(after.split("=")[1], 16)
    except (IndexError, ValueError):
        return False
    return before == after and (val & 0xF) == 0


def fmt_ns(ns: float) -> str:
    """Console format of a time measured in ns: always ms (README: Measurement methodology)."""
    return ms_unit(ns)


def banner(cfg: BenchConfig) -> None:
    mode = "QUICK (testing only)" if cfg.quick else "FULL"
    print(f"[{cfg.bench}] host={cfg.host} {mode}: warm-up {cfg.warmup}, "
          f"{cfg.runs} runs x {cfg.iters} iterations; python {sys.version.split()[0]}", flush=True)
