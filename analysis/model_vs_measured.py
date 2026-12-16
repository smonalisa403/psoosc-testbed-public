"""Cost model vs measured times, and operation counts vs the paper's Table V.

1. Counts the primitive operations each phase actually performs: every phase of
   ``bench/bench_phases.py`` (same definitions) and Un-SignCryption of batches of n, run once
   under ``psoosc.opcount.count_ops``.
2. Model = Σ count × median primitive time (latest primitives CSV of the host).
   Gap = (measured − model) / measured, with "measured" the phase median (latest phases / batch CSV).
   The gap is the cost the model does not see: Python call overhead, byte concatenation and
   XOR, object creation, ledger look-ups and pre-checks.
3. Compares Off-Sign, On-Sign and Un-SignCryption counts with Table V of the paper
   (Esmc = mul_G + mul, Ehc = H1..H6, Einvc = inv, Eepac = point additions) and lists every difference.

The msk source (EmulatedKeySource.enroll / .reproduce: biometric template, fuzzy extractors, PUF)
is counted as its own operation and priced with its primitives row, so phases that protect or
recover the msk are modelled too.

Usage: python -m analysis.model_vs_measured [--host LABEL]
Writes results/tables/{model_vs_measured,opcounts_vs_paper}.{md,tex} and model_vs_measured.csv.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import itertools
import secrets
from collections import Counter

from psoosc.msk import EmulatedKeySource
from psoosc.opcount import count_ops, paper_classes
from psoosc.rsu import RSU
from psoosc.pseudonym import LedgerDirectory
from psoosc.rta import make_system
from psoosc.vehicle import Vehicle

from analysis.common import TABLE_DIR, current_rows, merged_rows, ms, write_table
from bench.bench_batch import N_VALUES
from bench.bench_phases import T0, SettableClock, build_phases, rid
from bench.common import QUICK_DIR, RAW_DIR, default_host

MSG_LEN = 100

OP_ORDER = ("mul_G", "mul", "point_add", "point_add_inf", "point_eq", "compress", "decompress",
            "inv", "mul_mod", "add_mod", "H1", "H2", "H3", "H4", "H5", "H5_enc", "H6",
            "xor", "cat_field", "ct_new", "msk_enroll", "msk_reproduce")


@contextlib.contextmanager
def count_all():
    """count_ops() plus the msk source's enroll/reproduce."""
    with count_ops() as c:
        saved = {}
        for meth, op in (("enroll", "msk_enroll"), ("reproduce", "msk_reproduce")):
            orig = getattr(EmulatedKeySource, meth)
            saved[meth] = orig

            def wrapper(self, *a, _orig=orig, _op=op, **kw):
                c[_op] += 1
                return _orig(self, *a, **kw)
            setattr(EmulatedKeySource, meth, wrapper)
        try:
            yield c
        finally:
            for meth, orig in saved.items():
                setattr(EmulatedKeySource, meth, orig)


def phase_counts() -> dict[tuple[str, str], Counter]:
    out = {}
    for mode in ("faithful", "optimized"):
        for ph in build_phases(mode, MSG_LEN, itertools.count()):
            xs = ph.make_inputs(3)
            for x in xs[:2]:  # warm (fills the optimized-mode caches), as in the benchmark
                if ph.before:
                    ph.before(x)
                r = ph.fn(x)
                if ph.after:
                    ph.after(x, r)
            x = xs[2]
            if ph.before:
                ph.before(x)
            with count_all() as c:
                r = ph.fn(x)
            if ph.after:
                ph.after(x, r)
            out[(ph.name, mode)] = Counter(c)
    return out


def batch_counts(mode: str) -> dict[tuple[str, int], Counter]:
    rta, registry, directory = make_system(msg_len=MSG_LEN)
    clock = SettableClock()
    rsu = RSU(rid(), rta.params, LedgerDirectory(registry, rta), mode=mode, clock=clock)
    rsu.finish_registration(rta.register_rsu(rsu.make_request()))
    vehicles = []
    for _ in range(50):
        v = Vehicle(rid(), rta.params, directory, mode="optimized")
        v.finish_registration(rta.register_vehicle(v.make_request()))
        vehicles.append(v)
    for v in vehicles:  # warm the RSU's ledger cache, as in the benchmark's steady state
        rsu.directory.resolve(v.PID)
    out = {}
    t = T0
    for n in N_VALUES:
        for name, fn in (("batch", rsu.unsigncrypt), ("individual", rsu.unsigncrypt_individual)):
            t += 3000
            clock.t = t
            cts = [vehicles[i % 50].signcrypt(secrets.token_bytes(MSG_LEN), rsu.ID_rsu, Ts=t)
                   for i in range(n)]
            with count_all() as c:
                verdicts = fn(cts)
            assert all(v.accepted for v in verdicts)
            out[(name, n)] = Counter(c)
    return out


def model_ns(c: Counter, prim: dict[str, float]) -> float:
    missing = [op for op in c if op not in prim]
    if missing:
        raise KeyError(f"no primitive timing for {missing}")
    return sum(cnt * prim[op] for op, cnt in c.items())


def fmt_counts(c: Counter) -> str:
    return ", ".join(f"{c[op]} {op}" for op in OP_ORDER if c.get(op))


def paper_table_v(phase: str, n: int = 1) -> dict[str, int]:
    """Table V of the paper (PS-OOSC row)."""
    if phase == "OffSign":
        return {"Esmc": 3, "Ehc": 1, "Eepac": 2, "Einvc": 0}
    if phase == "OnSign":
        return {"Esmc": 0, "Ehc": 2, "Eepac": 0, "Einvc": 1}
    if phase == "UnSign":
        return {"Esmc": 2 * n + 1, "Ehc": 2 * n, "Eepac": 2 * n - 1, "Einvc": 2 * n}
    raise ValueError(phase)


def fmt_classes(d: dict[str, int]) -> str:
    return " + ".join(f"{d[k]}{k}" for k in ("Esmc", "Eepac", "Ehc", "Einvc") if d.get(k))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=default_host())
    ap.add_argument("--quick", action="store_true",
                    help="use results/quick/ (testing only); tables go to results/quick/tables/")
    ns = ap.parse_args(argv)
    raw_dir = QUICK_DIR if ns.quick else RAW_DIR
    out_dir = QUICK_DIR / "tables" if ns.quick else TABLE_DIR

    (prim_rows, prim_csv), (phase_rows, phases_csv), (batch_rows, batch_csv) = (
        merged_rows(b, ns.host, raw_dir) for b in ("primitives", "phases", "batch"))
    prim = {r["name"]: float(r["median_ns"]) for r in prim_rows}
    if "cat_6fields" in prim:  # opcount counts concatenated fields; price one field
        prim["cat_field"] = prim["cat_6fields"] / 6
    phase_rows, batch_rows = current_rows(phase_rows, "phases"), current_rows(batch_rows, "batch")
    phases = {(r["name"], r["mode"]): float(r["median_ns"]) for r in phase_rows}
    batch_mode = batch_rows[0]["mode"]
    batch = {(r["name"], int(r["n"])): float(r["median_ns"]) for r in batch_rows if r["name"] != "us4"}

    pc = phase_counts()
    bc = batch_counts(batch_mode)

    # -------------------------------------------------- model vs measured
    headers = ["Phase", "Mode", "Operation counts", "Model (ms)", "Measured median (ms)", "Gap"]
    rows, csv_rows = [], []
    for (name, mode), c in pc.items():
        if (name, mode) not in phases:  # phase not measured on this host (e.g. a new row)
            continue
        meas = phases[(name, mode)]
        mod = model_ns(c, prim)
        gap = 100 * (meas - mod) / meas
        rows.append([name, mode, fmt_counts(c), ms(mod), ms(meas), f"{gap:.1f}%"])
        csv_rows.append({"phase": name, "mode": mode, "n": 1, "model_ns": mod, "measured_ns": meas,
                         "gap_pct": gap, **{op: c.get(op, 0) for op in OP_ORDER}})
    for (name, n), c in bc.items():
        meas = batch[(name, n)]
        mod = model_ns(c, prim)
        gap = 100 * (meas - mod) / meas
        label = "UnSign_batch" if name == "batch" else "UnSign_individual"
        rows.append([f"{label} n={n}", batch_mode, fmt_counts(c), ms(mod), ms(meas), f"{gap:.1f}%"])
        csv_rows.append({"phase": label, "mode": batch_mode, "n": n, "model_ns": mod, "measured_ns": meas,
                         "gap_pct": gap, **{op: c.get(op, 0) for op in OP_ORDER}})
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "model_vs_measured.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(csv_rows[0]))
        w.writeheader()
        w.writerows(csv_rows)
    print(write_table("model_vs_measured", headers, rows,
                      caption="Cost model (Σ count × median primitive time) vs measured phase time",
                      sources=prim_csv + phases_csv + batch_csv, out_dir=out_dir,
                      notes=["Gap = (measured − model) / measured: Python call overhead, object creation "
                             "other than γ, ledger look-ups and pre-checks are not in the model.",
                             "Byte handling is modelled: xor, cat (per field = 6-field median / 6), γ creation.",
                             "Setup, RG2, RG4_RTA and Trace include the emulated msk source (biometric, fuzzy extractors, PUF)."]))

    # -------------------------------------------------- Table V comparison
    headers = ["Phase", "Mode", "Paper (Table V)", "Measured counts", "Differences", "Extra ops (not in Table V)"]
    rows = []
    cases = [("OffSign", m, 1, pc[("OffSign", m)]) for m in ("faithful", "optimized")]
    cases += [("OnSign", m, 1, pc[("OnSign", m)]) for m in ("faithful", "optimized")]
    cases += [("UnSign", batch_mode, n, bc[("batch", n)]) for n in N_VALUES]
    for phase, mode, n, c in cases:
        ours = paper_classes(c)
        paper = paper_table_v(phase, n)
        diffs = [f"{k}: {ours[k]} vs {paper[k]}" for k in ("Esmc", "Eepac", "Ehc", "Einvc")
                 if ours[k] != paper[k]]
        extra = Counter({op: c[op] for op in ("compress", "point_eq", "point_add_inf", "mul_mod", "add_mod", "xor")
                         if c.get(op)})
        label = phase if phase != "UnSign" else f"UnSign n={n}"
        rows.append([label, mode, fmt_classes(paper), fmt_classes(ours), "; ".join(diffs) or "none",
                     fmt_counts(extra)])
    print(write_table("opcounts_vs_paper", headers, rows,
                      caption="Operation counts: paper Table V vs this implementation",
                      sources=batch_csv, out_dir=out_dir,
                      notes=["Esmc = k·P (fixed or variable base), Eepac = point addition of two finite "
                             "points, Ehc = H1..H6, Einvc = inversion mod q.",
                             "Un-SignCryption counts are for one call on a valid batch of n ciphertexts."]))
    print("UnSign general form (from the counts above): "
          + "; ".join(f"n={n}: {fmt_classes(paper_classes(bc[('batch', n)]))}" for n in N_VALUES))


if __name__ == "__main__":
    main()
