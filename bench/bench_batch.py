"""Un-SignCryption of batches: batch verification (US3) vs individual verification, and
locating invalid ciphertexts (US4, D7) with the "literal" and "shortcut" variants.

Rows:
    name = "batch"       RSU.unsigncrypt(batch), all valid          (US1-US3)
    name = "individual"  RSU.unsigncrypt_individual(batch), all valid (D7 baseline)
    name = "us4"         RSU.unsigncrypt(batch) with k invalid ciphertexts (tampered beta)
                         at random positions, variant = literal | shortcut; also records the
                         number of US3 checks (1 initial + those made by the search) and of
                         individual checks, averaged over the timed batches.

Every timed call is checked: all valid batches must be fully accepted, and in "us4" rows the
rejected positions must be exactly the tampered ones.

Iterations (approved deviation from the measurement methodology in README, see docs/DEVIATIONS.md): warm-up 10
batches, then 5 runs x max(20, ceil(1000/n)) batches. --quick: 2 warm-up, 1 run x max(2, ceil(100/n)).

Ciphertexts come from 50 vehicles (round robin); all ciphertexts of a batch carry the same Ts,
and the RSU's fake clock is set to it before each batch (untimed).

``--directory`` (column ``directory``): the RSU's read path, ``ledger`` (default, M4: proof-checked
cache over the SQLite ledger, synced before every lookup; warm in steady state) or ``memory`` (the
M2 baseline, an in-memory dict copy of the ledger). See bench_phases.

Usage: python -m bench.bench_batch [--quick] [--host LABEL] [--mode faithful|optimized]
                                  [--directory ledger|memory]
"""

from __future__ import annotations

import dataclasses
import itertools
import math
import random
import secrets
import statistics
import tempfile
from pathlib import Path

from psoosc import ec
from psoosc.directory import InMemoryDirectory
from psoosc.rsu import RSU, Outcome
from psoosc.pseudonym import LedgerDirectory
from psoosc.rta import make_system
from psoosc.vehicle import Vehicle

from bench.bench_phases import T0, TS_STEP_MS, SettableClock, rid
from bench.common import Recorder, banner, parse_args

N_VALUES = (1, 5, 10, 20, 50, 100, 200, 500)
K_VALUES = (1, 2, 5)
N_VEHICLES = 50

_rng = random.SystemRandom()


def iterations(n: int, quick: bool) -> tuple[int, int, int]:
    """(warmup, runs, iters) for batch size n."""
    if quick:
        return 2, 1, max(2, math.ceil(100 / n))
    return 10, 5, max(20, math.ceil(1000 / n))


def main(argv=None) -> None:
    def add(p):
        p.add_argument("--msg-len", type=int, default=100)
        p.add_argument("--mode", default="faithful", choices=["faithful", "optimized"],
                       help="RSU D6 mode (optimized saves one inversion per batch)")
        p.add_argument("--n", type=int, nargs="+", default=list(N_VALUES))
        p.add_argument("--k", type=int, nargs="+", default=list(K_VALUES))
        p.add_argument("--directory", default="ledger", choices=["ledger", "memory"])

    cfg, ns = parse_args("batch", __doc__.splitlines()[0], add, argv)
    banner(cfg)
    print(f" batch iterations: warm-up/runs/iters per n = "
          f"{ {n: iterations(n, cfg.quick) for n in ns.n} }", flush=True)
    rec = Recorder(cfg)
    rec.env_extra["iterations_rule"] = ("warm-up 10, 5 runs x max(20, ceil(1000/n)) batches" if not cfg.quick
                                        else "warm-up 2, 1 run x max(2, ceil(100/n)) batches (quick)")
    msg_len, mode = ns.msg_len, ns.mode

    tmp = tempfile.TemporaryDirectory(prefix="psoosc_batch_")
    rta, registry, directory = make_system(msg_len=msg_len, ledger_path=Path(tmp.name) / "ledger.sqlite")
    params = rta.params
    clock = SettableClock()
    rec.env_extra["ledger"] = {"directory": ns.directory, "backend": "SQLite file (WAL, synchronous=NORMAL)",
                               "dsmt_depth": 32}

    def new_rsu(variant):
        r = RSU(rid(), params, LedgerDirectory(registry, rta), mode=mode, clock=clock, us4_variant=variant)
        r.finish_registration(rta.register_rsu(r.make_request()))
        return r

    rsus = {"literal": new_rsu("literal"), "shortcut": new_rsu("shortcut")}
    vehicles = []
    for _ in range(N_VEHICLES):
        # The sender's D6 mode does not change the ciphertext; optimized is just faster to generate.
        v = Vehicle(rid(), params, directory, mode="optimized")
        v.finish_registration(rta.register_vehicle(v.make_request()))
        vehicles.append(v)
    if ns.directory == "memory":
        for r in rsus.values():
            r.directory = InMemoryDirectory.from_registry(registry)  # M2 baseline read path
    ts_counter = itertools.count()

    def make_batches(rsu, n, k):
        def make(count):
            out = []
            for _ in range(count):
                Ts = T0 + TS_STEP_MS * next(ts_counter)
                cts = [vehicles[i % N_VEHICLES].signcrypt(secrets.token_bytes(msg_len), rsu.ID_rsu, Ts=Ts)
                       for i in range(n)]
                bad = sorted(_rng.sample(range(n), k)) if k else []
                for j in bad:
                    cts[j] = dataclasses.replace(cts[j], beta=(cts[j].beta + 1) % ec.q)
                out.append((Ts, cts, bad))
            return out
        return make

    def set_clock(x):
        clock.t = x[0]

    def expect_verdicts(x, verdicts):
        bad = x[2]
        rejected = [j for j, v in enumerate(verdicts) if not v.accepted]
        assert rejected == bad, (rejected, bad)
        assert all(verdicts[j].outcome is Outcome.INVALID for j in bad)

    for n in ns.n:
        warmup, runs, iters = iterations(n, cfg.quick)
        kw = dict(warmup=warmup, runs=runs, iters=iters, before=set_clock, after=expect_verdicts)
        base = {"n": n, "k": 0, "variant": "", "mode": mode, "directory": ns.directory}
        rsu = rsus["literal"]
        rec.measure("batch", make_batches(rsu, n, 0), lambda x: rsu.unsigncrypt(x[1]),
                    meta=base, **kw)
        rec.measure("individual", make_batches(rsu, n, 0), lambda x: rsu.unsigncrypt_individual(x[1]),
                    meta=base, **kw)

        for k in ns.k:
            if k >= n:
                continue
            for variant, r in rsus.items():
                us3, indiv = [], []

                def after(x, verdicts, r=r, us3=us3, indiv=indiv):
                    expect_verdicts(x, verdicts)
                    if not rec.in_warmup:
                        s = r.last_search
                        us3.append(1 + s.batch_checks)
                        indiv.append(s.individual_checks)

                row = rec.measure("us4", make_batches(r, n, k), lambda x, r=r: r.unsigncrypt(x[1]),
                                  meta={"n": n, "k": k, "variant": variant, "mode": mode,
                                        "directory": ns.directory},
                                  warmup=warmup, runs=runs, iters=iters, before=set_clock, after=after)
                if row is None:  # filtered out by --only
                    continue
                row.update({"us3_checks_mean": statistics.fmean(us3), "us3_checks_min": min(us3),
                            "us3_checks_max": max(us3), "indiv_checks_mean": statistics.fmean(indiv)})
                print(f"      US3 checks mean {row['us3_checks_mean']:.2f} "
                      f"(min {min(us3)}, max {max(us3)}), individual checks mean "
                      f"{row['indiv_checks_mean']:.2f}", flush=True)
    rec.write()
    registry.ledger.close()
    rta.index.close()
    tmp.cleanup()


if __name__ == "__main__":
    main()
