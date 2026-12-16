"""RSU service (runs on the laptop, port 5555 by default; started by ``net.mac_servers``).

At startup it creates one RSU per D6 mode ("faithful" and "optimized") and registers each with the RTA
through RG4 (x_rsu, X_rsu -> RTA issues (R_rsu, mu_rsu) -> RSU checks mu_rsu·P == R_rsu + h_rsu·P_pub and
writes (ID_rsu, X_rsu, R_rsu) to the ledger). RG4 is an in-process call: both services run in the same
process (see net/mac_servers.py). A single run therefore serves both modes; the vehicle picks one in HELLO.

Requests (see net/protocol.py):
    HELLO   -> Σ (P_pub, |m|), ΔT, the RSU's (ID_rsu, X_rsu, R_rsu) and the server's clock
    GAMMA   -> Un-SignCryption of one ciphertext: pre-checks (decode, Ts freshness, replay cache, ledger
               lookup with Merkle proof and revocation status), US1-US3, US4 on failure. The reply carries
               the verdict and t_rsu = the time of RSU.unsigncrypt([raw]) (decode + Un-Sign), in ns.

Each RSU reads the ledger through its own ``LedgerDirectory`` (proof-checked cache, D10). The directory
syncs with new blocks before every lookup, so a Revoke block written by the RTA evicts the PID at once.
"""

from __future__ import annotations

import secrets
import struct
import time

from psoosc.encoding import DEFAULT_MSG_LEN, ID_LEN, enc_point
from psoosc.pseudonym import LedgerDirectory
from psoosc.rsu import DEFAULT_DELTA_T_MS, RSU
from psoosc.vehicle import now_ms

from . import protocol as p
from .rta_server import RTAService, ms, short

pc = time.perf_counter_ns

REASONS = {
    "accept": "ACCEPT   m recovered; Ts fresh, PID active on the ledger, US1-US3 passed",
    "malformed": "REJECT   malformed ciphertext (decoding failed)",
    "stale": "REJECT   stale: |now - Ts| > dT",
    "replay": "REJECT   replay: (PID, Ts, beta) already accepted within dT (D8)",
    "unknown_pid": "REJECT   unknown PID: not on the ledger",
    "revoked": "REJECT   PID revoked on the ledger (IV-F Validate: leaf = H(\"0\"))",
    "invalid": "REJECT   invalid: US3 batch equation failed",
}


class RSUService:
    role = "RSU"

    def __init__(self, rta: RTAService, log, delta_T_ms: int = DEFAULT_DELTA_T_MS) -> None:
        self.log = log
        self.params = rta.params
        self.registry = rta.registry
        self.delta_T_ms = delta_T_ms
        self.counts: dict[str, int] = {}
        self.rsus: dict[str, RSU] = {}
        self.rg4_ns: dict[str, int] = {}   # RG4 time per mode (console only)
        for mode in p.MODES:
            rsu = RSU(secrets.token_bytes(ID_LEN), self.params, LedgerDirectory(self.registry),
                      mode=mode, delta_T_ms=delta_T_ms)
            t0 = pc()
            req = rsu.make_request()                                # x_rsu, X_rsu
            resp = rta.rta.register_rsu(req)                        # RTA: (R_rsu, mu_rsu)
            rsu.finish_registration(resp)                           # check + ledger write
            t1 = pc()
            self.rsus[mode] = rsu
            self.rg4_ns[mode] = t1 - t0
            log(self.role, f"RG4  RSU mode={mode:<9} ID_rsu={short(rsu.ID_rsu)} registered with the RTA "
                           f"(mu_rsu.P == R_rsu + h_rsu.P_pub ok), on the ledger   {ms(t1 - t0)}")

    def hello_payload(self, rsu: RSU) -> bytes:
        return (enc_point(self.params.P_pub) + struct.pack(">HI", self.params.msg_len, self.delta_T_ms)
                + rsu.ID_rsu + enc_point(rsu.X_rsu) + enc_point(rsu.R_rsu) + struct.pack(">Q", now_ms()))

    def handle(self, conn: dict, mtype: int, payload: bytes) -> tuple[bytes, str | None]:
        if mtype == p.GAMMA:
            rsu = conn.get("rsu")
            if rsu is None:
                raise ValueError("GAMMA before HELLO")
            t0 = pc()
            verdict = rsu.unsigncrypt([payload])[0]
            t1 = pc()
            outcome = verdict.outcome.value
            self.counts[outcome] = self.counts.get(outcome, 0) + 1
            reason = REASONS.get(outcome, outcome.upper())
            if outcome == "invalid" and rsu.last_search is not None:
                s = rsu.last_search
                if s.batch_checks + s.individual_checks == 0:
                    reason += "; batch of one, so US4 isolates it without further checks"
                else:
                    reason += (f"; US4 isolated {len(s.invalid)} invalid ciphertext(s) "
                               f"({s.batch_checks} batch + {s.individual_checks} individual checks)")
            pid = short(verdict.PID) if verdict.PID else "-"
            return (struct.pack(">BQ", p.OUTCOMES.index(outcome), t1 - t0),
                    f"Un-Sign  gamma {len(payload)} B  PID={pid}  {reason}   {ms(t1 - t0)}")
        if mtype == p.HELLO:
            if len(payload) != 1 or payload[0] >= len(p.MODES):
                raise ValueError("bad HELLO")
            mode = p.MODES[payload[0]]
            rsu = conn["rsu"] = self.rsus[mode]
            return (self.hello_payload(rsu),
                    f"HELLO from {conn.get('peer', '?')}: mode={mode}, sent Sigma (P_pub, |m|), dT and "
                    f"(ID_rsu, X_rsu, R_rsu) of RSU {short(rsu.ID_rsu)}")
        raise ValueError(f"{p.TYPE_NAMES.get(mtype, mtype)} is not served on the RSU port "
                         f"(registration, revocation and tracing go to the RTA port)")


def main(argv=None) -> None:
    """The RTA and RSU services run together: see net/mac_servers.py."""
    from .mac_servers import main as servers_main
    servers_main(argv)


__all__ = ["RSUService", "DEFAULT_MSG_LEN", "main"]

if __name__ == "__main__":
    main()
