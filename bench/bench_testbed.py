"""Registration, revocation-to-rejection and Trace over the network (M5), measured on the vehicle (Pi).

Start the laptop servers first (scripts/mac_start_servers.sh). Each part uses the standard methodology:
``warmup`` untimed samples, then ``runs`` x ``iters`` timed samples (100 + 5 x 1000; --quick 10 + 1 x 100),
GC disabled inside each run. Times are from ``time.perf_counter_ns`` on the vehicle; *_RTA / RSU_* rows are
the servers' own processing times, returned in their replies (net/protocol.py).

Part ``registration`` (one fresh vehicle per sample, VehicleClient.register):
    RG1                 Vehicle.make_request() on the Pi
    RG2_RTT             encode (PID, X_v) -> RTA (RG2) -> decode (R_v, mu_v): the full round trip
    RG2_RTA             the RTA's RG2 time (msk recovery through bio + PUF, RID check, issue)
    RG2_net             RG2_RTT - RG2_RTA (network, both TCP stacks, framing)
    RG3                 the RG3 check and key set-up on the Pi (without the ledger write)
    Publish_RTT         IV-F Register round trip (RTA writes the pseudonym to the ledger)
    Publish_RTA         the RTA's IV-F Register time (DSMT leaf, root, block)
    Total_RG1-RG3       RG1 + RG2_RTT + RG3: registration as in Section IV-B
    Total_with_ledger   RG1 to the ledger receipt, everything above

Part ``revocation`` (per sample: register a fresh vehicle, fill its pool, send one message that must be
accepted, all untimed; then, timed from t0):
    t0 -> REVOKE PID to the RTA -> reply (new block) -> On-SignCryption of the next message -> send
       -> RSU verdict (must be REVOKED) at t1
    Total               t1 - t0: revocation-to-rejection time
    RTA_revoke          the RTA's IV-F Revoke time (leaves <- H("0"), new root, new block, index update)
    Revoke_net          revoke round trip - RTA_revoke
    OnSign              On-SignCryption of the next message (pooled token)
    RSU_reject          the RSU's time for that message (ledger sync sees the Revoke block -> REVOKED)
    Msg_net             message round trip (incl. encode) - RSU_reject
  The RTA and the RSU share the local ledger in one process, so block propagation to the RSU takes no
  network time here (with Fabric, M7, it would add the block-dissemination latency).

Part ``trace`` (PIDs of vehicles registered beforehand, drawn at random before each run):
    Trace_RTA           the RTA's IV-F Trace time (msk recovery through bio + PUF, RID = PID xor H3(s.X_v))
    Trace_RTT           the round trip seen by the requester
  Every traced RID is compared with the vehicle's real RID (column rid_mismatch must be 0).

Timeouts (a request or its reply stalled on the link for more than --timeout-s, default 10 s) are results,
not errors: the client drops both connections (a late reply is never read as the answer to the next request),
reconnects, and repeats the sample with fresh inputs (a fresh vehicle), so every row still has runs x iters
samples. The number of timeouts per part is in the column ``timeouts`` and in env.json. The step fails
(exit 1, after the CSV is written) only on a real error: a revocation that is not followed by a REVOKED
rejection, a traced RID that does not match, more than --max-timeouts timeouts in one part, or a server
that cannot be reached again.

Usage: python -m bench.bench_testbed --server IP [--parts registration revocation trace]
                                     [--mode optimized] [--link LABEL] [--quick] [--out DIR]
                                     [--timeout-s 10] [--max-timeouts 100]
"""

from __future__ import annotations

import gc
import random
import secrets
import time
from collections import Counter

from net import protocol as p
from net.vehicle_client import VehicleClient
from psoosc.encoding import ID_LEN

from bench.common import PowerError, Recorder, banner, parse_args

PARTS = ("registration", "revocation", "trace")
REG_ROWS = ("RG1", "RG2_RTT", "RG2_RTA", "RG2_net", "RG3", "Publish_RTT", "Publish_RTA",
            "Total_RG1-RG3", "Total_with_ledger")
REV_ROWS = ("Total", "RTA_revoke", "Revoke_net", "OnSign", "RSU_reject", "Msg_net")
TRACE_ROWS = ("Trace_RTA", "Trace_RTT")
TRACE_POOL = 1000  # distinct vehicles to trace (more are registered if the registration part did not run)

pc = time.perf_counter_ns


def add_args(ap) -> None:
    ap.add_argument("--server", required=True, help="laptop address (127.0.0.1 for localhost)")
    ap.add_argument("--port", type=int, default=p.DEFAULT_PORT, help="RSU port")
    ap.add_argument("--rta-port", type=int, default=p.DEFAULT_RTA_PORT)
    ap.add_argument("--mode", choices=p.MODES, default="optimized")
    ap.add_argument("--parts", nargs="+", choices=PARTS, default=list(PARTS))
    ap.add_argument("--link", default="unspecified", help="network label for env.json, e.g. wifi-2.4GHz")
    ap.add_argument("--timeout-s", type=float, default=10.0, help="reply timeout per request (s)")
    ap.add_argument("--max-timeouts", type=int, default=100,
                    help="abort a part after this many timeouts (the link is then unusable)")


class TooManyTimeouts(RuntimeError):
    pass


class Retry:
    """Runs one sample; on a timeout counts it for the part, reconnects and runs a fresh sample."""

    def __init__(self, c: VehicleClient, limit: int) -> None:
        self.c, self.limit, self.count = c, limit, Counter()

    def __call__(self, part: str, fn):
        while True:
            try:
                return fn()
            except TimeoutError:
                self.count[part] += 1
                print(f"    [{part}] no reply within {self.c.timeout_s:g} s -> counted as timeout; "
                      f"reconnecting and repeating the sample", flush=True)
                if self.count[part] > self.limit:
                    raise TooManyTimeouts(f"[{part}] more than {self.limit} timeouts")
                self.c.reconnect()


def _timed_runs(cfg, one_sample, rows):
    """warmup untimed calls, then runs x iters timed calls; one_sample() returns {row: ns}."""
    for _ in range(cfg.warmup):
        one_sample()
    per_run = {k: [] for k in rows}
    for _ in range(cfg.runs):
        cur = {k: [] for k in rows}
        gc.collect()
        gc.disable()
        try:
            for _ in range(cfg.iters):
                for k, v in one_sample().items():
                    cur[k].append(float(v))
        finally:
            gc.enable()
        for k in rows:
            per_run[k].append(cur[k])
    return per_run


def part_registration(cfg, c: VehicleClient, rec: Recorder, meta: dict, registered: list, retry: Retry) -> None:
    def sample():
        RID = secrets.token_bytes(ID_LEN)
        v = c.register(RID)
        registered.append((v.PID, RID))
        r = c.last_registration
        return {k: r[k] for k in REG_ROWS}

    print(f"  [registration] {cfg.warmup} warm-up + {cfg.runs} x {cfg.iters} registrations", flush=True)
    per_run = _timed_runs(cfg, lambda: retry("registration", sample), REG_ROWS)
    for k in REG_ROWS:
        rec.add_row(k, per_run[k], meta={**meta, "part": "registration"}, warmup=cfg.warmup, iters=cfg.iters,
                    extra={"timeouts": retry.count["registration"]})


def part_revocation(cfg, c: VehicleClient, rec: Recorder, meta: dict, retry: Retry) -> dict:
    L = c.params.msg_len
    counts = {"pre_accepted": 0, "rejected_revoked": 0, "other": {}}

    def sample():
        v = c.register()                                              # untimed set-up
        c.fill_pool(2)
        m1, m2 = secrets.token_bytes(L), secrets.token_bytes(L)
        pre, _ = c.send(v.signcrypt(m1, c.ID_rsu).to_bytes())
        t0 = pc()
        rv = c.revoke(v.PID)                                          # RTA: Revoke block
        t1 = pc()
        ct = v.signcrypt(m2, c.ID_rsu)                                # next message
        t2 = pc()
        verdict, t_rsu = c.send(ct.to_bytes())
        t3 = pc()
        counts["pre_accepted"] += pre == "accept"       # counted only for completed samples (no timeout)
        if verdict == "revoked":
            counts["rejected_revoked"] += 1
        else:
            counts["other"][verdict] = counts["other"].get(verdict, 0) + 1
        return {"Total": t3 - t0, "RTA_revoke": rv["rta_ns"], "Revoke_net": (t1 - t0) - rv["rta_ns"],
                "OnSign": t2 - t1, "RSU_reject": t_rsu, "Msg_net": (t3 - t2) - t_rsu}

    print(f"  [revocation] {cfg.warmup} warm-up + {cfg.runs} x {cfg.iters} revocations", flush=True)
    per_run = _timed_runs(cfg, lambda: retry("revocation", sample), REV_ROWS)
    n = cfg.warmup + cfg.runs * cfg.iters
    extra = {"sent": n, "pre_accepted": counts["pre_accepted"], "rejected_revoked": counts["rejected_revoked"],
             "timeouts": retry.count["revocation"]}
    for k in REV_ROWS:
        rec.add_row(k, per_run[k], meta={**meta, "part": "revocation"}, warmup=cfg.warmup, iters=cfg.iters,
                    extra=extra)
    flag = "" if counts["rejected_revoked"] == n and counts["pre_accepted"] == n else f"   <-- UNEXPECTED {counts}"
    print(f"  [revocation] {counts['rejected_revoked']}/{n} next messages rejected as revoked; "
          f"timeouts {retry.count['revocation']}{flag}", flush=True)
    counts["ok"] = not flag
    return counts


def part_trace(cfg, c: VehicleClient, rec: Recorder, meta: dict, registered: list, retry: Retry) -> dict:
    def register_one():
        RID = secrets.token_bytes(ID_LEN)
        registered.append((c.register(RID).PID, RID))

    while len(registered) < TRACE_POOL and len(registered) < cfg.warmup + cfg.runs * cfg.iters:
        retry("trace_setup", register_one)
    mismatches = 0
    queue: list = []

    def sample():
        nonlocal mismatches
        if not queue:                                                 # untimed refill (fresh random order)
            queue.extend(random.sample(registered, len(registered)))
        PID, RID = queue.pop()
        got, t_rta, rtt = c.trace(PID)
        mismatches += got != RID
        return {"Trace_RTA": t_rta, "Trace_RTT": rtt}

    print(f"  [trace] {cfg.warmup} warm-up + {cfg.runs} x {cfg.iters} traces over {len(registered)} PIDs", flush=True)
    per_run = _timed_runs(cfg, lambda: retry("trace", sample), TRACE_ROWS)
    for k in TRACE_ROWS:
        rec.add_row(k, per_run[k], meta={**meta, "part": "trace"}, warmup=cfg.warmup, iters=cfg.iters,
                    extra={"rid_mismatch": mismatches, "distinct_pids": len(registered),
                           "timeouts": retry.count["trace"]})
    if mismatches:
        print(f"  [trace] <-- {mismatches} traced RIDs did NOT match", flush=True)
    return {"rid_mismatch": mismatches, "distinct_pids": len(registered)}


def main(argv=None) -> None:
    cfg, ns = parse_args("testbed", "Registration, revocation-to-rejection and Trace over the network (M5)",
                         add_args, argv)
    banner(cfg)
    print(f"  server {ns.server} (RSU {ns.port}, RTA {ns.rta_port}), mode {ns.mode}, parts {ns.parts}", flush=True)
    rec = Recorder(cfg)
    meta = {"mode": ns.mode}
    info: dict = {"server": ns.server, "rsu_port": ns.port, "rta_port": ns.rta_port, "link": ns.link,
                  "mode": ns.mode, "parts": ns.parts}
    registered: list = []
    with VehicleClient(ns.server, ns.port, ns.mode, timeout_s=ns.timeout_s, rta_port=ns.rta_port) as c:
        c.connect()
        retry = Retry(c, ns.max_timeouts)
        info.update({"clock_offset_ms": c.clock_offset_ms, "hello_rtt_ms": c.hello_rtt_ms,
                     "ID_rsu": c.ID_rsu.hex(), "msg_len": c.params.msg_len})
        print(f"  clock offset {c.clock_offset_ms:+.1f} ms", flush=True)
        if "registration" in ns.parts:
            part_registration(cfg, c, rec, meta, registered, retry)
        if "revocation" in ns.parts:
            info["revocation"] = part_revocation(cfg, c, rec, meta, retry)
        if "trace" in ns.parts:
            info["trace"] = part_trace(cfg, c, rec, meta, registered, retry)
        status = retry("status", c.status)
        info["timeouts"] = dict(retry.count)
        info["reconnects"] = c.reconnects
    problems = []
    if "revocation" in info and not info["revocation"]["ok"]:
        problems.append(f"revocation: unexpected verdicts {info['revocation']}")
    if info.get("trace", {}).get("rid_mismatch"):
        problems.append(f"trace: {info['trace']['rid_mismatch']} traced RIDs did not match")
    info["problems"] = problems
    rec.env_extra.update({"testbed": info, "server": status})
    events = status.get("power_events_since_start") or []
    if events or status.get("on_ac_power") is False:
        msg = (f"server not on uninterrupted AC power (on_ac_power={status.get('on_ac_power')}, "
               f"{len(events)} battery/sleep event(s) since server start: {events[:3]})")
        if rec.require_ac:
            raise PowerError(msg + "; run discarded")
        print(f"WARNING: {msg}", flush=True)
    rec.write()
    if info["timeouts"]:
        print(f"  timeouts (counted, samples repeated): {info['timeouts']}", flush=True)
    if problems:
        for msg in problems:
            print(f"ERROR: {msg}", flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
