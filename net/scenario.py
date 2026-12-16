"""Full-scheme scenario on the vehicle (Pi), printed phase by phase for the paper's console figures.

    python -m net.scenario --server <MAC_IP> [--mode optimized] [--messages 10] [--log FILE]
    python -m net.scenario --server <MAC_IP> --demo [--log FILE]     (evidence mode, net/demo.py)

Start the laptop servers first (scripts/mac_start_servers.sh); the laptop prints its side of every step.

    1. HELLO: Σ and the RSU's public key, clock offset
    2. Registration: RG1 (Pi) -> RG2 (RTA, Wi-Fi) -> RG3 (Pi) -> IV-F Register (new ledger block)
    3. Off-SignCryption: pool of offline tokens for this RSU
    4. On-SignCryption -> RSU Un-SignCryption: ``--messages`` messages, each must be ACCEPTED
    5. Tampered ciphertext (one bit of delta flipped)       -> must be REJECTED (invalid; US3 fails, US4 isolates it)
    6. Replay of the last accepted ciphertext               -> must be REJECTED (replay)
    7. The RTA revokes the vehicle (new ledger block)
    8. Next message                                          -> must be REJECTED (revoked)
    9. The RTA traces the PID; the recovered RID must equal this vehicle's RID

Times are in ms (4 decimals), measured with time.perf_counter_ns on the Pi; "RTA"/"RSU" times are the
servers' own processing times returned in their replies. Exit status 0 only if every step behaved as expected.
"""

from __future__ import annotations

import argparse
import platform
import secrets
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from psoosc.encoding import ID_LEN, Ciphertext
from psoosc.units import ms_signed, ms_value

from . import protocol as p
from .vehicle_client import ClockOffsetError, VehicleClient

pc = time.perf_counter_ns
W = 100


def ms(ns: float) -> str:
    return f"{ns / 1e6:.4f} ms"


class Console:
    def __init__(self, log: Path | None) -> None:
        self.f = None
        if log is not None:
            log.parent.mkdir(parents=True, exist_ok=True)
            self.f = log.open("w")

    def __call__(self, text: str = "") -> None:
        print(text, flush=True)
        if self.f:
            self.f.write(text + "\n")
            self.f.flush()

    def step(self, label: str, text: str, t: str = "") -> None:
        line = f"[OBU] {label:<9} {text}"
        self(f"{line:<{W - 14}} {t:>13}" if t else line)

    def phase(self, title: str) -> None:
        self(f"--- {title} " + "-" * max(3, W - 5 - len(title)))


def run(a) -> int:
    out = Console(a.log)
    failures: list[str] = []

    def expect(cond: bool, what: str) -> str:
        if not cond:
            failures.append(what)
        return "OK" if cond else "UNEXPECTED"

    out("=" * W)
    out(f" PS-OOSC testbed - vehicle OBU ({platform.machine()}, Python {platform.python_version()})"
        f"   {datetime.now().astimezone().isoformat(timespec='seconds')}")
    out(f" laptop {a.server}: RSU port {a.port}, RTA port {a.rta_port}   D6 mode: {a.mode}")
    out("=" * W)
    RID = secrets.token_bytes(ID_LEN)
    with VehicleClient(a.server, a.port, a.mode, rta_port=a.rta_port) as c:
        try:
            c.connect()
        except ClockOffsetError as exc:
            out(f"[OBU] ABORT: {exc}")
            return 3
        out.step("HELLO", f"Sigma received: P-256, P_pub, |m| = {c.params.msg_len} B, dT = {c.delta_T_ms} ms; "
                          f"RSU ID_rsu = {c.ID_rsu[:8].hex()}..")
        out.step("clock", f"offset laptop - Pi = {ms_signed(c.clock_offset_ms)} ms (HELLO round trip {ms_value(c.hello_rtt_ms)} ms)")

        # ---------------------------------------------------------------- registration
        out.phase("IV-B Registration")
        v = c.register(RID)
        r = c.last_registration
        out.step("RG1", f"x_v <-R Zq*, X_v = x_v.P, PID = RID xor H3(x_v.P_pub); PID = {v.PID.hex()}", ms(r["RG1"]))
        out.step("RG2", f"(PID, X_v) {r['rg1_bytes']} B -> RTA -> (R_v, mu_v) {r['rg2_bytes']} B; "
                        f"round trip (RTA {ms(r['RG2_RTA'])})", ms(r["RG2_RTT"]))
        out.step("RG3", "mu_v.P == R_v + h_v.P_pub holds; sk = (x_v, mu_v), pk = (R_v, X_v)", ms(r["RG3"]))
        out.step("IV-F", f"pseudonym registered: DSMT leaf {r['leaf']}, block #{r['height']}, root "
                         f"{r['root'][:8].hex()}.. (RTA {ms(r['Publish_RTA'])})", ms(r["Publish_RTT"]))
        out.step("total", "registration RG1-RG3 (without the ledger write)", ms(r["Total_RG1-RG3"]))

        # ---------------------------------------------------------------- offline
        out.phase("IV-C Off-SignCryption (before the messages exist)")
        n_tokens = a.messages + 2
        t0 = pc()
        c.fill_pool(n_tokens)
        t1 = pc()
        out.step("Off-Sign", f"{n_tokens} tokens (M_v, L_v, l_v) for RSU {c.ID_rsu[:8].hex()}..; per token",
                 ms((t1 - t0) / n_tokens))

        # ---------------------------------------------------------------- online
        out.phase("IV-D On-SignCryption -> IV-E Un-SignCryption at the RSU")
        L = c.params.msg_len

        def send(ct: Ciphertext) -> tuple[str, int, int]:
            raw = ct.to_bytes()
            t0 = pc()
            verdict, t_rsu = c.send(raw)
            return verdict, t_rsu, pc() - t0

        last = None
        accepted = 0
        for i in range(1, a.messages + 1):
            m = secrets.token_bytes(L)
            t0 = pc()
            ct = v.signcrypt(m, c.ID_rsu)
            t1 = pc()
            verdict, t_rsu, rtt = send(ct)
            accepted += verdict == "accept"
            out.step(f"msg {i:>2}", f"On-Sign {ms(t1 - t0)} | gamma {len(ct.to_bytes())} B | RSU {ms(t_rsu)} | "
                                    f"-> {verdict.upper():<7} {expect(verdict == 'accept', f'message {i} accepted')}",
                     ms(t1 - t0 + rtt))
            last = ct
        out.step("result", f"{accepted}/{a.messages} messages accepted")

        # ---------------------------------------------------------------- attacks
        out.phase("Attack 1: tampered ciphertext (one bit of delta flipped in transit)")
        ct = v.signcrypt(secrets.token_bytes(L), c.ID_rsu)
        bad = replace(ct, delta=bytes([ct.delta[0] ^ 0x01]) + ct.delta[1:])
        verdict, t_rsu, rtt = send(bad)
        out.step("tamper", f"RSU: {verdict.upper()} (US3 fails, US4 isolates it) RSU {ms(t_rsu)} "
                           f"{expect(verdict == 'invalid', 'tampered message rejected as invalid')}", ms(rtt))

        out.phase("Attack 2: replay of the last accepted ciphertext (within dT)")
        verdict, t_rsu, rtt = send(last)
        out.step("replay", f"RSU: {verdict.upper()} ((PID, Ts, beta) already seen, D8) RSU {ms(t_rsu)} "
                           f"{expect(verdict == 'replay', 'replayed message rejected')}", ms(rtt))

        # ---------------------------------------------------------------- revocation
        out.phase("IV-F Revocation by the RTA")
        rv = c.revoke(v.PID)
        out.step("revoke", f"RTA revoked PID {v.PID[:8].hex()}..: leaves -> H(\"0\"), new block #{rv['height']}, "
                           f"root {rv['root'][:8].hex()}.. (RTA {ms(rv['rta_ns'])})", ms(rv["rtt_ns"]))
        ct = v.signcrypt(secrets.token_bytes(L), c.ID_rsu)
        verdict, t_rsu, rtt = send(ct)
        out.step("msg", f"next message after revocation: RSU: {verdict.upper()} RSU {ms(t_rsu)} "
                        f"{expect(verdict == 'revoked', 'message after revocation rejected')}", ms(rtt))

        # ---------------------------------------------------------------- trace
        out.phase("IV-F Trace (conditional anonymity) by the RTA")
        got, t_rta, rtt = c.trace(v.PID)
        out.step("trace", f"RTA: RID = PID xor H3(s.X_v) = {got.hex()} (RTA {ms(t_rta)})", ms(rtt))
        out.step("check", f"this vehicle's RID          = {RID.hex()}  "
                          f"{'MATCH' if got == RID else 'MISMATCH'} {expect(got == RID, 'traced RID matches')}")

    out("=" * W)
    if failures:
        out(f" SCENARIO FAILED: {failures}")
    else:
        out(f" SCENARIO PASSED: {a.messages} accepted, tampered rejected, replay rejected, revoked vehicle "
            f"rejected, identity traced")
    out("=" * W)
    return 1 if failures else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PS-OOSC full-scheme scenario (vehicle side, console figure)")
    ap.add_argument("--server", required=True, help="laptop address (127.0.0.1 for localhost)")
    ap.add_argument("--port", type=int, default=p.DEFAULT_PORT, help="RSU port")
    ap.add_argument("--rta-port", type=int, default=p.DEFAULT_RTA_PORT)
    ap.add_argument("--mode", choices=p.MODES, default="optimized")
    ap.add_argument("--messages", type=int, default=10)
    ap.add_argument("--log", type=Path, default=None, help="also write the console output here")
    ap.add_argument("--demo", action="store_true",
                    help="evidence mode for the paper figures (net/demo.py): one vehicle session, one short "
                         "timestamped line per step, B-FAIL style; start the laptop with --demo too")
    a = ap.parse_args(argv)
    if a.demo:
        from .demo import run_vehicle
        return run_vehicle(a, Console(a.log))
    return run(a)


if __name__ == "__main__":
    sys.exit(main())
