"""RTA service (runs on the laptop, port 5556 by default; started by ``net.mac_servers``).

At startup it runs IV-A Setup through ``rta.make_system``: s <-R Z_q^*, P_pub = s·P, and the emulated
physical protection of the msk (cancelable biometric -> FGen -> PUF -> FGen -> D_TA, ch_TA; s and T_TA
deleted, M3). Every later operation that needs s recovers it through the RG2 path (bio' -> FRep -> PUF ->
FRep -> H1 -> ch_TA check) inside ``psoosc.rta.RTA``.

Requests (see net/protocol.py):
    RG1     -> RG2: (R_v, mu_v) || t_rta
    PUBLISH -> IV-F Register of (PID, X_v, R_v) after the vehicle's RG3 check: leaf, block height, root
    REVOKE  -> IV-F Revoke of the vehicle that owns PID: one new block, index removed, vehicle revoked
    TRACE   -> IV-F Trace: RID = PID XOR H3(s·X_v)

t_rta is the RTA's processing time (decode + operation, ``time.perf_counter_ns``), returned so the
vehicle can split its round trip into RTA time and network time.
"""

from __future__ import annotations

import os
import struct
import time

from psoosc.ec import POINT_LEN
from psoosc.encoding import ID_LEN, DecodeError, RG1Request, dec_point
from psoosc.units import ms_unit

from . import protocol as p

pc = time.perf_counter_ns
_Q = struct.Struct(">Q")


def ms(ns: float) -> str:
    """Console format: ms, 4 decimals, at least 2 significant digits (README: Measurement methodology)."""
    return ms_unit(ns)


def short(b: bytes, n: int = 8) -> str:
    return b[:n].hex() + ".."


class RTAService:
    role = "RTA"

    def __init__(self, msg_len: int, log, ledger_path: str | os.PathLike = ":memory:",
                 index_path: str | os.PathLike = ":memory:") -> None:
        from psoosc.rta import make_system
        self.log = log
        t0 = pc()
        self.rta, self.registry, _ = make_system(msg_len=msg_len, ledger_path=ledger_path,
                                                 index_path=index_path)
        t1 = pc()
        self.params = self.rta.params
        self.setup_ns = t1 - t0
        self.counts: dict[str, int] = {}
        log(self.role, f"IV-A Setup: s <-R Zq*, P_pub = s.P; msk protected with the emulated biometric + PUF "
                       f"(FGen, PUF, FGen, D_TA, ch_TA); s and T_TA deleted          {ms(self.setup_ns)}")
        log(self.role, f"         kept only (P_pub, tau_TA, B_TA, ch_TA, D_TA); P_pub = {short(self._p_pub())}")
        log(self.role, f"Ledger (local SQLite, DSMT depth 32) ready, height {self.registry.height()}")

    def _p_pub(self) -> bytes:
        from psoosc.encoding import enc_point
        return enc_point(self.params.P_pub)

    def _count(self, key: str) -> None:
        self.counts[key] = self.counts.get(key, 0) + 1

    # ------------------------------------------------------------------ requests
    def handle(self, conn: dict, mtype: int, payload: bytes) -> tuple[bytes, str | None]:
        """Returns (reply payload, console line). The line is printed after the reply is sent."""
        if mtype == p.RG1:
            t0 = pc()
            req = RG1Request.from_bytes(payload)
            resp = self.rta.register_vehicle(req)
            t1 = pc()
            self._count("RG2")
            return (resp.to_bytes() + _Q.pack(t1 - t0),
                    f"RG2  PID={short(req.PID)}  msk recovered (bio' -> FRep -> PUF -> FRep, ch_TA ok), "
                    f"RID = PID xor H3(s.X_v) checked, (R_v, mu_v) issued   {ms(t1 - t0)}")
        if mtype == p.PUBLISH:
            t0 = pc()
            if len(payload) != ID_LEN + 2 * POINT_LEN:
                raise DecodeError("wrong PUBLISH length")
            PID = payload[:ID_LEN]
            X_v = dec_point(payload[ID_LEN:ID_LEN + POINT_LEN])
            R_v = dec_point(payload[ID_LEN + POINT_LEN:])
            receipt = self.rta.register_pseudonym(PID, X_v, R_v)
            t1 = pc()
            self._count("Register")
            leaf = receipt.leaves[0]
            return (struct.pack(">QQQ", leaf, receipt.height, t1 - t0) + receipt.root,
                    f"IV-F Register PID={short(PID)} -> DSMT leaf {leaf}, new root {short(receipt.root)}, "
                    f"block #{receipt.height} appended   {ms(t1 - t0)}")
        if mtype == p.REVOKE:
            t0 = pc()
            PID = self._pid(payload)
            receipt = self.rta.revoke(PID)
            t1 = pc()
            self._count("Revoke")
            if receipt is None:
                return (struct.pack(">QQ", 0, t1 - t0),
                        f"IV-F Revoke PID={short(PID)}: vehicle marked revoked (no pseudonym on the ledger)   "
                        f"{ms(t1 - t0)}")
            return (struct.pack(">QQ", receipt.height, t1 - t0) + receipt.root,
                    f"IV-F Revoke PID={short(PID)} -> {len(receipt.leaves)} leaf(s) set to H(\"0\"), new root "
                    f"{short(receipt.root)}, block #{receipt.height} appended, index removed, vehicle revoked   "
                    f"{ms(t1 - t0)}")
        if mtype == p.TRACE:
            t0 = pc()
            PID = self._pid(payload)
            RID = self.rta.trace(PID)
            t1 = pc()
            self._count("Trace")
            return (RID + _Q.pack(t1 - t0),
                    f"IV-F Trace PID={short(PID)} -> msk recovered (bio + PUF), RID = PID xor H3(s.X_v) = "
                    f"{RID.hex()}   {ms(t1 - t0)}")
        raise ValueError(f"{p.TYPE_NAMES.get(mtype, mtype)} is not served on the RTA port")

    @staticmethod
    def _pid(payload: bytes) -> bytes:
        if len(payload) != ID_LEN:
            raise DecodeError("PID must be 16 bytes")
        return payload


def main(argv=None) -> None:
    """The RTA and RSU services run together: see net/mac_servers.py."""
    from .mac_servers import main as servers_main
    servers_main(argv)


if __name__ == "__main__":
    main()
