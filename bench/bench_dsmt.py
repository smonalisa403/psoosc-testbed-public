"""DSMT + ledger (Section IV-F) at 10^3 ... 10^6 registered pseudonyms: timings and sizes.

Timed rows (``name``, column ``N`` = registered pseudonyms when the row is measured):

    register            RTA.register_pseudonym(PID, X_v, R_v): IV-F Register after RG3 = revocation
                        check, first free leaf, root, block append (SQLite commit), index update.
                        The RG2 issuance (pending entry) is prepared untimed.
    dsmt_insert         DSMT.insert(leaf): leaf at the first free index + 32 node hashes
    block_append        SQLiteLedger.append([register tx], root): block hash, tx root, SQLite commit
    proof_gen           DSMT.prove(i) for a random used leaf
    proof_verify        dsmt.verify(root, i, leaf, proof)
    revoke_1, revoke_3  RTA.revoke_vehicle(RID) for a vehicle with 1 / 3 pseudonyms: leaves -> H("0"),
                        root, one block, index set removed, vehicle marked revoked
    lookup_uncached     LedgerDirectory.resolve(PID), cache cleared before each sample: SQL read,
                        proof generation + verification against the latest root, 2 point decompressions, H4
    lookup_cached       the same with a warm cache (sync check + dict hit)
    chain_verify_links  Ledger.verify_chain(replay=False): heights, prev_hash links, block hashes, tx roots
    chain_verify_replay Ledger.verify_chain(replay=True): + rebuilds the DSMT and checks every block's root

Iterations: 100 warm-up + 5 x 1000 for every row except chain verification (1 warm-up + 5 x 1;
one replay at 10^6 blocks takes about a minute; DEVIATIONS.md, M4 measurement choices).
Write operations (register, dsmt_insert, block_append, revoke_*) are rolled back after every
sample (untimed), so the tree and the ledger stay at exactly N; each rollback is checked (same root
and height as before).

Population (DEVIATIONS.md): pseudonyms are added through the real Register path (pending issuance +
RTA.register_pseudonym: DSMT insert, block, SQLite), in SQLite transactions of 20 000 blocks.
Keys are valid points X_{i+1} = X_i + P, R_{i+1} = R_i + P (no RG1-RG3: 10^6 msk recoveries would take
hours); PID_i / RID_i are derived from i. Leaves 0..299 belong to 100 vehicles with 3 pseudonyms
each (used by revoke_3); every other vehicle has one pseudonym.

Output is written after EACH size, so an interrupted run loses at most the size in progress:
results/raw/dsmt_<host>_<ts>_N<N>.csv (+ _samples.csv.gz, _env.json) and
results/raw/dsmt_sizes_<host>_<ts>_N<N>.csv (+ _env.json); env.json has ``size_N``.

--resume skips every size that already has both files from a run on the same commit (clean tree),
the same --cache-mb, --quick and --require-ac setting; the ledger is still rebuilt up to those sizes
(untimed population) so the larger sizes are measured on the same ledger contents.

Sizes -> dsmt_sizes: proof bytes (full / compressed), block bytes per
operation, ledger and RTA-index bytes on disk (after a WAL checkpoint), DSMT node storage, population time.

SQLite page cache (column ``sqlite_cache_mb``): 64 MB per connection by default (D10, "tuned");
``--cache-mb 0`` keeps SQLite's default cache (2000 KiB), the configuration of the first M4 run
("untuned SQLite defaults"; its rows have no sqlite_cache_mb column).

Diagnostics (not main results): ``--diagnostic LABEL`` adds a ``diagnostic`` column to every row and
env.json and writes to results/raw/diagnostic/ (never read by analysis/make_tables.py).
``--count-pages K`` adds an untimed pass after the timed rows: K samples each of register, revoke_1 and
revoke_3, one row per sample with its latency, the SQLite page-cache hits / misses / page writes of the
ledger and the RTA-index connections (sqlite3_db_status, bench/sqlite_stats.py), the process block
I/O and page faults (getrusage) and the WAL file sizes before the operation
-> dsmt_pages_<host>_<ts>_N<N>.csv.

Usage: python -m bench.bench_dsmt [--quick] [--host LABEL] [--N 1000 10000 ...] [--keep DIR] [--cache-mb MB]
                                  [--require-ac] [--resume] [--diagnostic LABEL] [--count-pages K]
"""

from __future__ import annotations

import csv
import gc
import hashlib
import os
import json
import random
import secrets
import shutil
import statistics
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from psoosc import dsmt, ec
from psoosc.directory import Status
from psoosc.ledger import DEFAULT_CACHE_MB, RegPseudonymTx, RegRsuTx, SQLiteLedger
from psoosc.pseudonym import LedgerDirectory, LocalRegistry
from psoosc.rta import RTA, RTAIndex

from bench.common import QUICK_DIR, RAW_DIR, Recorder, banner, parse_args
from bench.sqlite_stats import PageCounter, io_counters
from scripts.env_report import _git as git_state
from scripts.env_report import collect_env

N_VALUES = (10**3, 10**4, 10**5, 10**6)
QUICK_N = (10**3, 10**4)
MULTI = 100          # vehicles with 3 pseudonyms (leaves 0 .. 3·MULTI-1)
CHUNK = 20_000       # blocks per SQLite transaction during population
CHAIN_ITERS = dict(warmup=1, runs=5, iters=1)
PROOF_SAMPLES = 1000

_rng = random.SystemRandom()


def _id(tag: bytes, i: int) -> bytes:
    return hashlib.sha256(tag + i.to_bytes(8, "big")).digest()[:16]


def filler_pid(i: int) -> bytes:
    return _id(b"pid", i)


def filler_rid(i: int) -> bytes:
    return _id(b"rid", i // 3 if i < 3 * MULTI else i)


class Population:
    """Grows the ledger through IV-F Register with filler pseudonyms (see module docstring)."""

    def __init__(self, rta: RTA, registry: LocalRegistry) -> None:
        self.rta, self.registry = rta, registry
        self.X = ec.mul_G(ec.rand_scalar())
        self.R = ec.mul_G(ec.rand_scalar())
        self.n = 0
        self.seconds = 0.0

    def grow(self, target: int) -> None:
        t0 = time.perf_counter()
        led, idx = self.registry.ledger, self.rta.index
        while self.n < target:
            end = min(target, self.n + CHUNK)
            idx.begin_bulk()
            with led.bulk():
                for i in range(self.n, end):
                    self.X = self.X + ec.G   # binary +: never += on pycryptodome points
                    self.R = self.R + ec.G
                    PID, RID = filler_pid(i), filler_rid(i)
                    idx.add_pending(PID, RID, ec.compress(self.X), ec.compress(self.R))
                    r = self.rta.register_pseudonym(PID, self.X, self.R)
                    assert r.leaves == (i,)
            idx.end_bulk()
            self.n = end
            print(f"    populated {self.n:>9,} pseudonyms ({time.perf_counter() - t0:.1f} s)", flush=True)
        self.seconds += time.perf_counter() - t0


def _single_leaf(N: int) -> int:
    return _rng.randrange(3 * MULTI, N)


def measure_size(N: int, rta: RTA, registry: LocalRegistry, pop: Population, cache_mb: int) -> list[dict]:
    led, tree = registry.ledger, registry.tree
    rows = []

    def row(kind, value, **kw):
        rows.append({"kind": kind, "N": N, "sqlite_cache_mb": cache_mb, "bytes": value, **kw})

    full, comp = [], []
    for _ in range(PROOF_SAMPLES):
        p = tree.prove(_rng.randrange(N))
        full.append(len(p.to_bytes(False)))
        comp.append(len(p.to_bytes(True)))
    row("proof_full", full[0])
    row("proof_compressed", statistics.fmean(comp), min=min(comp), max=max(comp), samples=PROOF_SAMPLES)
    # Block sizes: do the operation, read the head block, undo.
    root, h = registry.latest_root(), registry.height()
    PID, RID = secrets.token_bytes(16), secrets.token_bytes(16)
    X, R = ec.mul_G(ec.rand_scalar()), ec.mul_G(ec.rand_scalar())
    rta.index.add_pending(PID, RID, ec.compress(X), ec.compress(R))
    rta.register_pseudonym(PID, X, R)
    row("block_register", led.head().size_bytes())
    registry._undo_last()
    rta.index._drop_registration(PID, RID, ec.compress(X))
    for kind, RID in (("block_revoke_1", filler_rid(_single_leaf(N))), ("block_revoke_3", filler_rid(0))):
        rec = rta.index.record(RID)
        rta.revoke_vehicle(RID)
        row(kind, led.head().size_bytes(), leaves=len(rec.pseudonyms))
        registry._undo_last()
        rta.index._unrevoke(rec)
    assert (registry.latest_root(), registry.height()) == (root, h)
    rsu_led = SQLiteLedger(":memory:")
    b = rsu_led.append([RegRsuTx(secrets.token_bytes(16), ec.compress(X), ec.compress(R))], root)
    row("block_rsu", b.size_bytes())
    rsu_led.close()
    disk = led.size_bytes()
    row("ledger_disk", disk, blocks=led.height, per_pseudonym=disk / N)
    row("rta_index_disk", rta.index.size_bytes(), vehicles=N - 2 * MULTI)
    row("dsmt_nodes", tree.memory_bytes(), depth=tree.depth)
    row("population_seconds_cumulative", round(pop.seconds, 3))
    return rows


def measure_ops(rec: Recorder, N: int, rta: RTA, registry: LocalRegistry, cache_mb: int,
                extra_meta: dict | None = None) -> None:
    led, tree, idx = registry.ledger, registry.tree, rta.index
    meta = {"N": N, "sqlite_cache_mb": cache_mb, **(extra_meta or {})}
    root0, h0 = registry.latest_root(), registry.height()

    def check_state():
        assert registry.latest_root() == root0 and registry.height() == h0 and tree.n == N, "rollback failed"

    # ------------------------------------------------------------ register
    def reg_inputs(k):
        out = []
        for _ in range(k):
            PID, RID = secrets.token_bytes(16), secrets.token_bytes(16)
            X, R = ec.mul_G(ec.rand_scalar()), ec.mul_G(ec.rand_scalar())
            X_enc = ec.compress(X)
            idx.add_pending(PID, RID, X_enc, ec.compress(R))
            out.append((PID, RID, X, R, X_enc))
        return out

    def reg_undo(x, receipt):
        assert receipt.leaves == (N,)
        registry._undo_last()
        idx._drop_registration(x[0], x[1], x[4])
        check_state()

    rec.measure("register", reg_inputs, lambda x: rta.register_pseudonym(x[0], x[2], x[3]),
                after=reg_undo, meta=meta)

    # ------------------------------------------------------------ DSMT insert / block append
    def ins_undo(_, i):
        assert i == N
        tree.truncate(N)

    rec.measure("dsmt_insert", lambda k: [secrets.token_bytes(32) for _ in range(k)], tree.insert,
                after=ins_undo, meta=meta)
    assert tree.root == root0

    X_enc, R_enc = ec.compress(ec.mul_G(ec.rand_scalar())), ec.compress(ec.mul_G(ec.rand_scalar()))

    def blk_undo(_, b):
        assert b.height == h0 + 1
        led._truncate(h0)

    rec.measure("block_append",
                lambda k: [RegPseudonymTx(secrets.token_bytes(16), X_enc, R_enc, N) for _ in range(k)],
                lambda tx: led.append([tx], root0), after=blk_undo, meta=meta)
    check_state()

    # ------------------------------------------------------------ proofs
    rec.measure("proof_gen", lambda k: [_rng.randrange(N) for _ in range(k)], tree.prove, meta=meta)

    def pv_inputs(k):
        out = []
        for _ in range(k):
            i = _rng.randrange(N)
            out.append((i, tree.leaf(i), tree.prove(i)))
        return out

    def pv_ok(_, ok):
        assert ok

    rec.measure("proof_verify", pv_inputs, lambda x: dsmt.verify(root0, x[0], x[1], x[2]),
                after=pv_ok, meta=meta)

    # ------------------------------------------------------------ revoke
    def rv_inputs(rid_of):
        def make(k):
            return [idx.record(rid_of()) for _ in range(k)]
        return make

    def rv_undo(r, receipt):
        assert len(receipt.leaves) == len(r.pseudonyms)
        registry._undo_last()
        idx._unrevoke(r)
        check_state()

    rec.measure("revoke_1", rv_inputs(lambda: filler_rid(_single_leaf(N))),
                lambda r: rta.revoke_vehicle(r.RID), after=rv_undo, meta=meta)
    rec.measure("revoke_3", rv_inputs(lambda: filler_rid(3 * _rng.randrange(MULTI))),
                lambda r: rta.revoke_vehicle(r.RID), after=rv_undo, meta=meta)

    # ------------------------------------------------------------ RSU lookup
    d = LedgerDirectory(registry)

    def pids(k):
        return [filler_pid(_single_leaf(N)) for _ in range(k)]

    def active(_, res):
        assert res[0] is Status.ACTIVE

    rec.measure("lookup_uncached", pids, d.resolve, before=lambda _: d.clear_cache(), after=active, meta=meta)

    def warm(k):
        xs = pids(k)
        for p in xs:
            d.resolve(p)
        return xs

    rec.measure("lookup_cached", warm, d.resolve, after=active, meta=meta)

    # ------------------------------------------------------------ full chain
    def chain_ok(_, n):
        assert n == h0

    for replay, name in ((False, "chain_verify_links"), (True, "chain_verify_replay")):
        rec.measure(name, lambda k: [None] * k, lambda _, r=replay: registry.verify_chain(replay=r),
                    after=chain_ok, meta=meta, **CHAIN_ITERS)
    check_state()


def count_pages(N: int, rta: RTA, registry: LocalRegistry, K: int, cache_mb: int,
                extra_meta: dict | None = None) -> list[dict]:
    """Untimed diagnostic pass: K samples each of register, revoke_1, revoke_3 with per-sample page
    counters (see module docstring). Each sample is rolled back as in measure_ops."""
    led, idx = registry.ledger, rta.index
    pc = {"ledger": PageCounter(led.db, led.path), "index": PageCounter(idx.db, idx.path)}
    root0, h0 = registry.latest_root(), registry.height()
    rows: list[dict] = []
    pcns = time.perf_counter_ns

    def wal(path):
        try:
            return os.path.getsize(path + "-wal")
        except OSError:
            return 0

    def one(op, k, prepare, run, undo):
        x = prepare()
        w = {"wal_ledger_bytes": wal(led.path), "wal_index_bytes": wal(idx.path)}
        for c in pc.values():
            c.read()                               # reset
        io0 = io_counters()
        t0 = pcns()
        r = run(x)
        t1 = pcns()
        io1 = io_counters()
        row = {"op": op, "sample": k, "N": N, "sqlite_cache_mb": cache_mb, **(extra_meta or {}),
               "ns": t1 - t0}
        for name, c in pc.items():
            row.update({f"{name}_{key}": v for key, v in c.read().items()})
        row.update({key: io1[key] - io0[key] for key in io0})
        row.update(w)
        rows.append(row)
        undo(x, r)
        assert registry.latest_root() == root0 and registry.height() == h0, "rollback failed"

    def reg_prepare():
        PID, RID = secrets.token_bytes(16), secrets.token_bytes(16)
        X, R = ec.mul_G(ec.rand_scalar()), ec.mul_G(ec.rand_scalar())
        X_enc = ec.compress(X)
        idx.add_pending(PID, RID, X_enc, ec.compress(R))
        return PID, RID, X, R, X_enc

    def reg_undo(x, _):
        registry._undo_last()
        idx._drop_registration(x[0], x[1], x[4])

    def rv_undo(r, _):
        registry._undo_last()
        idx._unrevoke(r)

    ops = (("register", reg_prepare, lambda x: rta.register_pseudonym(x[0], x[2], x[3]), reg_undo),
           ("revoke_1", lambda: idx.record(filler_rid(_single_leaf(N))), lambda r: rta.revoke_vehicle(r.RID),
            rv_undo),
           ("revoke_3", lambda: idx.record(filler_rid(3 * _rng.randrange(MULTI))),
            lambda r: rta.revoke_vehicle(r.RID), rv_undo))
    gc.collect()
    gc.disable()
    try:
        for op, prepare, run, undo in ops:
            for k in range(K):
                one(op, k, prepare, run, undo)
            sel = [r for r in rows if r["op"] == op]
            med = statistics.median(r["ns"] for r in sel) / 1e6
            miss = (statistics.fmean((r["ledger_miss"] or 0) + (r["index_miss"] or 0) for r in sel)
                    if pc["ledger"].available else float("nan"))
            print(f"    pages {op:<10} median {med:.4f} ms, mean SQLite cache misses/op {miss:.2f}, "
                  f"inblock/op {statistics.fmean(r['inblock'] for r in sel):.2f}", flush=True)
    finally:
        gc.enable()
    if not pc["ledger"].available:
        print("    (sqlite3_db_status not available on this Python: SQLite counters are empty)", flush=True)
    return rows


def write_sizes(cfg, rows: list[dict], extra: dict, suffix: str = "", bench: str = "dsmt_sizes") -> None:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{bench}_{cfg.host}_{ts}{suffix}"
    path = cfg.out_dir / f"{stem}.csv"
    keys: list[str] = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    env = collect_env(cfg.args)
    env.update({"bench": bench, "host_label": cfg.host, "quick": cfg.quick, "csv": path.name,
                "started_utc": ts, **extra})
    (cfg.out_dir / f"{stem}_env.json").write_text(json.dumps(env, indent=2, default=str) + "\n")
    print(f"wrote {path}")


def saved_sizes(cfg, cache_mb: int, require_ac: bool, diagnostic: str | None = None) -> dict[int, list[str]]:
    """Sizes already measured and saved by a run that --resume may continue: both the dsmt and the
    dsmt_sizes env.json exist with the same ``size_N``, commit (clean tree), cache, quick and
    require_ac setting. Returns {N: [env.json file names]}. Empty if the tree is dirty."""
    git = git_state()
    if not git.get("commit") or git.get("dirty") is not False:
        return {}
    found: dict[tuple[str, int], str] = {}
    for f in sorted(cfg.out_dir.glob(f"dsmt*_{cfg.host}_*_env.json")):
        try:
            env = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        bench, N = env.get("bench"), env.get("size_N")
        if (bench in ("dsmt", "dsmt_sizes") and isinstance(N, int)
                and env.get("git", {}).get("commit") == git["commit"]
                and env.get("git", {}).get("dirty") is False
                and env.get("sqlite_cache_mb") == cache_mb
                and bool(env.get("quick")) == cfg.quick
                and bool(env.get("require_ac")) == require_ac
                and env.get("diagnostic") == diagnostic
                and (cfg.out_dir / env.get("csv", "")).is_file()):
            found[(bench, N)] = f.name
    return {N: [found[("dsmt", N)], found[("dsmt_sizes", N)]]
            for (b, N) in found if b == "dsmt" and ("dsmt_sizes", N) in found}


def main(argv=None) -> None:
    def add(p):
        p.add_argument("--N", type=int, nargs="+", default=None,
                       help=f"ledger sizes (default {list(N_VALUES)}; --quick {list(QUICK_N)})")
        p.add_argument("--cache-mb", type=int, default=DEFAULT_CACHE_MB,
                       help="SQLite page cache per connection in MB (0 = SQLite default, 2000 KiB)")
        p.add_argument("--keep", type=Path, default=None,
                       help="keep the ledger and RTA-index files in this directory")
        p.add_argument("--resume", action="store_true",
                       help="skip sizes already saved by a run on the same commit and settings "
                            "(the ledger is still rebuilt to those sizes, untimed)")
        p.add_argument("--diagnostic", default=None, metavar="LABEL",
                       help="mark the run as a diagnostic (column + env.json) and write to results/raw/diagnostic/")
        p.add_argument("--count-pages", type=int, default=0, metavar="K",
                       help="untimed pass with per-sample SQLite page counters, K samples per operation")

    cfg, ns = parse_args("dsmt", __doc__.splitlines()[0], add, argv)
    sizes = sorted(ns.N or (QUICK_N if cfg.quick else N_VALUES))
    if sizes[0] < 3 * MULTI + 10:
        raise SystemExit(f"N must be at least {3 * MULTI + 10}")
    if ns.diagnostic and ns.out is None:
        cfg.out_dir = (QUICK_DIR if cfg.quick else RAW_DIR) / "diagnostic"
    diag_meta = {"diagnostic": ns.diagnostic} if ns.diagnostic else {}
    banner(cfg)
    if ns.diagnostic:
        print(f" DIAGNOSTIC run '{ns.diagnostic}' (not a main result) -> {cfg.out_dir}", flush=True)
    done = saved_sizes(cfg, ns.cache_mb, ns.require_ac, ns.diagnostic) if ns.resume else {}
    done = {N: v for N, v in done.items() if N in sizes}
    if ns.resume:
        print(f" resume: already saved for this commit/settings: "
              f"{', '.join(f'{N:,}' for N in sorted(done)) or 'none'}", flush=True)
    work = Path(tempfile.mkdtemp(prefix="psoosc_dsmt_"))
    print(f" ledger files in {work}", flush=True)
    cache = ns.cache_mb or None
    ledger = SQLiteLedger(work / "ledger.sqlite", cache_mb=cache)
    registry = LocalRegistry(ledger)
    rta = RTA(registry, index=RTAIndex(work / "rta_index.sqlite", cache_mb=cache))
    pop = Population(rta, registry)
    common = {
        "dsmt_depth": registry.depth,
        "ledger_backend": "SQLite file, WAL, synchronous=NORMAL; RTA index in a separate SQLite file",
        "sqlite_cache": f"{ns.cache_mb} MB per connection (PRAGMA cache_size=-{ns.cache_mb * 1024})"
                        if ns.cache_mb else "SQLite default (2000 KiB)",
        "population": f"filler pseudonyms through RTA.register_pseudonym in transactions of {CHUNK} blocks; "
                      f"leaves 0..{3 * MULTI - 1} = {MULTI} vehicles x 3 pseudonyms, others 1 per vehicle",
        "iterations_rule": "100 warm-up + 5 x 1000; chain_verify_*: 1 warm-up + 5 x 1"
                           if not cfg.quick else "quick: 10 warm-up + 1 x 100; chain_verify_*: 1 warm-up + 5 x 1",
        "rollback": "register, dsmt_insert, block_append, revoke_* are undone after every sample (untimed); "
                    "root and height are checked after each undo",
        "sizes": sizes,
        "sqlite_cache_mb": ns.cache_mb,
        "require_ac": ns.require_ac,
        "output": "one dsmt + one dsmt_sizes file per size, written as soon as the size is finished",
        "resumed_sizes": {str(N): v for N, v in sorted(done.items())},
        "diagnostic": ns.diagnostic,
        "count_pages": ns.count_pages,
    }
    total_discarded, total_wait = 0, 0.0
    try:
        for N in sizes:
            if N in done:
                print(f" N = {N:,}: already saved ({done[N][0]}); rebuilding the ledger only (untimed)",
                      flush=True)
                pop.grow(N)
                continue
            print(f" N = {N:,}", flush=True)
            pop.grow(N)
            t0 = time.perf_counter()
            assert registry.verify_chain(replay=True) == N
            print(f"    full chain verified ({time.perf_counter() - t0:.1f} s)", flush=True)
            rec = Recorder(cfg)
            rec.suffix = f"_N{N}"
            measure_ops(rec, N, rta, registry, ns.cache_mb, diag_meta)
            page_rows = (count_pages(N, rta, registry, ns.count_pages, ns.cache_mb, diag_meta)
                         if ns.count_pages else [])
            size_rows = measure_size(N, rta, registry, pop, ns.cache_mb)
            for r in size_rows:
                print(f"    {r['kind']:<32} {r['bytes']}", flush=True)
            extra = {**common, "size_N": N, "population_seconds": round(pop.seconds, 1)}
            rec.env_extra.update(extra)
            rec.write()
            write_sizes(cfg, size_rows, extra, suffix=f"_N{N}")
            if page_rows:
                write_sizes(cfg, page_rows, {**extra, "page_counters":
                            "sqlite3_db_status CACHE_HIT/MISS/WRITE per connection (reset before each sample); "
                            "getrusage inblock/oublock/majflt/minflt deltas; WAL sizes before the sample; "
                            "untimed pass after the timed rows, rollback after every sample"},
                            suffix=f"_N{N}", bench="dsmt_pages")
            total_discarded += len(rec.power_remeasured)
            total_wait += rec.power_wait_s
            if ns.require_ac:
                print(f"    power guard at N = {N:,}: {len(rec.power_remeasured)} row attempt(s) discarded, "
                      f"{rec.power_wait_s:.0f} s waiting for stable AC", flush=True)
        if ns.require_ac:
            print(f" power guard, this run: {total_discarded} row attempt(s) discarded, "
                  f"{total_wait:.0f} s waiting for stable AC", flush=True)
    finally:
        ledger.close()
        rta.index.close()
        if ns.keep:
            ns.keep.mkdir(parents=True, exist_ok=True)
            for f in work.iterdir():
                shutil.move(str(f), ns.keep / f.name)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
