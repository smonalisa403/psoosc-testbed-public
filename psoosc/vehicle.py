"""Vehicle (OBU): RG1, RG3, Off-SignCryption, On-SignCryption."""

from __future__ import annotations

import time
from collections import deque
from typing import Callable, Literal

from . import scheme
from .directory import PublicKeyDirectory
from .encoding import Ciphertext, PartialKeyResponse, RG1Request
from .rta import RegistrationError
from .scheme import OfflineToken, SystemParams

Mode = Literal["faithful", "optimized"]


def now_ms() -> int:
    return time.time_ns() // 1_000_000


class Vehicle:
    """``mode`` (D6):
    * "faithful":  Q_rsu recomputed on every offline call; (mu_v + x_v) on every online call.
    * "optimized": Q_rsu cached per RSU; (mu_v + x_v) cached; the offline token also carries
      compress(L_v) and H5(L_v) (D6b), so On-SignCryption skips both; the encodings of
      PID, X_v, R_v are cached after registration (D6c).
    Ciphertexts are identical in format and semantics in both modes.
    """

    def __init__(self, RID: bytes, params: SystemParams, directory: PublicKeyDirectory,
                 mode: Mode = "faithful", clock: Callable[[], int] = now_ms) -> None:
        if mode not in ("faithful", "optimized"):
            raise ValueError(mode)
        self.RID, self.params, self.directory, self.mode, self.clock = RID, params, directory, mode, clock
        self.x_v: int | None = None
        self.X_v = self.PID = self.R_v = None
        self.mu_v: int | None = None
        self._sk_sum: int | None = None
        self._id_block: bytes | None = None  # D6c: cat(PID, X_v, R_v), optimized mode only
        self._Q_cache: dict[bytes, object] = {}
        self._pool: dict[bytes, deque[OfflineToken]] = {}

    # -------------------------------------------------------------- registration
    def make_request(self) -> RG1Request:
        """RG1."""
        self.x_v, self.X_v, self.PID = scheme.rg1_vehicle(self.RID, self.params.P_pub)
        return RG1Request(PID=self.PID, X_v=self.X_v)

    def finish_registration(self, resp: PartialKeyResponse) -> None:
        """RG3: check mu_v·P == R_v + h_v·P_pub, then publish (PID, X_v, R_v) to the ledger."""
        if not scheme.verify_partial_key(resp.mu, resp.R, self.PID, self.X_v, self.params.P_pub):
            raise RegistrationError("RG3 check failed")
        self.mu_v, self.R_v = resp.mu, resp.R
        if self.mode == "optimized":
            self._sk_sum = (self.mu_v + self.x_v) % scheme.ec.q
            self._id_block = scheme.identity_block(self.PID, self.X_v, self.R_v)
        self.directory.publish_vehicle(self.PID, self.X_v, self.R_v)

    # ---------------------------------------------------------------- signcrypt
    def _Q_rsu(self, ID_rsu: bytes):
        if self.mode == "optimized" and ID_rsu in self._Q_cache:
            return self._Q_cache[ID_rsu]
        e = self.directory.lookup_rsu(ID_rsu)
        Q = scheme.rsu_composite_key(e.X, e.R, ID_rsu, self.params.P_pub)
        if self.mode == "optimized":
            self._Q_cache[ID_rsu] = Q
        return Q

    def offline(self, ID_rsu: bytes) -> OfflineToken:
        """Off-SignCryption for the given RSU (+ D6b precomputation in optimized mode)."""
        token = scheme.off_signcrypt(self._Q_rsu(ID_rsu))
        if self.mode == "optimized":
            token = scheme.precompute_online_inputs(token, self.params.msg_len)
        return token

    def online(self, m: bytes, token: OfflineToken, Ts: int | None = None) -> Ciphertext:
        """On-SignCryption with a fresh offline token."""
        if len(m) != self.params.msg_len:
            raise ValueError(f"message must be {self.params.msg_len} bytes")
        sk_sum = self._sk_sum if self.mode == "optimized" else (self.mu_v + self.x_v) % scheme.ec.q
        return scheme.on_signcrypt(m, token, self.PID, self.X_v, self.R_v, sk_sum,
                                   self.clock() if Ts is None else Ts, id_block=self._id_block)

    def precompute(self, ID_rsu: bytes, count: int) -> None:
        """Fill the offline-token pool for an RSU."""
        pool = self._pool.setdefault(ID_rsu, deque())
        for _ in range(count):
            pool.append(self.offline(ID_rsu))

    def pool_size(self, ID_rsu: bytes) -> int:
        return len(self._pool.get(ID_rsu, ()))

    def signcrypt(self, m: bytes, ID_rsu: bytes, Ts: int | None = None) -> Ciphertext:
        """Use a pooled offline token (each used once) or compute one on demand."""
        pool = self._pool.get(ID_rsu)
        token = pool.popleft() if pool else self.offline(ID_rsu)
        return self.online(m, token, Ts)
