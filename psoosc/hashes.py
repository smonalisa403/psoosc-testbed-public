"""Hash functions H1..H6 (paper Section IV-A c; docs/DEVIATIONS.md D4).

Every hash is domain-separated by a one-byte tag 0x01..0x06 prepended to its input.

* H1, H2 : {0,1}* -> {0,1}^256       SHA-256(tag || data)
* H3     : G -> {0,1}^{|RID|}         SHAKE-256(tag || compress(Q)), output |RID| = 16 B
* H5     : G -> {0,1}^{|m|}           SHAKE-256(tag || compress(Q)), output |m| B
* H4, H6 : {0,1}* -> Z_q^*            SHA-512(tag || ctr || data) mod q, ctr = 0, 1, ...
                                      (wide 512-bit reduction; rehash with ctr+1 if 0)

Structured inputs (``A || B || ...``) are built by the caller with ``encoding.cat``.
"""

from __future__ import annotations

import hashlib

from . import ec
from .encoding import ID_LEN

TAG_H1, TAG_H2, TAG_H3, TAG_H4, TAG_H5, TAG_H6 = (bytes([i]) for i in range(1, 7))


def H1(data: bytes) -> bytes:
    """H1 : {0,1}* -> {0,1}^256 (used to mask the msk: D_TA = H1(...) XOR s)."""
    return hashlib.sha256(TAG_H1 + data).digest()


def H2(data: bytes) -> bytes:
    """H2 : {0,1}* -> {0,1}^256 (msk check value: ch_TA = H2(s || D_TA))."""
    return hashlib.sha256(TAG_H2 + data).digest()


def H3(Q: ec.Point, out_len: int = ID_LEN) -> bytes:
    """H3 : G -> {0,1}^{|RID|} (identity mask: PID = RID XOR H3(x_v·P_pub))."""
    return hashlib.shake_256(TAG_H3 + ec.compress(Q)).digest(out_len)


def H5(Q: ec.Point, out_len: int) -> bytes:
    """H5 : G -> {0,1}^{|m|} (message mask: delta = m XOR H5(L_v))."""
    return hashlib.shake_256(TAG_H5 + ec.compress(Q)).digest(out_len)


def H5_enc(Q_enc: bytes, out_len: int) -> bytes:
    """H5 on a point that is already SEC1-compressed: H5(Q) == H5_enc(compress(Q)).

    Used by D6b (optimized mode), where compress(L_v) is computed offline anyway.
    """
    return hashlib.shake_256(TAG_H5 + Q_enc).digest(out_len)


def _to_zq_star(tag: bytes, data: bytes) -> int:
    ctr = 0
    while True:
        d = hashlib.sha512(tag + bytes([ctr]) + data).digest()
        v = int.from_bytes(d, "big") % ec.q
        if v != 0:
            return v
        ctr += 1  # probability ~2^-256; kept for exact Z_q^* range


def H4(data: bytes) -> int:
    """H4 : {0,1}* -> Z_q^* (partial-key hash h = H4(R || ID || X), see scheme.h_of)."""
    return _to_zq_star(TAG_H4, data)


def H6(data: bytes) -> int:
    """H6 : {0,1}* -> Z_q^* (alpha = H6(m || PID || X_v || R_v || L_v || Ts))."""
    return _to_zq_star(TAG_H6, data)
