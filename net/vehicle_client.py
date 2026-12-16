"""Vehicle client (runs on the Raspberry Pi as the OBU).

Wraps the unchanged ``psoosc.vehicle.Vehicle`` with two TCP connections to the laptop:
the RSU port (HELLO, GAMMA) and the RTA port (RG1/RG2, IV-F Register, Revoke, Trace).

    connect()   HELLO: Σ (P_pub, |m|), ΔT and the RSU's public key; clock-offset check
    register()  RG1 on the Pi -> RG2 on the RTA (over TCP) -> RG3 on the Pi -> IV-F Register (PUBLISH);
                per-phase times in ``last_registration``
    fill_pool() Off-SignCryption tokens for this RSU (Vehicle.precompute)
    send()      one ciphertext -> (verdict, t_rsu in ns)
    revoke()    ask the RTA to revoke the vehicle that owns PID (scenario / revocation benchmark)
    trace()     ask the RTA to trace PID -> RID

The Pi keeps no copy of the ledger: ``RemoteDirectory`` serves the RSU entry received in HELLO
and forwards the vehicle's RG3 publish to the RTA.

Smoke test: python -m net.vehicle_client --server 127.0.0.1 [--mode optimized] [--count 10]
"""

from __future__ import annotations

import argparse
import json
import secrets
import socket
import struct
import time

from psoosc import scheme
from psoosc.directory import PublicKeyDirectory, PublicKeyEntry
from psoosc.ec import POINT_LEN
from psoosc.encoding import ID_LEN, PartialKeyResponse, dec_point, enc_point
from psoosc.rta import RegistrationError
from psoosc.scheme import SystemParams
from psoosc.units import ms_signed, ms_unit
from psoosc.vehicle import Vehicle, now_ms

from . import protocol as p

_HELLO = struct.Struct(f">{POINT_LEN}sHI{ID_LEN}s{POINT_LEN}s{POINT_LEN}sQ")
_RTA_TYPES = frozenset({p.RG1, p.PUBLISH, p.REVOKE, p.TRACE})
pc = time.perf_counter_ns


class ServerError(Exception):
    """The server answered with an ERROR frame."""


class ClockOffsetError(RuntimeError):
    pass


class RemoteDirectory(PublicKeyDirectory):
    """The vehicle's view of the ledger in the testbed: the RSU entry from HELLO, and a publish
    that goes to the RTA over TCP. The vehicle never looks up other vehicles."""

    def __init__(self, client: "VehicleClient") -> None:
        self.client = client
        self.rsu_entry: PublicKeyEntry | None = None
        self.last_publish: dict | None = None

    def publish_vehicle(self, PID, X_v, R_v):
        """IV-F Register on the RTA. Records the round trip, the RTA time, the leaf, block and root."""
        t0 = pc()
        reply = self.client.request(p.PUBLISH, PID + enc_point(X_v) + enc_point(R_v))
        t1 = pc()
        leaf, height, t_rta = struct.unpack(">QQQ", reply[:24])
        self.last_publish = {"rtt_ns": t1 - t0, "rta_ns": t_rta, "leaf": leaf, "height": height,
                             "root": reply[24:]}

    def lookup_rsu(self, ID_rsu):
        if self.rsu_entry is None or self.rsu_entry.ID != ID_rsu:
            raise KeyError(ID_rsu)
        return self.rsu_entry

    def publish_rsu(self, ID_rsu, X_rsu, R_rsu):
        raise NotImplementedError

    def vehicle_status(self, PID):
        raise NotImplementedError

    def lookup_vehicle(self, PID):
        raise NotImplementedError

    def revoke(self, PID):
        raise NotImplementedError


class VehicleClient:
    def __init__(self, host: str, port: int = p.DEFAULT_PORT, mode: str = "optimized",
                 timeout_s: float = 10.0, rta_port: int = p.DEFAULT_RTA_PORT) -> None:
        if mode not in p.MODES:
            raise ValueError(mode)
        self.host, self.port, self.mode, self.timeout_s = host, port, mode, timeout_s
        self.rta_port = rta_port
        self.sock: socket.socket | None = None       # RSU connection
        self.rta_sock: socket.socket | None = None   # RTA connection
        self.last_registration: dict | None = None
        self.directory = RemoteDirectory(self)
        self.params: SystemParams | None = None
        self.vehicle: Vehicle | None = None
        self.ID_rsu: bytes | None = None
        self.delta_T_ms: int | None = None
        self.clock_offset_ms: float | None = None  # server clock - vehicle clock (midpoint estimate)
        self.hello_rtt_ms: float | None = None
        self.reconnects = 0                          # reconnect() calls that succeeded (after timeouts)

    # ------------------------------------------------------------ transport
    def _rta(self) -> socket.socket:
        if self.rta_sock is None:
            self.rta_sock = socket.create_connection((self.host, self.rta_port), timeout=self.timeout_s)
            p.tune(self.rta_sock)
        return self.rta_sock

    def request(self, mtype: int, payload: bytes = b"", *, to: str | None = None) -> bytes:
        """One request/reply. RG1, PUBLISH, REVOKE and TRACE go to the RTA port, everything else to
        the RSU port, unless ``to`` ("rsu" or "rta") says otherwise."""
        if to is None:
            to = "rta" if mtype in _RTA_TYPES else "rsu"
        sock = self._rta() if to == "rta" else self.sock
        p.send_msg(sock, mtype, payload)
        rtype, reply = p.recv_msg(sock)
        if rtype == p.ERROR:
            raise ServerError(reply.decode(errors="replace"))
        if rtype != p.OK:
            raise p.ProtocolError(f"unexpected reply type {rtype}")
        return reply

    def connect(self, max_offset_ms: float | None = None) -> None:
        """HELLO. Aborts if |clock offset| > max_offset_ms (default ΔT/4): the RSU's freshness check
        compares the vehicle's Ts with the server's clock."""
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout_s)
        p.tune(self.sock)
        self._rta()  # open the RTA connection now, so no TCP handshake falls inside a timed RG2
        t0 = now_ms()
        reply = self.request(p.HELLO, bytes([p.MODES.index(self.mode)]))
        t1 = now_ms()
        P_pub, msg_len, dT, ID_rsu, X_rsu, R_rsu, server_ms = _HELLO.unpack(reply)
        self.params = SystemParams(P_pub=dec_point(P_pub), msg_len=msg_len)
        self.delta_T_ms, self.ID_rsu = dT, ID_rsu
        X, R = dec_point(X_rsu), dec_point(R_rsu)
        self.directory.rsu_entry = PublicKeyEntry(ID_rsu, X, R, scheme.h_of(R, ID_rsu, X))  # D1
        self.hello_rtt_ms = t1 - t0
        self.clock_offset_ms = server_ms - (t0 + t1) / 2
        limit = dT / 4 if max_offset_ms is None else max_offset_ms
        if abs(self.clock_offset_ms) > limit:
            raise ClockOffsetError(f"clock offset to the server is {ms_signed(self.clock_offset_ms)} ms "
                                   f"(limit {limit:.0f} ms); set the Pi's clock from the laptop first: "
                                   f"sudo .venv/bin/python -m scripts.clock_sync --server {self.host}")

    def reconnect(self, attempts: int = 3) -> None:
        """After a reply timed out: drop both connections, so that the late reply can never be read as the
        answer to the next request, and connect again (HELLO, clock-offset check). The vehicle, its keys and
        its offline pool are kept. Raises ConnectionError if the server cannot be reached again."""
        last: Exception | None = None
        for _ in range(attempts):
            self.close()
            try:
                self.connect()
                self.reconnects += 1
                return
            except (OSError, p.ProtocolError) as exc:   # TimeoutError and ConnectionError are OSErrors
                last = exc
        raise ConnectionError(f"could not reconnect to {self.host} after {attempts} attempts: {last!r}")

    def close(self) -> None:
        for name in ("sock", "rta_sock"):
            sock = getattr(self, name)
            if sock is not None:
                sock.close()
                setattr(self, name, None)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------ scheme
    def rg2(self, req_bytes: bytes) -> tuple[PartialKeyResponse, int]:
        """Send RG1's (PID, X_v) to the RTA; returns ((R_v, mu_v), t_rta in ns)."""
        reply = self.request(p.RG1, req_bytes)
        return PartialKeyResponse.from_bytes(reply[:-p.T_LEN]), int.from_bytes(reply[-p.T_LEN:], "big")

    def register(self, RID: bytes | None = None) -> Vehicle:
        """RG1 (Pi) -> RG2 (RTA, over TCP) -> RG3 check (Pi) -> IV-F Register (PUBLISH).

        ``last_registration`` (ns, vehicle clock): RG1; RG2_RTT (encode, send, RTA, reply, decode) and
        RG2_RTA (the RTA's own time); RG3 (the check and key set-up, without the publish); Publish_RTT and
        Publish_RTA; Total_RG1-RG3 = RG1 + RG2_RTT + RG3; Total_with_ledger = everything, t3 - t0."""
        v = Vehicle(RID or secrets.token_bytes(ID_LEN), self.params, self.directory, mode=self.mode)
        t0 = pc()
        req = v.make_request()                                        # RG1
        t1 = pc()
        resp, t_rta = self.rg2(req.to_bytes())                        # RG2 (over TCP)
        t2 = pc()
        v.finish_registration(resp)                                   # RG3 + publish
        t3 = pc()
        pub = self.directory.last_publish
        rg3 = (t3 - t2) - pub["rtt_ns"]
        self.last_registration = {
            "RG1": t1 - t0, "RG2_RTT": t2 - t1, "RG2_RTA": t_rta, "RG2_net": (t2 - t1) - t_rta,
            "RG3": rg3, "Publish_RTT": pub["rtt_ns"], "Publish_RTA": pub["rta_ns"],
            "Total_RG1-RG3": (t1 - t0) + (t2 - t1) + rg3, "Total_with_ledger": t3 - t0,
            "leaf": pub["leaf"], "height": pub["height"], "root": pub["root"],
            "rg1_bytes": len(req.to_bytes()), "rg2_bytes": len(resp.to_bytes()),
        }
        self.vehicle = v
        return v

    def revoke(self, PID: bytes) -> dict:
        """Ask the RTA to revoke the vehicle that owns PID. Returns rtt_ns, rta_ns, height, root."""
        t0 = pc()
        reply = self.request(p.REVOKE, PID)
        t1 = pc()
        height, t_rta = struct.unpack(">QQ", reply[:16])
        return {"rtt_ns": t1 - t0, "rta_ns": t_rta, "height": height, "root": reply[16:]}

    def trace(self, PID: bytes) -> tuple[bytes, int, int]:
        """Ask the RTA to trace PID. Returns (RID, rta_ns, rtt_ns)."""
        t0 = pc()
        reply = self.request(p.TRACE, PID)
        t1 = pc()
        return reply[:ID_LEN], int.from_bytes(reply[ID_LEN:], "big"), t1 - t0

    def server_time_ns(self, to: str = "rsu") -> tuple[int, int, int]:
        """TIME: returns (local unix ns before, server unix ns, local unix ns after)."""
        a = time.time_ns()
        reply = self.request(p.TIME, to=to)
        b = time.time_ns()
        return a, int.from_bytes(reply, "big"), b

    def fill_pool(self, n: int) -> None:
        """Off-SignCryption: add n offline tokens for this RSU to the vehicle's pool."""
        self.vehicle.precompute(self.ID_rsu, n)

    def pool_size(self) -> int:
        return self.vehicle.pool_size(self.ID_rsu)

    def send(self, ct_bytes: bytes) -> tuple[str, int]:
        """Send one ciphertext; returns (verdict, t_rsu_ns)."""
        reply = self.request(p.GAMMA, ct_bytes)
        code, t_rsu = struct.unpack(">BQ", reply)
        return p.OUTCOMES[code], t_rsu

    def status(self) -> dict:
        return json.loads(self.request(p.STATUS))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="PS-OOSC vehicle client (Raspberry Pi side): smoke test")
    ap.add_argument("--server", required=True, help="RSU server address, e.g. 192.168.1.10 or 127.0.0.1")
    ap.add_argument("--port", type=int, default=p.DEFAULT_PORT, help="RSU port")
    ap.add_argument("--rta-port", type=int, default=p.DEFAULT_RTA_PORT)
    ap.add_argument("--mode", choices=p.MODES, default="optimized")
    ap.add_argument("--count", type=int, default=10, help="messages to send")
    a = ap.parse_args(argv)
    with VehicleClient(a.server, a.port, a.mode, rta_port=a.rta_port) as c:
        c.connect()
        print(f"connected to {a.server}:{a.port} mode={a.mode} ID_rsu={c.ID_rsu.hex()} "
              f"clock offset {ms_signed(c.clock_offset_ms)} ms")
        try:
            v = c.register()
        except (ServerError, RegistrationError) as exc:
            raise SystemExit(f"registration failed: {exc}")
        print(f"registered: PID={v.PID.hex()} (RG1-RG3 passed, pseudonym on the ledger)")
        c.fill_pool(a.count)
        print(f"offline pool: {c.pool_size()} tokens")
        accepted = 0
        for i in range(a.count):
            m = secrets.token_bytes(c.params.msg_len)
            ct = v.signcrypt(m, c.ID_rsu)
            verdict, t_rsu = c.send(ct.to_bytes())
            accepted += verdict == "accept"
            print(f"  message {i + 1}: {len(ct.to_bytes())} B -> {verdict.upper()} "
                  f"(RSU decode + Un-Sign {ms_unit(t_rsu)})")
        print(f"{accepted}/{a.count} accepted")


if __name__ == "__main__":
    main()
