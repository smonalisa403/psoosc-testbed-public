"""End-to-end latency over the network (M5; B-FAIL Section VII), measured on the vehicle.

Start ``python -m net.mac_servers`` (scripts/mac_start_servers.sh) on the laptop first. This script runs on the vehicle (the Pi;
127.0.0.1 for the localhost check). For each D6 mode it connects, registers a fresh vehicle
(RG1-RG3 over TCP + IV-F Register), fills the offline-token pool (untimed, one token per message),
sends ``warmup`` untimed messages, and then runs two scenarios:

    b2b    n_b2b messages back to back (default 5000)
    idle   n_idle messages, each sent after ``idle_ms`` of idle time (default 1000 after 500 ms)

Per message (vehicle clock, time.perf_counter_ns; the sleep is outside the timed span):

    t0 -> Vehicle.signcrypt(m, ID_rsu)             (On-SignCryption with a pooled token; reads Ts)
    t1 -> frame(GAMMA, ct.to_bytes())              (encode)
    t2 -> sendall + receive the RSU's full reply   (round trip)
    t3

    OnSign = t1 - t0, Encode = t2 - t1, RSU = t_rsu (server: decode + Un-Sign, returned in the reply),
    Network = (t3 - t2) - t_rsu, Total = t3 - t0  =  OnSign + Encode + Network + RSU exactly.

Rows: name ∈ {Total, OnSign, Encode, Network, RSU} × scenario ∈ {b2b, idle} × mode, with the usual
statistics, plus the columns sent, answered, accepted, rejected, stale, timeouts and late_or_lost
(verdicts by kind, and the indexes of timed-out messages, in env.json).

Late and lost messages are results, not errors (the scheme and ΔT = 2000 ms are unchanged):
    stale     the RSU answered, but rejected the message because |now - Ts| > ΔT (it arrived late)
    timeout   no reply within --timeout-s (default 10 s; the message, or its reply, was stalled on the link).
              The client drops both connections, so that the late reply is never read as the answer to
              the next message, reconnects (HELLO) and carries on with the next message. A timed-out
              message has no latency sample. (If it reaches the RSU later, the RSU rejects it as stale.)
Latency rows hold the answered messages. The step fails (exit 1, after the CSV is written) only on a
real error: a verdict that cannot occur in this run (invalid, malformed, replay, unknown_pid, revoked),
more than --max-timeouts timeouts in one scenario, or a server that cannot be reached again.
The back-to-back samples are split into consecutive runs of ``iters`` messages (5 x 1000 by default)
for the run-to-run spread; they are still sent without any gap. GC is disabled inside each scenario.

The server's environment record, its power events (macOS) and the clock offset go into env.json.
With --require-ac the run is discarded if the server reports battery power or sleep during the run.

Usage: python -m bench.bench_e2e --server IP [--port 5555] [--rta-port 5556] [--modes faithful optimized]
                                 [--n-b2b 5000] [--n-idle 1000] [--idle-ms 500] [--link LABEL] [--quick]
                                 [--timeout-s 10] [--max-timeouts 100]
"""

from __future__ import annotations

import gc
import secrets
import time
from collections import Counter

from net import protocol as p
from net.vehicle_client import VehicleClient
from psoosc.encoding import Ciphertext

from bench.common import PowerError, Recorder, banner, parse_args

COMPONENTS = ("Total", "OnSign", "Encode", "Network", "RSU")
QUICK_B2B, QUICK_IDLE = 100, 20


def add_args(ap) -> None:
    ap.add_argument("--server", required=True, help="RSU server address (127.0.0.1 for localhost)")
    ap.add_argument("--port", type=int, default=p.DEFAULT_PORT, help="RSU port")
    ap.add_argument("--rta-port", type=int, default=p.DEFAULT_RTA_PORT, help="RTA port (registration)")
    ap.add_argument("--modes", nargs="+", choices=p.MODES, default=list(p.MODES))
    ap.add_argument("--n-b2b", type=int, default=None, help=f"back-to-back messages (5000; quick {QUICK_B2B})")
    ap.add_argument("--n-idle", type=int, default=None, help=f"messages after idle time (1000; quick {QUICK_IDLE})")
    ap.add_argument("--idle-ms", type=int, default=500, help="idle time before each 'idle' message")
    ap.add_argument("--link", default="unspecified", help="network label for env.json, e.g. wifi-5GHz or loopback")
    ap.add_argument("--timeout-s", type=float, default=10.0, help="reply timeout per message (s)")
    ap.add_argument("--max-timeouts", type=int, default=100,
                    help="abort a scenario after this many timeouts (the link is then unusable)")


EXPECTED = {"accept", "stale", "timeout"}   # any other verdict is a real error in this benchmark


class TooManyTimeouts(RuntimeError):
    pass


def run_scenario(c: VehicleClient, msgs: list[bytes], idle_s: float, max_timeouts: int = 100,
                 timed_out: list[int] | None = None) -> tuple[dict[str, list[float]], Counter]:
    """Send one message per entry of ``msgs``; return per-component samples (ns) of the answered messages
    and verdict counts (``timeout`` = no reply in time). Indexes of timed-out messages go to ``timed_out``."""
    v, ID_rsu, sock = c.vehicle, c.ID_rsu, c.sock
    pc = time.perf_counter_ns
    out: dict[str, list[float]] = {k: [] for k in COMPONENTS}
    verdicts: Counter = Counter()
    gc.collect()
    gc.disable()
    try:
        for i, m in enumerate(msgs):
            if idle_s:
                time.sleep(idle_s)
            t0 = pc()
            ct = v.signcrypt(m, ID_rsu)                    # On-SignCryption (pooled token)
            t1 = pc()
            data = p.frame(p.GAMMA, ct.to_bytes())         # encode
            t2 = pc()
            try:
                sock.sendall(data)
                rtype, reply = p.recv_msg(sock)
            except TimeoutError:                           # stalled link: a result, not an error
                verdicts["timeout"] += 1
                if timed_out is not None:
                    timed_out.append(i)
                print(f"    message {i}: no reply within {c.timeout_s:g} s -> counted as timeout; reconnecting",
                      flush=True)
                if verdicts["timeout"] > max_timeouts:
                    raise TooManyTimeouts(f"more than {max_timeouts} timeouts in one scenario")
                c.reconnect()
                sock = c.sock
                continue
            t3 = pc()
            if rtype != p.OK:
                raise p.ProtocolError(f"server error: {reply.decode(errors='replace')}")
            code, t_rsu = int(reply[0]), int.from_bytes(reply[1:9], "big")
            verdicts[p.OUTCOMES[code]] += 1
            out["Total"].append(float(t3 - t0))
            out["OnSign"].append(float(t1 - t0))
            out["Encode"].append(float(t2 - t1))
            out["Network"].append(float(t3 - t2 - t_rsu))
            out["RSU"].append(float(t_rsu))
    finally:
        gc.enable()
    return out, verdicts


def chunks(xs: list[float], size: int) -> list[list[float]]:
    return [xs[i:i + size] for i in range(0, len(xs), size)]


def main(argv=None) -> None:
    cfg, ns = parse_args("e2e", "End-to-end latency vehicle -> RSU over TCP (M5)", add_args, argv)
    n_b2b = ns.n_b2b if ns.n_b2b is not None else (QUICK_B2B if cfg.quick else 5000)
    n_idle = ns.n_idle if ns.n_idle is not None else (QUICK_IDLE if cfg.quick else 1000)
    banner(cfg)
    print(f"  server {ns.server}:{ns.port}, modes {ns.modes}, {n_b2b} back-to-back + {n_idle} after "
          f"{ns.idle_ms} ms idle, warm-up {cfg.warmup}", flush=True)
    rec = Recorder(cfg)
    per_mode: dict[str, dict] = {}
    status = None
    problems: list[str] = []
    for mode in ns.modes:
        with VehicleClient(ns.server, ns.port, mode, timeout_s=ns.timeout_s, rta_port=ns.rta_port) as c:
            c.connect()
            v = c.register()
            n_tokens = cfg.warmup + n_b2b + n_idle
            t = time.perf_counter()
            c.fill_pool(n_tokens)
            fill_s = time.perf_counter() - t
            print(f"[{mode}] PID={v.PID.hex()} registered; clock offset {c.clock_offset_ms:+.1f} ms; "
                  f"{n_tokens} offline tokens in {fill_s:.1f} s", flush=True)
            L = c.params.msg_len
            info = {"clock_offset_ms": c.clock_offset_ms, "hello_rtt_ms": c.hello_rtt_ms,
                    "ID_rsu": c.ID_rsu.hex(), "pool_fill_s": round(fill_s, 2), "verdicts": {},
                    "timed_out_indexes": {}}
            _, wv = run_scenario(c, [secrets.token_bytes(L) for _ in range(cfg.warmup)], 0.0, ns.max_timeouts)
            info["verdicts"]["warmup"] = dict(wv)
            for scenario, n, idle_s in (("b2b", n_b2b, 0.0), ("idle", n_idle, ns.idle_ms / 1000)):
                msgs = [secrets.token_bytes(L) for _ in range(n)]    # fresh inputs, untimed
                timed_out: list[int] = []
                samples, verdicts = run_scenario(c, msgs, idle_s, ns.max_timeouts, timed_out)
                info["verdicts"][scenario] = dict(verdicts)
                info["timed_out_indexes"][scenario] = timed_out
                accepted, stale, timeouts = (verdicts.get(k, 0) for k in ("accept", "stale", "timeout"))
                answered = n - timeouts
                extra = {"sent": n, "answered": answered, "accepted": accepted, "rejected": answered - accepted,
                         "stale": stale, "timeouts": timeouts, "late_or_lost": stale + timeouts}
                for name in COMPONENTS:
                    rec.add_row(name, chunks(samples[name], cfg.iters),
                                meta={"mode": mode, "scenario": scenario}, warmup=cfg.warmup,
                                iters=min(cfg.iters, n), extra=extra)
                flag = "" if accepted == n else f"   <-- {n - accepted} NOT ACCEPTED: {dict(verdicts)}"
                print(f"  [{mode}/{scenario}] accepted {accepted}/{n}; late (stale) {stale}, lost (timeout) "
                      f"{timeouts}: late-or-lost rate {100 * (stale + timeouts) / n:.2f} %{flag}", flush=True)
            for scenario, vs in info["verdicts"].items():
                bad = {k: c_ for k, c_ in vs.items() if k not in EXPECTED}
                if bad:
                    problems.append(f"{mode}/{scenario}: unexpected verdicts {bad}")
            info["reconnects"] = c.reconnects
            assert c.pool_size() == 0
            per_mode[mode] = info
            status = c.status()
    events = status.get("power_events_since_start") or []
    rec.env_extra.update({
        "e2e": {"server": ns.server, "port": ns.port, "link": ns.link, "n_b2b": n_b2b, "n_idle": n_idle,
                "idle_ms": ns.idle_ms, "msg_len": L, "ciphertext_bytes": Ciphertext.wire_size(L),
                "frame_overhead_bytes": p.FRAME_OVERHEAD, "per_mode": per_mode},
        "server": status,
    })
    if events or status.get("on_ac_power") is False:
        msg = (f"server not on uninterrupted AC power (on_ac_power={status.get('on_ac_power')}, "
               f"{len(events)} battery/sleep event(s) since server start: {events[:3]})")
        if rec.require_ac:
            raise PowerError(msg + "; run discarded")
        print(f"WARNING: {msg}", flush=True)
    rec.env_extra["e2e"]["problems"] = problems
    rec.write()
    if problems:
        for msg in problems:
            print(f"ERROR: {msg}", flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
