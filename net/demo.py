"""Evidence mode (``--demo``) for the paper's console figures: console output only.

    laptop:  python -m net.mac_servers --demo [--ip-label <Wi-Fi IP>]    (scripts/mac_start_servers.sh --demo)
    Pi:      python -m net.scenario --demo --server <MAC_IP>               (scripts/pi_demo.sh <MAC_IP>)

One short line per protocol step, ``HH:MM:SS.mmm  ROLE  message   time``, in UTC; every line fits in
79 columns so that nothing wraps in a normal-width terminal (tests/test_demo.py checks this).
Nothing here is a measurement: paper numbers come only from ``bench/`` raw CSVs via ``analysis/``.

What the demo changes, and what it does not:
- The scheme (psoosc/) is not changed. The laptop side uses subclasses of the services
  (``DemoRTAService``, ``DemoRSUService``, ``DemoMacServers``) that record each step and print it after
  the reply has been sent, so printing never falls inside a timed interval.
- To show US1, US2 and US3 as separate steps, ``demo_unsigncrypt`` runs Un-SignCryption of one
  ciphertext step by step with the RSU's own methods and the same scheme functions as
  ``RSU.unsigncrypt`` (pre-checks ``_admit``, ``recover_L``, ``recover_m_alpha``, ``batch_check``,
  US4 ``locate_invalid``, ``_finish``); tests/test_demo.py checks that both give the same verdicts.
- To show the msk recovery inside RG2 and Trace as its own step, the demo process wraps
  ``psoosc.scheme.recover_msk`` with a timer (``install_msk_timer``); bench/ never imports this module.

Secrets are never printed: not s, x_v, mu_v, l_v, x_rsu, mu_rsu, the message or the real identity RID.
Messages and RIDs are shown only as a fingerprint = first 8 hex digits of SHA-256, so the two consoles can
be matched in a figure; pseudonyms (PID) and public values are shown as their first 8 bytes in hex.

TESTBED: a local SQLite ledger replaces the consortium blockchain; the PUF and the biometric are emulated.
"""

from __future__ import annotations

import hashlib
import json
import platform
import secrets
import struct
import subprocess
import sys
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from psoosc import scheme
from psoosc.encoding import ID_LEN, dec_point, enc_point
from psoosc.rsu import RSU, Verdict
from psoosc.units import ms_signed, ms_unit

from . import protocol as p
from .mac_servers import MacServers
from .rsu_server import RSUService
from .rta_server import RTAService

pc = time.perf_counter_ns
REPO = Path(__file__).resolve().parents[1]

WIDTH = 79                      # longest console line
PREFIX = 19                     # "HH:MM:SS.mmm  ROLE  "
TIME_W = 12                     # "99999.9999 ms"
MSG_W = WIDTH - PREFIX - 1 - TIME_W   # message text of a timed line (47)
RULE = "=" * WIDTH

TESTBED_NOTE = ("TESTBED: local SQLite ledger replaces the consortium blockchain;",
                "         PUF and biometric are emulated in software.")
CONSOLE_NOTE = ("Console values are for the figure only; paper numbers come from",
                "bench/ raw CSVs via analysis/.")


# --------------------------------------------------------------------------- helpers
def fp(b: bytes) -> str:
    """Fingerprint shown instead of a secret: first 8 hex digits of SHA-256."""
    return hashlib.sha256(b).hexdigest()[:8]


def short(b: bytes) -> str:
    """Public values (PID, ID_rsu, roots): first 8 bytes in hex."""
    return b[:8].hex() + ".."


def ms(ns: float) -> str:
    """ms, 4 decimals, at least 2 significant digits (README: Measurement methodology)."""
    return ms_unit(ns)


def git_commit() -> str:
    """'<commit> (clean)' or '(+uncommitted changes)'. The Pi bundle has no .git: there the commit and
    dirty flag recorded in BUNDLE_INFO.json at bundle time are used (scripts.env_report)."""
    try:
        head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True,
                              text=True, timeout=5, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, timeout=5, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        from scripts.env_report import _bundle_git
        g = _bundle_git()
        if not g.get("commit"):
            return "unknown (no git checkout, no BUNDLE_INFO.json)"
        head, dirty = g["commit"], g.get("dirty")
    return f"{head} {'(+uncommitted changes)' if dirty else '(clean)'}"


def demo_config(msg_len: int, delta_T_ms: int) -> dict:
    """The parameters both consoles must agree on; its SHA-256 is printed in both headers."""
    return {"curve": "P-256 (secp256r1)", "msg_len_B": msg_len, "delta_T_ms": delta_T_ms,
            "points": "SEC1 compressed (D5)", "hashes": "D4", "framing": "4 B length + 1 B type"}


def config_sha256(msg_len: int, delta_T_ms: int) -> str:
    blob = json.dumps(demo_config(msg_len, delta_T_ms), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def host_line() -> str:
    """OS, arch, Python (no hostname). On the Pi the kernel is 64-bit (aarch64), Python 32-bit (armhf)."""
    bits = struct.calcsize("P") * 8
    return f"{platform.system()} {platform.machine()}, {bits}-bit Python {platform.python_version()}"


class DemoLog:
    """Prints ``HH:MM:SS.mmm  ROLE  message`` (UTC). Times are perf_counter_ns values mapped to wall time
    through one anchor, so a line printed after an event carries the event's own time."""

    def __init__(self, emit=None) -> None:
        self.emit = emit or (lambda s: print(s, flush=True))
        self._wall0 = time.time_ns()
        self._pc0 = pc()

    def wall(self, t: int) -> datetime:
        return datetime.fromtimestamp((self._wall0 + t - self._pc0) / 1e9, tz=timezone.utc)

    def at(self, t: int, role: str, msg: str, dt: float | None = None) -> None:
        ts = self.wall(t).strftime("%H:%M:%S.%f")[:-3]
        text = msg if dt is None else f"{msg:<{MSG_W}} {ms(dt):>{TIME_W}}"
        self.emit(f"{ts}  {role:<3}  {text}")

    def now(self, role: str, msg: str, dt: float | None = None) -> None:
        self.at(pc(), role, msg, dt)

    def rule(self, title: str = "") -> None:
        self.emit(f"--- {title} ".ljust(WIDTH, "-") if title else "-" * WIDTH)

    def raw(self, text: str = "") -> None:
        self.emit(text)

    def banner(self, role: str, msg_len: int, delta_T_ms: int, extra: str = "") -> None:
        """Header of both consoles (git commit first after the title, as in the B-FAIL figures)."""
        e = self.emit
        e(RULE)
        e(f"PS-OOSC testbed — {role}  [--demo evidence mode]")
        e(f"git commit : {git_commit()}")
        e(f"date (UTC) : {self.wall(pc()).isoformat(timespec='seconds')}")
        e(f"host       : {host_line()}")
        e(f"config     : sha256={config_sha256(msg_len, delta_T_ms)[:16]}{extra}")
        e(f"scheme     : curve P-256, ΔT = {delta_T_ms} ms, |m| = {msg_len} B")
        for line in TESTBED_NOTE:
            e(line)
        e("Times UTC. Secrets never printed; fp = first 8 hex of SHA-256.")
        e(RULE)

    def footer(self, first: str) -> None:
        self.emit(RULE)
        self.emit(first)
        for line in CONSOLE_NOTE:
            self.emit(line)
        self.emit(RULE)


# --------------------------------------------------------------------------- msk timer (demo process only)
LAST_MSK_NS: list[int] = []


def install_msk_timer() -> None:
    """DEMO ONLY: wrap ``psoosc.scheme.recover_msk`` so RG2 and Trace can show the msk recovery as a step.
    The RTA calls it as ``scheme.recover_msk``, so the wrapper is used without changing psoosc/."""
    if getattr(scheme.recover_msk, "_demo_timer", False):
        return
    inner = scheme.recover_msk

    def timed(*args, **kwargs):
        t0 = pc()
        try:
            return inner(*args, **kwargs)
        finally:
            LAST_MSK_NS.append(pc() - t0)

    timed._demo_timer = True  # type: ignore[attr-defined]
    scheme.recover_msk = timed


def _take_msk_ns() -> int | None:
    v = LAST_MSK_NS[-1] if LAST_MSK_NS else None
    LAST_MSK_NS.clear()
    return v


# --------------------------------------------------------------------------- RSU: Un-SignCryption step by step
def demo_unsigncrypt(rsu: RSU, raw: bytes) -> tuple[Verdict, dict]:
    """Un-SignCryption of ONE ciphertext with every step timed (console only).

    Same steps and functions as ``RSU.unsigncrypt([raw])`` (see rsu.py: _admit, _prepare = scheme.prepare,
    batch_check, locate_invalid, _finish), split so that US1, US2 and US3 can be shown separately."""
    st: dict = {}
    t0 = pc()
    verdicts, survivors = rsu._admit([raw])            # decode, Ts freshness, replay (D8), ledger lookup
    t1 = pc()
    st["pre"] = t1 - t0
    rsu.last_search = None
    if not survivors:
        return verdicts[0], st
    (_, ct, e), = survivors
    inv_rsu = rsu._inv_rsu()                             # (mu_rsu + x_rsu)^-1 (cached in optimized mode)
    L = scheme.recover_L(ct.M_v, inv_rsu)                # US1
    t2 = pc()
    m, alpha = scheme.recover_m_alpha(ct, L, e.X, e.R)   # US2
    item = scheme.VerifyItem(beta=ct.beta, alpha=alpha, X=e.X, R=e.R, h=e.h, L=L)
    t3 = pc()
    ok = scheme.batch_check([item], rsu.params.P_pub)    # US3 (beta = sum beta_i, batch equation)
    t4 = pc()
    st.update(US1=t2 - t1, US2=t3 - t2, US3=t4 - t3, US3_ok=ok)
    bad: set[int] = set()
    if not ok:                                           # US4
        rsu.last_search = scheme.locate_invalid([item], rsu.params.P_pub, rsu.us4_variant)
        bad = set(rsu.last_search.invalid)
        st["US4"] = pc() - t4
    v = rsu._finish(verdicts, survivors, [m], bad)[0]
    return v, st


# --------------------------------------------------------------------------- laptop services
class DemoRTAService(RTAService):
    """RTAService that records each request for the console. Operations are inherited unchanged."""

    def handle(self, conn: dict, mtype: int, payload: bytes):
        LAST_MSK_NS.clear()
        t0 = pc()
        reply, line = super().handle(conn, mtype, payload)
        t1 = pc()
        conn.setdefault("demo", []).append({"mtype": mtype, "t0": t0, "t1": t1, "payload": payload,
                                            "reply": reply, "msk_ns": _take_msk_ns()})
        return reply, line


class DemoRSUService(RSUService):
    """RSUService whose GAMMA handling runs ``demo_unsigncrypt`` (US1-US3 timed separately)."""

    def handle(self, conn: dict, mtype: int, payload: bytes):
        if mtype != p.GAMMA:
            reply, line = super().handle(conn, mtype, payload)
            if mtype == p.HELLO:
                conn["hello"] = True
                conn.setdefault("demo", []).append({"mtype": mtype, "t1": pc(), "mode": conn["rsu"].mode,
                                                    "ID_rsu": conn["rsu"].ID_rsu})
            return reply, line
        rsu = conn.get("rsu")
        if rsu is None:
            raise ValueError("GAMMA before HELLO")
        t0 = pc()
        verdict, st = demo_unsigncrypt(rsu, payload)
        t1 = pc()
        outcome = verdict.outcome.value
        self.counts[outcome] = self.counts.get(outcome, 0) + 1
        conn.setdefault("verdicts", Counter())[outcome] += 1
        conn["n_gamma"] = conn.get("n_gamma", 0) + 1
        conn.setdefault("demo", []).append({
            "mtype": mtype, "t0": t0, "t1": t1, "n": conn["n_gamma"], "len": len(payload), "steps": st,
            "outcome": outcome, "PID": verdict.PID, "m_fp": fp(verdict.m) if verdict.m else None,
            "search": rsu.last_search})
        return struct.pack(">BQ", p.OUTCOMES.index(outcome), t1 - t0), None


PRECHECK_FAIL = {
    "malformed": "decoding gamma failed",
    "stale": "Ts not fresh: |now - Ts| > ΔT",
    "replay": "(PID, Ts, beta) seen within ΔT (D8)",
    "unknown_pid": "PID not on the ledger",
    "revoked": "PID revoked (leaf = H(\"0\"))",
}

PHASE = {p.HELLO: "vehicle session", p.RG1: "IV-B Registration", p.PUBLISH: "IV-B Registration",
         p.GAMMA: "IV-E Un-SignCryption (RSU)", p.REVOKE: "IV-F Revocation (RTA)",
         p.TRACE: "IV-F Trace (RTA)"}


class DemoMacServers(MacServers):
    """MacServers that prints the --demo console. Serving and framing are inherited unchanged; the per-request
    lines are printed after the reply has been sent."""

    def __init__(self, host: str = "0.0.0.0", rsu_port: int = p.DEFAULT_PORT, rta_port: int = p.DEFAULT_RTA_PORT,
                 msg_len: int = 100, delta_T_ms: int = 2000, ip_label: str | None = None, emit=None) -> None:
        install_msk_timer()
        self.dlog = DemoLog(emit)
        self._phase = ""
        t_start = pc()
        super().__init__(host, rsu_port, rta_port, msg_len, delta_T_ms, quiet=True,
                         rta_cls=DemoRTAService, rsu_cls=DemoRSUService)
        LAST_MSK_NS.clear()
        # The first SEC1 point decompression in a process costs ~17 ms (one-time set-up inside pycryptodome);
        # without this, the first RG2 of the figure would show it. Benchmarks warm up 100 times instead.
        dec_point(enc_point(self.params.P_pub))
        L = self.dlog
        L.banner("RTA + RSU (laptop)", msg_len, delta_T_ms)
        t = t_start + self.rta.setup_ns
        L.at(t, "RTA", "IV-A Setup: s <-R Zq*, P_pub = s.P", self.rta.setup_ns)
        L.at(t, "RTA", "  s sealed by biometric + PUF (FGen, PUF, FGen)")
        L.at(t, "RTA", "  s, T_TA deleted; kept P_pub, tau_TA, B_TA, ch_TA, D_TA")
        for mode, rsu in self.rsu.rsus.items():
            t += self.rsu.rg4_ns[mode]
            L.at(t, "RSU", f"RG4 {mode} RSU {short(rsu.ID_rsu)} on ledger", self.rsu.rg4_ns[mode])
        where = ip_label or host
        L.now("SRV", f"listening on {where}: RSU :{self.rsu_port}, RTA :{self.rta_port}")
        L.now("SRV", "waiting for the vehicle (Ctrl-C to stop)")

    # quiet base logging; server-side errors still get a short line
    def log(self, role: str, msg: str) -> None:
        if msg.startswith("rejected"):
            self.dlog.now(role, ("ERROR " + msg[len("rejected "):])[:WIDTH - PREFIX])

    def _readable(self, sock, service, state) -> None:
        state["t_rx"] = pc()
        super()._readable(sock, service, state)

    def _dispatch(self, sock, service, state, mtype: int, payload: bytes) -> bool:
        ok = super()._dispatch(sock, service, state, mtype, payload)
        t_tx = pc()
        for ev in state.pop("demo", []):
            self._emit(ev, state, t_tx)
        return ok

    def _drop(self, sock, service, state, why: str = "closed") -> None:
        super()._drop(sock, service, state, why)
        if service is self.rsu and state.get("hello"):
            v = state.get("verdicts", Counter())
            acc = v.pop("accept", 0)
            rej = ", ".join(f"{n} {k}" for k, n in sorted(v.items()))
            L = self.dlog
            L.rule()
            L.now("RSU", f"session end {state['peer']}")
            L.now("RSU", f"  {acc} ACCEPT; REJECT: {rej or 'none'}")
            L.now("RTA", f"  ledger height {self.rta.registry.height()}")
            L.footer("Waiting for the next vehicle (Ctrl-C to stop).")
            self._phase = ""

    # ----------------------------------------------------------------- console lines
    def _phase_rule(self, mtype: int) -> None:
        title = PHASE.get(mtype)
        if title and title != self._phase:
            self.dlog.rule(title)
            self._phase = title

    def _emit(self, ev: dict, state: dict, t_tx: int) -> None:
        L, mt = self.dlog, ev["mtype"]
        t_rx = state.get("t_rx", ev.get("t0", t_tx))
        peer = state["peer"].rsplit(":", 1)[0]
        self._phase_rule(mt)
        if mt == p.HELLO:
            L.at(t_rx, "RSU", f"vehicle {state['peer']} connected (HELLO)")
            L.at(ev["t1"], "RSU", f"-> Sigma, RSU pk {short(ev['ID_rsu'])}, {ev['mode']}")
            return
        rx = p.FRAME_OVERHEAD + len(ev["payload"]) if "payload" in ev else p.FRAME_OVERHEAD + ev["len"]
        if mt == p.RG1:
            r = ev["reply"]
            t_rta = int.from_bytes(r[-p.T_LEN:], "big")
            msk = ev["msk_ns"] or 0
            L.at(t_rx, "RTA", f"<- RG1 (PID, X_v) from {peer}: {rx} B")
            L.at(t_rx, "RTA", f"   PID {short(ev['payload'][:ID_LEN])}")
            L.at(ev["t0"] + msk, "RTA", "RG2 msk recovered: bio' + PUF, ch_TA ok", msk)
            L.at(ev["t1"], "RTA", "RG2 RID = PID xor H3(s.X_v); (R_v, mu_v)", t_rta - msk)
            L.at(t_tx, "RTA", f"-> (R_v, mu_v) {p.FRAME_OVERHEAD + len(r)} B; RG2 total", t_rta)
        elif mt == p.PUBLISH:
            leaf, height, t_rta = struct.unpack(">QQQ", ev["reply"][:24])
            L.at(t_rx, "RTA", f"<- IV-F Register (PID, X_v, R_v): {rx} B")
            L.at(ev["t1"], "RTA", f"IV-F DSMT leaf {leaf}, block #{height} appended", t_rta)
            L.at(t_tx, "RTA", f"   root {short(ev['reply'][24:])}")
        elif mt == p.GAMMA:
            self._emit_gamma(ev, peer, rx, t_rx, t_tx)
        elif mt == p.REVOKE:
            height, t_rta = struct.unpack(">QQ", ev["reply"][:16])
            L.at(t_rx, "RTA", f"<- REVOKE PID {short(ev['payload'])}")
            L.at(ev["t1"], "RTA", f"IV-F leaves -> H(\"0\"), block #{height} appended", t_rta)
            L.at(t_tx, "RTA", f"   root {short(ev['reply'][16:])}, vehicle revoked")
        elif mt == p.TRACE:
            RID, t_rta = ev["reply"][:ID_LEN], int.from_bytes(ev["reply"][ID_LEN:], "big")
            msk = ev["msk_ns"] or 0
            L.at(t_rx, "RTA", f"<- TRACE PID {short(ev['payload'])}")
            L.at(ev["t0"] + msk, "RTA", "Trace msk recovered: bio' + PUF, ch_TA ok", msk)
            L.at(ev["t1"], "RTA", f"Trace RID = PID xor H3(s.X_v), fp {fp(RID)}", t_rta)

    def _emit_gamma(self, ev: dict, peer: str, rx: int, t_rx: int, t_tx: int) -> None:
        L, st, out = self.dlog, ev["steps"], ev["outcome"]
        t = ev["t0"] + st["pre"]
        L.at(t_rx, "RSU", f"<- gamma #{ev['n']} from {peer}: {rx} B (gamma {ev['len']} B)")
        if "US1" not in st:
            L.at(t, "RSU", f"pre-check: {PRECHECK_FAIL.get(out, out)}", st["pre"])
        else:
            L.at(t, "RSU", "pre-checks: Ts fresh, no replay, PID on ledger", st["pre"])
            t += st["US1"]
            L.at(t, "RSU", "US1 L_v = (mu_rsu + x_rsu)^-1 . M_v", st["US1"])
            t += st["US2"]
            L.at(t, "RSU", "US2 m = delta xor H5(L_v), alpha = H6(..)", st["US2"])
            t += st["US3"]
            L.at(t, "RSU", f"US3 beta.P == sum(..) + L_v {'holds' if st['US3_ok'] else 'FAILS'}", st["US3"])
            if "US4" in st:
                s = ev["search"]
                L.at(t + st["US4"], "RSU", f"US4 isolates {len(s.invalid)} invalid gamma (n = 1)", st["US4"])
        verdict = (f"ACCEPT, m fp {ev['m_fp']}" if out == "accept" else f"REJECT ({out})")
        pid = short(ev["PID"]) if ev["PID"] else "-"
        L.at(ev["t1"], "RSU", f"{verdict}; PID {pid}")
        L.at(t_tx, "RSU", f"-> verdict {p.FRAME_OVERHEAD + 9} B; RSU processing", t_tx - t_rx)


def serve_demo(a) -> None:
    """``python -m net.mac_servers --demo``: build and run DemoMacServers until Ctrl-C."""
    import signal

    def _term(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGHUP, _term)
    srv = DemoMacServers(a.host, a.rsu_port, a.rta_port, a.msg_len, a.delta_t, a.ip_label)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    st = srv.status()
    if a.summary:
        a.summary.parent.mkdir(parents=True, exist_ok=True)
        st["demo"] = True
        a.summary.write_text(json.dumps(st, indent=2) + "\n")
    srv.dlog.footer(f"stopped. verdicts {dict(st['verdicts'])}")


# --------------------------------------------------------------------------- vehicle (Pi)
def run_vehicle(a, emit) -> int:
    """``python -m net.scenario --demo``: one vehicle session, evidence mode. Returns 0 if every step
    behaved as expected. Prints the header after HELLO, because |m| and ΔT come from the laptop."""
    from .vehicle_client import ClockOffsetError, VehicleClient

    L = DemoLog(emit)
    failures: list[str] = []

    def check(cond: bool, what: str) -> None:
        if not cond:
            failures.append(what)

    RID = secrets.token_bytes(ID_LEN)
    F = p.FRAME_OVERHEAD
    with VehicleClient(a.server, a.port, a.mode, rta_port=a.rta_port) as c:
        t_c0 = pc()
        try:
            c.connect()
        except ClockOffsetError as exc:
            L.raw(f"ABORT: {exc}")
            return 3
        t_c1 = pc()
        L.banner("vehicle OBU (Raspberry Pi)", c.params.msg_len, c.delta_T_ms, f"  D6 mode: {a.mode}")
        loc, peer = c.sock.getsockname(), c.sock.getpeername()
        L.at(t_c0, "OBU", f"TCP {loc[0]} -> {peer[0]} (RSU :{c.port}, RTA :{c.rta_port})")
        L.at(t_c1, "OBU", f"<- HELLO: Sigma, RSU pk {short(c.ID_rsu)}")
        L.at(t_c1, "OBU", f"   clock offset laptop - Pi {ms_signed(c.clock_offset_ms)} ms "
                          f"(limit {c.delta_T_ms / 4:.0f} ms)")

        # ---------------------------------------------------------- IV-B registration
        L.rule("IV-B Registration")
        t0 = pc()
        v = c.register(RID)
        r = c.last_registration
        t = t0 + r["RG1"]
        L.at(t, "OBU", "RG1 x_v <-R Zq*, X_v = x_v.P", r["RG1"])
        L.at(t, "OBU", f"    PID = RID xor H3(x_v.P_pub) = {short(v.PID)}")
        L.at(t, "OBU", f"-> RG1 (PID, X_v) to RTA: {F + r['rg1_bytes']} B")
        t += r["RG2_RTT"]
        L.at(t, "OBU", f"<- RG2 (R_v, mu_v): {F + r['rg2_bytes'] + p.T_LEN} B; round trip", r["RG2_RTT"])
        L.at(t, "OBU", "   of which RTA (msk recovery + issue)", r["RG2_RTA"])
        t += r["RG3"]
        L.at(t, "OBU", "RG3 mu_v.P == R_v + h_v.P_pub holds", r["RG3"])
        t += r["Publish_RTT"]
        L.at(t, "OBU", f"IV-F on ledger: leaf {r['leaf']}, block #{r['height']}; RTT", r["Publish_RTT"])
        L.at(t, "OBU", "registration RG1-RG3 (without ledger)", r["Total_RG1-RG3"])

        # ---------------------------------------------------------- IV-C / IV-D signcryption
        L.rule("IV-C Off-SignCryption / IV-D On-SignCryption")
        t0 = pc()
        token = v.offline(c.ID_rsu)                                    # Off-SignCryption
        t1 = pc()
        t_off = t1 - t0
        L.at(t1, "OBU", "Off-Sign token (M_v, L_v, l_v) for this RSU", t_off)
        m = secrets.token_bytes(c.params.msg_len)
        t_m = pc()
        ct = v.online(m, token)                                        # On-SignCryption
        t2 = pc()
        raw = ct.to_bytes()                                            # encode
        t3 = pc()
        verdict, t_rsu = c.send(raw)                                   # send, RSU, reply
        t4 = pc()
        t_on, t_enc, rtt = t2 - t_m, t3 - t2, t4 - t3
        L.at(t_m, "OBU", f"message m ready: {len(m)} B, fp {fp(m)}")
        L.at(t2, "OBU", "On-Sign delta, alpha, beta -> gamma", t_on)
        L.at(t3, "OBU", f"encode gamma (PID, delta, beta, M_v, Ts): {len(raw)} B", t_enc)
        L.at(t3, "OBU", f"-> gamma sent to RSU: frame {F + len(raw)} B")
        L.at(t4, "OBU", f"<- {verdict.upper()} from RSU: {F + 9} B; round trip", rtt)
        check(verdict == "accept", "message accepted")
        bar = "-" * WIDTH
        L.raw(bar)
        L.raw(f"SESSION COMPLETE  verdict {verdict.upper()}  m fp {fp(m)}  gamma {len(raw)} B")
        rows = [("t_offsign", t_off, "Off-Sign (before m exists; not in t_total)"),
                ("t_onsign", t_on, "On-Sign: m ready -> gamma"),
                ("t_encode", t_enc, "gamma -> bytes"),
                ("t_network", rtt - t_rsu, "round trip - t_rsu (Wi-Fi, TCP)"),
                ("t_rsu", t_rsu, "RSU decode + Un-Sign (from reply)"),
                ("t_total", t_on + t_enc + rtt, "m ready -> verdict received")]
        for name, val, what in rows:
            L.raw(f"  {name:<10}{ms(val):>13}   {what}")
        L.raw(bar)

        # ---------------------------------------------------------- attacks
        L.rule("Attacks (must be rejected)")
        ct2 = v.signcrypt(secrets.token_bytes(c.params.msg_len), c.ID_rsu)
        bad = replace(ct2, delta=bytes([ct2.delta[0] ^ 0x01]) + ct2.delta[1:])
        t0 = pc()
        verdict, _ = c.send(bad.to_bytes())
        t1 = pc()
        L.at(t0, "OBU", "-> tampered gamma: 1 bit of delta flipped")
        L.at(t1, "OBU", f"<- {verdict.upper()} (US3 fails, US4); round trip", t1 - t0)
        check(verdict == "invalid", "tampered gamma rejected as invalid")
        t0 = pc()
        verdict, _ = c.send(raw)
        t1 = pc()
        L.at(t0, "OBU", "-> replay of the accepted gamma within ΔT")
        L.at(t1, "OBU", f"<- {verdict.upper()} (D8 cache); round trip", t1 - t0)
        check(verdict == "replay", "replay rejected")

        # ---------------------------------------------------------- revocation
        L.rule("IV-F Revocation")
        rv = c.revoke(v.PID)
        t1 = pc()
        L.at(t1, "OBU", f"RTA revoked PID {short(v.PID)}: block #{rv['height']}", rv["rtt_ns"])
        ct3 = v.signcrypt(secrets.token_bytes(c.params.msg_len), c.ID_rsu)
        t0 = pc()
        verdict, _ = c.send(ct3.to_bytes())
        t1 = pc()
        L.at(t1, "OBU", f"next gamma -> {verdict.upper()}; round trip", t1 - t0)
        check(verdict == "revoked", "message after revocation rejected")

        # ---------------------------------------------------------- trace
        L.rule("IV-F Trace (conditional anonymity)")
        got, t_rta, rtt = c.trace(v.PID)
        t1 = pc()
        L.at(t1, "OBU", f"RTA traced PID {short(v.PID)}; round trip", rtt)
        L.at(t1, "OBU", f"   RID fp {fp(got)} vs own RID fp {fp(RID)}: "
                        f"{'MATCH' if got == RID else 'MISMATCH'}")
        check(got == RID, "traced RID matches")

    if failures:
        L.footer(f"DEMO FAILED: {', '.join(failures)}"[:WIDTH])
        return 1
    L.footer("DEMO PASSED: accepted; tampered, replay, revoked rejected; traced")
    return 0


__all__ = ["DemoLog", "DemoMacServers", "demo_unsigncrypt", "install_msk_timer", "run_vehicle", "serve_demo",
           "fp", "config_sha256", "WIDTH"]

if __name__ == "__main__":  # pragma: no cover
    sys.exit("use: python -m net.mac_servers --demo   or   python -m net.scenario --demo --server <MAC_IP>")
