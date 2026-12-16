"""Code-offset fuzzy extractor (FGen, FRep) (README: Emulated physical-security components).

Construction (Dodis et al., code-offset secure sketch + hash extractor), for an n-bit input w
carried in ceil(n/8) bytes (unused top bits are cleared):

    FGen(w):     c <-R C (random codeword);  sketch = w XOR c;  seed <-R {0,1}^128
                 R = SHAKE-256(0x10 || seed || w)[:32];  P = sketch || seed
                 return (R, P)
    FRep(w', P): c' = Decode(w' XOR sketch);  w = sketch XOR c'
                 return R = SHAKE-256(0x10 || seed || w)[:32]

Two codes are used (see docs/DEVIATIONS.md, M3):

* Biometric stage, ``default_code()``: BCH(511, 295) over GF(2^9) shortened to
  (n, k, t) = (256, 40, 26). Corrects any 26 of 256 bit errors. Helper data 32 + 16 = 48 B.
* PUF stage, ``puf_code()``: concatenated code Rep(3) o BCH(511, 421, t = 10) over GF(2^9),
  n = 1533, k = 421. Each outer bit is sent as 3 copies and decoded by majority; the outer BCH
  corrects any 10 wrong majorities. Any <= 21 bit errors are always corrected (failure needs
  >= 11 bad triples x 2 flips). Helper data 192 + 16 = 208 B.

With more errors FRep raises ``BCHDecodeError`` or, rarely, returns a different R
(miscorrection), which the msk check ch_TA detects.

Entropy: the sketch reveals n - k bits, so R keeps at most H_inf(w) - (n - k) <= k bits of
min-entropy: <= 40 bits for the biometric stage, <= 421 bits for the PUF stage (R itself is 256 bits).
"""

from __future__ import annotations

import hashlib
import secrets
from functools import lru_cache
from typing import Protocol

import numpy as np

from .bch import BCH, BCHDecodeError, default_code

__all__ = ["FGen", "FRep", "BCHDecodeError", "R_LEN", "SEED_LEN", "Code", "ConcatenatedCode",
           "default_code", "puf_code"]

R_LEN = 32
SEED_LEN = 16
_TAG = b"\x10"


class Code(Protocol):
    """Binary code over n-bit words held as ints (bit i = position i)."""

    n: int
    k: int

    def encode(self, msg: int) -> int: ...

    def decode(self, r: int) -> int: ...


def _int_to_bits(x: int, n: int) -> np.ndarray:
    nb = (n + 7) // 8
    return np.unpackbits(np.frombuffer(x.to_bytes(nb, "little"), np.uint8), bitorder="little")[:n]


def _bits_to_int(bits: np.ndarray) -> int:
    return int.from_bytes(np.packbits(bits, bitorder="little").tobytes(), "little")


class ConcatenatedCode:
    """Inner repetition code Rep(r) (majority decoding), outer binary BCH.

    Outer bit j occupies word positions r*j .. r*j + r - 1. n = r * outer.n, k = outer.k.
    """

    def __init__(self, outer: BCH, r: int = 3) -> None:
        if r % 2 == 0:
            raise ValueError("r must be odd")
        self.outer, self.r = outer, r
        self.n, self.k = r * outer.n, outer.k
        self.t_outer = outer.t

    def _expand(self, c_outer: int) -> int:
        return _bits_to_int(np.repeat(_int_to_bits(c_outer, self.outer.n), self.r))

    def encode(self, msg: int) -> int:
        return self._expand(self.outer.encode(msg))

    def decode(self, r: int) -> int:
        if r >> self.n:
            raise ValueError("word longer than n bits")
        groups = _int_to_bits(r, self.n).reshape(self.outer.n, self.r)
        majority = (groups.sum(axis=1) > self.r // 2).astype(np.uint8)
        return self._expand(self.outer.decode(_bits_to_int(majority)))


@lru_cache(maxsize=None)
def puf_code() -> ConcatenatedCode:
    """Rep(3) o BCH(511, 421, t = 10) over GF(2^9): n = 1533, k = 421."""
    return ConcatenatedCode(BCH(m=9, t_design=10, n=511), r=3)


def _ext(seed: bytes, w: bytes) -> bytes:
    return hashlib.shake_256(_TAG + seed + w).digest(R_LEN)


def _word(x: bytes, code: Code) -> int:
    nbytes = (code.n + 7) // 8
    if len(x) != nbytes:
        raise ValueError(f"input must be {nbytes} bytes")
    return int.from_bytes(x, "big") & ((1 << code.n) - 1)


def FGen(w: bytes, code: Code | None = None) -> tuple[bytes, bytes]:
    """(R, P) = FGen(w): R is the extracted string, P = sketch || seed the public helper data."""
    code = code or default_code()
    nbytes = (code.n + 7) // 8
    wi = _word(w, code)
    c = code.encode(secrets.randbits(code.k))
    sketch = (wi ^ c).to_bytes(nbytes, "big")
    seed = secrets.token_bytes(SEED_LEN)
    return _ext(seed, wi.to_bytes(nbytes, "big")), sketch + seed


def FRep(w_prime: bytes, P: bytes, code: Code | None = None) -> bytes:
    """R = FRep(w', P). Raises BCHDecodeError if w' is too far from the enrolled w."""
    code = code or default_code()
    nbytes = (code.n + 7) // 8
    if len(P) != nbytes + SEED_LEN:
        raise ValueError("bad helper length")
    sketch = int.from_bytes(P[:nbytes], "big")
    if sketch >> code.n:
        raise BCHDecodeError("sketch has bits outside the code length")
    c = code.decode(_word(w_prime, code) ^ sketch)
    w = (sketch ^ c).to_bytes(nbytes, "big")
    return _ext(P[nbytes:], w)
