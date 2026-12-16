"""Road-side unit (RSU): RG4 (RSU side) and Un-SignCryption (US1-US4) with D8 replay checks."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Literal, Sequence

from . import ec, scheme
from .directory import PublicKeyDirectory, Status
from .encoding import Ciphertext, DecodeError, PartialKeyResponse, RG4Request
from .rta import RegistrationError
from .scheme import SystemParams, US4Variant
from .vehicle import now_ms

Mode = Literal["faithful", "optimized"]
DEFAULT_DELTA_T_MS = 2000


class Outcome(Enum):
    ACCEPT = "accept"
    MALFORMED = "malformed"
    STALE = "stale"            # |now - Ts| > ΔT
    REPLAY = "replay"          # (PID, Ts, beta) already accepted within ΔT
    UNKNOWN_PID = "unknown_pid"
    REVOKED = "revoked"
    INVALID = "invalid"        # failed US3 and isolated by US4 / individual verification


@dataclass(frozen=True)
class Verdict:
    outcome: Outcome
    m: bytes | None = None
    PID: bytes | None = None

    @property
    def accepted(self) -> bool:
        return self.outcome is Outcome.ACCEPT


class RSU:
    """``mode`` (D6):
    * "faithful":  (mu_rsu + x_rsu)^{-1} is computed once per Un-SignCryption call.
    * "optimized": it is cached after registration.
    ``us4_variant``: "literal" (default) or "shortcut" (see scheme.locate_invalid).
    """

    def __init__(self, ID_rsu: bytes, params: SystemParams, directory: PublicKeyDirectory,
                 mode: Mode = "faithful", clock: Callable[[], int] = now_ms,
                 delta_T_ms: int = DEFAULT_DELTA_T_MS, us4_variant: US4Variant = "literal") -> None:
        if mode not in ("faithful", "optimized"):
            raise ValueError(mode)
        self.ID_rsu, self.params, self.directory = ID_rsu, params, directory
        self.mode, self.clock, self.delta_T_ms, self.us4_variant = mode, clock, delta_T_ms, us4_variant
        self.x_rsu: int | None = None
        self.X_rsu = self.R_rsu = None
        self.mu_rsu: int | None = None
        self._inv_cache: int | None = None
        self._replay: dict[tuple[bytes, int, int], int] = {}  # (PID, Ts, beta) -> Ts
        self.last_search: scheme.SearchResult | None = None

    # -------------------------------------------------------------- registration
    def make_request(self) -> RG4Request:
        """RG4: x_rsu <-R Z_q^*, X_rsu = x_rsu·P; send (X_rsu, ID_rsu)."""
        self.x_rsu = ec.rand_scalar()
        self.X_rsu = ec.mul_G(self.x_rsu)
        return RG4Request(X_rsu=self.X_rsu, ID_rsu=self.ID_rsu)

    def finish_registration(self, resp: PartialKeyResponse) -> None:
        """RG4: check mu_rsu·P == R_rsu + h_rsu·P_pub, then publish (ID_rsu, X_rsu, R_rsu)."""
        if not scheme.verify_partial_key(resp.mu, resp.R, self.ID_rsu, self.X_rsu, self.params.P_pub):
            raise RegistrationError("RG4 check failed")
        self.mu_rsu, self.R_rsu = resp.mu, resp.R
        if self.mode == "optimized":
            self._inv_cache = scheme.rsu_key_inverse(self.mu_rsu, self.x_rsu)
        self.directory.publish_rsu(self.ID_rsu, self.X_rsu, self.R_rsu)

    # -------------------------------------------------------- un-signcryption
    def _inv_rsu(self) -> int:
        if self.mode == "optimized":
            return self._inv_cache
        return scheme.rsu_key_inverse(self.mu_rsu, self.x_rsu)

    def _prune_replay(self, now: int) -> None:
        stale = [k for k, ts in self._replay.items() if now - ts > self.delta_T_ms]
        for k in stale:
            del self._replay[k]

    def _admit(self, raw: Sequence[bytes | Ciphertext]):
        """Pre-checks before US1: decode, freshness, replay (D8), ledger lookup.

        Returns (verdicts with None for survivors, list of (index, ct, entry)).
        """
        now = self.clock()
        self._prune_replay(now)
        verdicts: list[Verdict | None] = [None] * len(raw)
        survivors = []
        seen: set[tuple[bytes, int, int]] = set()
        for i, item in enumerate(raw):
            try:
                ct = item if isinstance(item, Ciphertext) else Ciphertext.from_bytes(item, self.params.msg_len)
                if len(ct.delta) != self.params.msg_len:
                    raise DecodeError("wrong |delta|")
            except (DecodeError, ValueError):
                verdicts[i] = Verdict(Outcome.MALFORMED)
                continue
            if abs(now - ct.Ts) > self.delta_T_ms:
                verdicts[i] = Verdict(Outcome.STALE, PID=ct.PID)
                continue
            key = (ct.PID, ct.Ts, ct.beta)
            if key in self._replay or key in seen:
                verdicts[i] = Verdict(Outcome.REPLAY, PID=ct.PID)
                continue
            seen.add(key)
            status, entry = self.directory.resolve(ct.PID)  # ledger lookup (proof-checked, cached)
            if status is Status.UNKNOWN:
                verdicts[i] = Verdict(Outcome.UNKNOWN_PID, PID=ct.PID)
                continue
            if status is Status.REVOKED:
                verdicts[i] = Verdict(Outcome.REVOKED, PID=ct.PID)
                continue
            survivors.append((i, ct, entry))
        return verdicts, survivors

    def _prepare(self, survivors):
        inv_rsu = self._inv_rsu()
        msgs, items = [], []
        for _, ct, e in survivors:
            m, it = scheme.prepare(ct, e.X, e.R, e.h, inv_rsu)  # US1 + US2
            msgs.append(m)
            items.append(it)
        return msgs, items

    def _finish(self, verdicts, survivors, msgs, bad: set[int]) -> list[Verdict]:
        for k, (i, ct, _) in enumerate(survivors):
            if k in bad:
                verdicts[i] = Verdict(Outcome.INVALID, PID=ct.PID)
            else:
                verdicts[i] = Verdict(Outcome.ACCEPT, m=msgs[k], PID=ct.PID)
                self._replay[(ct.PID, ct.Ts, ct.beta)] = ct.Ts
        return verdicts

    def unsigncrypt(self, cts: Sequence[bytes | Ciphertext]) -> list[Verdict]:
        """Un-SignCryption of a batch: pre-checks, US1-US2, US3 batch check, US4 on failure."""
        verdicts, survivors = self._admit(cts)
        self.last_search = None
        if not survivors:
            return verdicts
        msgs, items = self._prepare(survivors)
        bad: set[int] = set()
        if not scheme.batch_check(items, self.params.P_pub):                      # US3
            self.last_search = scheme.locate_invalid(items, self.params.P_pub,   # US4
                                                     self.us4_variant)
            bad = set(self.last_search.invalid)
        return self._finish(verdicts, survivors, msgs, bad)

    def unsigncrypt_individual(self, cts: Sequence[bytes | Ciphertext]) -> list[Verdict]:
        """Baseline (D7): same pre-checks, then individual verification of every ciphertext."""
        verdicts, survivors = self._admit(cts)
        if not survivors:
            return verdicts
        msgs, items = self._prepare(survivors)
        bad = {k for k, it in enumerate(items) if not scheme.individual_check(it, self.params.P_pub)}
        return self._finish(verdicts, survivors, msgs, bad)
