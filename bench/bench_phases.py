"""Every phase of PS-OOSC, in both D6 modes (faithful and optimized).

Phases (row ``name``) and the public call that is timed:

    Setup            scheme.setup(EmulatedKeySource())             incl. msk protection (emulated bio + PUF, M3)
    RG1              Vehicle.make_request()
    RG2              RTA.register_vehicle(req)                     includes msk recovery (emulated source)
    RG3              Vehicle.finish_registration(resp)             ledger write excluded (NullDirectory)
    RG4_req          RSU.make_request()
    RG4_RTA          RTA.register_rsu(req)                         includes msk recovery (emulated source)
    RG4_check        RSU.finish_registration(resp)                 ledger write excluded (NullDirectory)
    OffSign          Vehicle.offline(ID_rsu)
    OnSign           Vehicle.online(m, token, Ts)
    UnSign_single    RSU.unsigncrypt([ct])                         US1-US3 with n = 1, incl. pre-checks
    UnSign_single_cold  same, RSU ledger cache cleared before each sample (ledger only, M4)
    Verify_indiv     RSU.unsigncrypt_individual([ct])              D7 individual verification
    Trace            RTA.trace(PID)                                includes msk recovery (emulated source)

``--directory`` (column ``directory``) selects the RSU's read path for Un-SignCryption:
    ledger  (default, M4) pseudonym.LedgerDirectory: proof-checked cache over the SQLite ledger
            (temporary file), synced with new blocks before every lookup;
    memory  the M2 baseline: directory.InMemoryDirectory, a dict copy of the ledger.
Vehicles and the RTA always use the ledger (IV-F Register / Trace).

``mode_dependent = 0`` marks phases whose code path does not depend on the D6 mode; their two
rows measure the same code and should agree within noise.

The RSU runs on a fake clock (public ``clock=`` argument). Sample i's ciphertext carries
Ts = T0 + 3000·i ms and the clock is set to that value before the sample (untimed), so every
ciphertext is fresh and the replay cache stays at its steady-state size.

Usage: python -m bench.bench_phases [--quick] [--host LABEL] [--modes faithful optimized]
                                   [--directory ledger|memory]
"""

from __future__ import annotations

import itertools
import secrets
import tempfile
from pathlib import Path
from dataclasses import dataclass
from typing import Any, Callable

from psoosc import scheme
from psoosc.directory import InMemoryDirectory, PublicKeyDirectory, Status
from psoosc.encoding import ID_LEN
from psoosc.msk import EmulatedKeySource
from psoosc.rsu import RSU
from psoosc.pseudonym import LedgerDirectory
from psoosc.rta import make_system
from psoosc.vehicle import Vehicle

from bench.common import Recorder, banner, parse_args

T0 = 1_765_000_000_000
TS_STEP_MS = 3000  # > ΔT = 2000 ms


class NullDirectory(PublicKeyDirectory):
    """Bench-only ledger stub: publishing is a no-op, so RG3/RG4 timings exclude the ledger
    write (benchmarked separately in M4)."""

    def publish_vehicle(self, PID, X_v, R_v):
        pass

    def publish_rsu(self, ID_rsu, X_rsu, R_rsu):
        pass

    def vehicle_status(self, PID):
        return Status.UNKNOWN

    def lookup_vehicle(self, PID):
        raise KeyError(PID)

    def lookup_rsu(self, ID_rsu):
        raise KeyError(ID_rsu)

    def revoke(self, PID):
        raise KeyError(PID)


class SettableClock:
    def __init__(self, t: int = T0) -> None:
        self.t = t

    def __call__(self) -> int:
        return self.t


def rid() -> bytes:
    return secrets.token_bytes(ID_LEN)


MODE_DEPENDENT = {"Setup": 0, "RG1": 0, "RG2": 0, "RG3": 1, "RG4_req": 0, "RG4_RTA": 0,
                  "RG4_check": 1, "OffSign": 1, "OnSign": 1, "UnSign_single": 1,
                  "UnSign_single_cold": 1, "Verify_indiv": 1, "Trace": 0}


@dataclass
class Phase:
    name: str
    mode: str
    make_inputs: Callable[[int], list]
    fn: Callable[[Any], Any]
    before: Callable[[Any], None] | None = None
    after: Callable[[Any, Any], None] | None = None


def build_phases(mode: str, msg_len: int, ts_counter, directory_kind: str = "ledger",
                 ledger_path: str | Path = ":memory:") -> list[Phase]:
    """The phase definitions, shared by this benchmark and analysis/model_vs_measured.py."""
    if directory_kind not in ("ledger", "memory"):
        raise ValueError(directory_kind)
    phases: list[Phase] = []
    rta, registry, directory = make_system(msg_len=msg_len, ledger_path=ledger_path)
    params = rta.params
    null = NullDirectory()

    def m(phase, make_inputs, fn, **kw):
        phases.append(Phase(phase, mode, make_inputs, fn, **kw))

    # ----------------------------------------------------------------- Setup
    m("Setup", lambda k: [EmulatedKeySource() for _ in range(k)],
      lambda src: scheme.setup(src, msg_len))

    # ----------------------------------------------------------------- RG1-RG3
    def new_vehicle(d=null):
        return Vehicle(rid(), params, d, mode=mode)

    m("RG1", lambda k: [new_vehicle() for _ in range(k)], lambda v: v.make_request())
    m("RG2", lambda k: [new_vehicle().make_request() for _ in range(k)], rta.register_vehicle)

    def rg3_inputs(k):
        out = []
        for _ in range(k):
            v = new_vehicle()
            out.append((v, rta.register_vehicle(v.make_request())))
        return out

    m("RG3", rg3_inputs, lambda x: x[0].finish_registration(x[1]))

    # ----------------------------------------------------------------- RG4
    def new_rsu(d=null, clock=None):
        kw = {"clock": clock} if clock else {}
        return RSU(rid(), params, d, mode=mode, **kw)

    m("RG4_req", lambda k: [new_rsu() for _ in range(k)], lambda r: r.make_request())
    m("RG4_RTA", lambda k: [new_rsu().make_request() for _ in range(k)], rta.register_rsu)

    def rg4_inputs(k):
        out = []
        for _ in range(k):
            r = new_rsu()
            out.append((r, rta.register_rsu(r.make_request())))
        return out

    m("RG4_check", rg4_inputs, lambda x: x[0].finish_registration(x[1]))

    # ----------------------------------------------------------------- Off / On
    clock = SettableClock()
    rsu = new_rsu(LedgerDirectory(registry, rta), clock)
    rsu.finish_registration(rta.register_rsu(rsu.make_request()))
    vehicle = new_vehicle(directory)
    vehicle.finish_registration(rta.register_vehicle(vehicle.make_request()))
    ID_rsu = rsu.ID_rsu
    if directory_kind == "memory":
        rsu.directory = InMemoryDirectory.from_registry(registry)  # M2 baseline read path

    m("OffSign", lambda k: [ID_rsu] * k, vehicle.offline)

    def on_inputs(k):
        return [(secrets.token_bytes(msg_len), vehicle.offline(ID_rsu), T0 + i) for i in range(k)]

    m("OnSign", on_inputs, lambda x: vehicle.online(x[0], x[1], x[2]))

    # ----------------------------------------------------------------- Un-Sign
    def ct_inputs(k):
        return [vehicle.signcrypt(secrets.token_bytes(msg_len), ID_rsu,
                                  Ts=T0 + TS_STEP_MS * next(ts_counter)) for _ in range(k)]

    def set_clock(ct):
        clock.t = ct.Ts

    def check_accept(ct, verdicts):
        assert verdicts[0].accepted, verdicts[0]

    m("UnSign_single", ct_inputs, lambda ct: rsu.unsigncrypt([ct]),
      before=set_clock, after=check_accept)
    if directory_kind == "ledger":
        def cold(ct):
            clock.t = ct.Ts
            rsu.directory.clear_cache()

        m("UnSign_single_cold", ct_inputs, lambda ct: rsu.unsigncrypt([ct]),
          before=cold, after=check_accept)
    m("Verify_indiv", ct_inputs, lambda ct: rsu.unsigncrypt_individual([ct]),
      before=set_clock, after=check_accept)

    # ----------------------------------------------------------------- Trace
    def trace_inputs(k):
        out = []
        for _ in range(k):
            v = new_vehicle(directory)
            v.finish_registration(rta.register_vehicle(v.make_request()))
            out.append((v.PID, v.RID))
        return out

    def check_rid(x, RID):
        assert RID == x[1], "trace returned a wrong RID"

    m("Trace", trace_inputs, lambda x: rta.trace(x[0]), after=check_rid)
    return phases


def run_mode(rec: Recorder, mode: str, msg_len: int, ts_counter, directory_kind: str,
             ledger_path: str | Path) -> None:
    for ph in build_phases(mode, msg_len, ts_counter, directory_kind, ledger_path):
        rec.measure(ph.name, ph.make_inputs, ph.fn, before=ph.before, after=ph.after,
                    meta={"mode": mode, "mode_dependent": MODE_DEPENDENT[ph.name],
                          "directory": directory_kind})


def main(argv=None) -> None:
    def add(p):
        p.add_argument("--msg-len", type=int, default=100)
        p.add_argument("--modes", nargs="+", default=["faithful", "optimized"],
                       choices=["faithful", "optimized"])
        p.add_argument("--directory", default="ledger", choices=["ledger", "memory"],
                       help="RSU read path: SQLite ledger with proof-checked cache (M4) or in-memory dict (M2)")

    cfg, ns = parse_args("phases", __doc__.splitlines()[0], add, argv)
    banner(cfg)
    rec = Recorder(cfg)
    ts_counter = itertools.count()
    with tempfile.TemporaryDirectory(prefix="psoosc_phases_") as tmp:
        for mode in ns.modes:
            print(f" mode = {mode}, directory = {ns.directory}")
            run_mode(rec, mode, ns.msg_len, ts_counter, ns.directory, Path(tmp) / f"ledger_{mode}.sqlite")
        rec.env_extra["ledger"] = {"directory": ns.directory, "backend": "SQLite file (WAL, synchronous=NORMAL)",
                                   "dsmt_depth": 32}
    rec.write()


if __name__ == "__main__":
    main()
