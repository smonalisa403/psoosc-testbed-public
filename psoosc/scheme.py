"""PS-OOSC algorithms, paper Section IV, one function per equation.

Stateless: entity state (keys, caches, registries) lives in rta.py / rsu.py / vehicle.py.
Notation follows the paper. Corrections D1, D3, D7 (supervisor-approved) are applied.

The master secret ``s`` is only ever a function argument or local variable; it is
never stored on an object. (Python cannot securely erase ints — see DEVIATIONS.md.)
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal, Sequence

from . import ec
from .ec import Point
from .encoding import (DEFAULT_MSG_LEN, ID_LEN, Ciphertext, cat, enc_point,
                       enc_scalar, enc_ts, xor)
from .hashes import H1, H2, H3, H4, H5, H5_enc, H6
from .msk import MskRecord, MskTamperedError, PhysicalKeySource


@dataclass(frozen=True)
class SystemParams:
    """Sigma = (q, G, P, P_pub, H1..H6). q, G, P are fixed by ec.py (P-256); hashes by hashes.py."""

    P_pub: Point
    msg_len: int = DEFAULT_MSG_LEN


# =============================================================== A. Setup (RTA)

def protect_msk(s: int, P_pub: Point, source: PhysicalKeySource) -> MskRecord:
    """IV-A d) (corrected, D3).

    (T_TA, tau_TA) = FGen(bio_TA); R_TA = PUF(T_TA); (A_TA, B_TA) = FGen(R_TA);
    D_TA = H1(A_TA || B_TA || T_TA || P_pub) XOR s;  ch_TA = H2(s || D_TA).
    Keeps only (P_pub, tau_TA, B_TA, ch_TA, D_TA).
    """
    e = source.enroll()
    s_bytes = enc_scalar(s)
    D_TA = xor(H1(cat(e.A_TA, e.B_TA, e.T_TA, enc_point(P_pub))), s_bytes)
    ch_TA = H2(cat(s_bytes, D_TA))
    return MskRecord(P_pub=P_pub, tau_TA=e.tau_TA, B_TA=e.B_TA, ch_TA=ch_TA, D_TA=D_TA)


def setup(source: PhysicalKeySource, msg_len: int = DEFAULT_MSG_LEN) -> tuple[SystemParams, MskRecord]:
    """IV-A a)-e): s <-R Z_q^*, P_pub = s·P, protect s, delete s, publish Sigma."""
    s = ec.rand_scalar()
    P_pub = ec.mul_G(s)
    record = protect_msk(s, P_pub, source)
    del s
    return SystemParams(P_pub=P_pub, msg_len=msg_len), record


def recover_msk(record: MskRecord, source: PhysicalKeySource) -> int:
    """RG2, first part (corrected, D3).

    T_TA = FRep(bio'_TA, tau_TA); R'_TA = PUF(T_TA); A_TA = FRep(R'_TA, B_TA);
    s' = H1(A_TA || B_TA || T_TA || P_pub) XOR D_TA;  accept s = s' iff ch_TA == H2(s' || D_TA).
    Raises MskRecoveryError if a fuzzy extractor cannot decode, MskTamperedError if ch_TA fails.
    """
    T_TA, A_TA = source.reproduce(record.tau_TA, record.B_TA)
    s_bytes = xor(H1(cat(A_TA, record.B_TA, T_TA, enc_point(record.P_pub))), record.D_TA)
    if H2(cat(s_bytes, record.D_TA)) != record.ch_TA:
        raise MskTamperedError("ch_TA check failed: msk path tampered with or wrong biometric/PUF")
    return int.from_bytes(s_bytes, "big")


# ========================================================== B. Registration

def h_of(R: Point, ID: bytes, X: Point) -> int:
    """h = H4(R || ID || X)  — the ONLY place H4 is evaluated (D1).

    Vehicle: h_v = H4(R_v || PID || X_v) (RG2, RG3, US3).
    RSU:     h_rsu = H4(R_rsu || ID_rsu || X_rsu) (RG4, Off-SignCryption).
    """
    return H4(cat(enc_point(R), ID, enc_point(X)))


def rg1_vehicle(RID: bytes, P_pub: Point) -> tuple[int, Point, bytes]:
    """RG1: x_v <-R Z_q^*, X_v = x_v·P, PID = RID XOR H3(x_v·P_pub). Returns (x_v, X_v, PID)."""
    if len(RID) != ID_LEN:
        raise ValueError(f"RID must be {ID_LEN} bytes")
    x_v = ec.rand_scalar()
    X_v = ec.mul_G(x_v)
    PID = xor(RID, H3(ec.mul(x_v, P_pub), ID_LEN))
    return x_v, X_v, PID


def recover_rid(s: int, PID: bytes, X_v: Point) -> bytes:
    """RG2 / F. Trace: RID = PID XOR H3(s·X_v)."""
    return xor(PID, H3(ec.mul(s, X_v), ID_LEN))


def issue_partial_key(s: int, ID: bytes, X: Point) -> tuple[Point, int]:
    """RG2 / RG4 (RTA): r <-R Z_q^*, R = r·P, h = H4(R || ID || X), mu = r + s·h mod q."""
    r = ec.rand_scalar()
    R = ec.mul_G(r)
    h = h_of(R, ID, X)
    mu = ec.add_mod(r, ec.mul_mod(s, h))
    return R, mu


def verify_partial_key(mu: int, R: Point, ID: bytes, X: Point, P_pub: Point) -> bool:
    """RG3 Eq. (1) (also used by the RSU in RG4): mu·P == R + h·P_pub, h = H4(R || ID || X)."""
    h = h_of(R, ID, X)
    return ec.mul_G(mu) == ec.add(R, ec.mul(h, P_pub))


# =================================================== C. Off-SignCryption (vehicle)

@dataclass(frozen=True)
class OfflineToken:
    """Offline ciphertext (M_v, L_v, l_v). Single use.

    D6b (optimized mode only): ``L_enc`` = compress(L_v) and ``mask`` = H5(L_v) may be
    precomputed offline (``precompute_online_inputs``); otherwise both are None.
    """

    M_v: Point
    L_v: Point
    l_v: int
    L_enc: bytes | None = None
    mask: bytes | None = None


def rsu_composite_key(X_rsu: Point, R_rsu: Point, ID_rsu: bytes, P_pub: Point) -> Point:
    """Q_rsu = X_rsu + R_rsu + h_rsu·P_pub, h_rsu = H4(R_rsu || ID_rsu || X_rsu) (D1, D2).

    Equals (x_rsu + mu_rsu)·P. Cacheable per RSU in optimized mode (D6).
    """
    h_rsu = h_of(R_rsu, ID_rsu, X_rsu)
    return ec.add(X_rsu, R_rsu, ec.mul(h_rsu, P_pub))


def off_signcrypt(Q_rsu: Point) -> OfflineToken:
    """IV-C: l_v <-R Z_q^*, L_v = l_v·P, M_v = l_v·(X_rsu + R_rsu + h_rsu·P_pub) = l_v·Q_rsu."""
    l_v = ec.rand_scalar()
    return OfflineToken(M_v=ec.mul(l_v, Q_rsu), L_v=ec.mul_G(l_v), l_v=l_v)


def precompute_online_inputs(token: OfflineToken, msg_len: int) -> OfflineToken:
    """D6b (optimized mode): move two message-independent values of IV-D to the offline phase:
    L_enc = compress(L_v) (as used inside alpha) and mask = H5(L_v) (|m| bytes).
    The equations are unchanged; only the time at which they are computed changes.
    """
    L_enc = enc_point(token.L_v)
    return replace(token, L_enc=L_enc, mask=H5_enc(L_enc, msg_len))


# ==================================================== D. On-SignCryption (vehicle)

def alpha_of(m: bytes, PID: bytes, X: Point, R: Point, L: Point, Ts: int) -> int:
    """alpha = H6(m || PID || X_v || R_v || L_v || Ts)."""
    return H6(cat(m, PID, enc_point(X), enc_point(R), enc_point(L), enc_ts(Ts)))


def identity_block(PID: bytes, X_v: Point, R_v: Point) -> bytes:
    """D6c: the encoded middle fields of the H6 input, cat(PID, X_v, R_v).

    ``cat`` length-prefixes each field independently, so
    cat(m, PID, X_v, R_v, L_v, Ts) == cat(m) + identity_block(PID, X_v, R_v) + cat(L_v, Ts).
    Constant per pseudonym, so the vehicle can cache it after registration (optimized mode).
    """
    return cat(PID, enc_point(X_v), enc_point(R_v))


def alpha_of_cached(m: bytes, id_block: bytes, L_enc: bytes, Ts: int) -> int:
    """alpha = H6(m || PID || X_v || R_v || L_v || Ts) from precomputed encodings (D6b, D6c):
    ``id_block`` = identity_block(PID, X_v, R_v), ``L_enc`` = compress(L_v)."""
    return H6(cat(m) + id_block + cat(L_enc, enc_ts(Ts)))


def on_signcrypt(m: bytes, token: OfflineToken, PID: bytes, X_v: Point, R_v: Point,
                 sk_sum: int, Ts: int, id_block: bytes | None = None) -> Ciphertext:
    """IV-D: delta = m XOR H5(L_v); alpha = H6(m || PID || X_v || R_v || L_v || Ts);
    beta = alpha^{-1}·(mu_v + x_v) + l_v mod q.  Output gamma = (PID, delta, beta, M_v, Ts).

    ``sk_sum`` = (mu_v + x_v) mod q (computed per call or cached, D6).
    Optimized mode: if the token carries the D6b values, H5(L_v) and compress(L_v) are taken from
    it; ``id_block`` = identity_block(PID, X_v, R_v) is the D6c cache (must match PID, X_v, R_v).
    """
    if token.mask is None and id_block is None:   # as in IV-D (faithful mode)
        delta = xor(m, H5(token.L_v, len(m)))
        alpha = alpha_of(m, PID, X_v, R_v, token.L_v, Ts)
    else:                                         # D6b / D6c: precomputed values, same equations
        mask = token.mask if token.mask is not None else H5(token.L_v, len(m))
        if len(mask) != len(m):
            raise ValueError("offline token was precomputed for a different |m|")
        L_enc = token.L_enc if token.L_enc is not None else enc_point(token.L_v)
        if id_block is None:
            id_block = identity_block(PID, X_v, R_v)
        delta = xor(m, mask)
        alpha = alpha_of_cached(m, id_block, L_enc, Ts)
    beta = ec.add_mod(ec.mul_mod(ec.inv(alpha), sk_sum), token.l_v)
    return Ciphertext(PID=PID, delta=delta, beta=beta, M_v=token.M_v, Ts=Ts)


# ======================================================= E. Un-SignCryption (RSU)

def rsu_key_inverse(mu_rsu: int, x_rsu: int) -> int:
    """(mu_rsu + x_rsu)^{-1} mod q (US1). Cacheable in optimized mode (D6)."""
    return ec.inv(ec.add_mod(mu_rsu, x_rsu))


def recover_L(M_v: Point, inv_rsu: int) -> Point:
    """US1: L_i = (mu_rsu + x_rsu)^{-1}·M_i."""
    return ec.mul(inv_rsu, M_v)


def recover_m_alpha(ct: Ciphertext, L: Point, X: Point, R: Point) -> tuple[bytes, int]:
    """US2: m_i = delta_i XOR H5(L_i); alpha_i = H6(m_i || PID_i || X_i || R_i || L_i || Ts_i)."""
    m = xor(ct.delta, H5(L, len(ct.delta)))
    return m, alpha_of(m, ct.PID, X, R, L, ct.Ts)


@dataclass(frozen=True)
class VerifyItem:
    """Per-ciphertext values entering US3 / individual verification."""

    beta: int
    alpha: int
    X: Point
    R: Point
    h: int
    L: Point


def prepare(ct: Ciphertext, X: Point, R: Point, h: int, inv_rsu: int) -> tuple[bytes, VerifyItem]:
    """US1 (per ciphertext) + US2. Returns the recovered message and the US3 inputs."""
    L = recover_L(ct.M_v, inv_rsu)
    m, alpha = recover_m_alpha(ct, L, X, R)
    return m, VerifyItem(beta=ct.beta, alpha=alpha, X=X, R=R, h=h, L=L)


def batch_check(items: Sequence[VerifyItem], P_pub: Point) -> bool:
    """US1 + US3: beta = sum beta_i, accept iff
    beta·P == sum alpha_i^{-1}(X_i + R_i) + (sum alpha_i^{-1}·h_i)·P_pub + sum L_i.
    """
    if not items:
        raise ValueError("empty batch")
    beta = 0
    coeff = 0
    rhs = ec.INFINITY
    for it in items:
        a_inv = ec.inv(it.alpha)
        beta = ec.add_mod(beta, it.beta)
        coeff = ec.add_mod(coeff, ec.mul_mod(a_inv, it.h))
        rhs = rhs + ec.mul(a_inv, ec.add(it.X, it.R)) + it.L
    rhs = rhs + ec.mul(coeff, P_pub)
    return ec.mul_G(beta) == rhs


def individual_check(item: VerifyItem, P_pub: Point) -> bool:
    """D7 individual verification: beta_i·P == alpha_i^{-1}(X_i + R_i + h_i·P_pub) + L_i."""
    a_inv = ec.inv(item.alpha)
    rhs = ec.add(ec.mul(a_inv, ec.add(item.X, item.R, ec.mul(item.h, P_pub))), item.L)
    return ec.mul_G(item.beta) == rhs


US4Variant = Literal["literal", "shortcut"]


@dataclass(frozen=True)
class SearchResult:
    invalid: list[int]   # indices into the batch, ascending
    batch_checks: int    # US3 calls made during the search (sub-batches of size >= 2)
    individual_checks: int


def locate_invalid(items: Sequence[VerifyItem], P_pub: Point,
                   variant: US4Variant = "literal") -> SearchResult:
    """US4 (approved addition, D7): called after US3 failed on the whole batch.

    Split the batch into two halves and run US3 on each half recursively until each
    invalid ciphertext is isolated; a sub-batch of one ciphertext is checked by
    individual verification (D7 fallback).

    * ``"literal"``  — checks both halves (the corrected text exactly).
    * ``"shortcut"`` — if the parent failed and the left half passed, the right half
      must fail (US3 is linear in the sums), so its check is skipped.

    Both variants return the same invalid indices.
    """
    if variant not in ("literal", "shortcut"):
        raise ValueError(f"unknown US4 variant {variant!r}")
    invalid: list[int] = []
    n_batch = n_indiv = 0

    def check(lo: int, hi: int) -> bool:
        nonlocal n_batch, n_indiv
        if hi - lo == 1:
            n_indiv += 1
            return individual_check(items[lo], P_pub)
        n_batch += 1
        return batch_check(items[lo:hi], P_pub)

    def search(lo: int, hi: int) -> None:
        """Precondition: the range [lo, hi) is known to fail."""
        if hi - lo == 1:
            invalid.append(lo)
            return
        mid = (lo + hi) // 2
        left_ok = check(lo, mid)
        if not left_ok:
            search(lo, mid)
        if variant == "shortcut" and left_ok:
            search(mid, hi)  # right must fail
        elif not check(mid, hi):
            search(mid, hi)

    search(0, len(items))
    return SearchResult(invalid=sorted(invalid), batch_checks=n_batch, individual_checks=n_indiv)
