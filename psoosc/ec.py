"""Elliptic-curve layer: G = <P> on NIST P-256 (secp256r1), order q.

Fixed-base multiplication ``k·P`` (``mul_G``) and arbitrary-point multiplication
``k·Q`` (``mul``) are separate functions so that M2 can time them separately.

NOTE: pycryptodome's ``EccPoint.__iadd__``/``__imul__`` mutate the point in place
(and therefore every alias of it). This module only ever uses the binary
operators ``+`` and ``*``, which return new points. Callers must do the same.
"""

from __future__ import annotations

import secrets

try:
    import gmpy2
except ImportError as _exc:  # clear message on the Raspberry Pi (32-bit OS: gmpy2 comes from apt)
    raise ImportError(
        "gmpy2 cannot be imported. On the Raspberry Pi run  bash scripts/pi_setup.sh  (with internet): it "
        "installs python3-gmpy2 with apt (or builds gmpy2 from source) and creates .venv with "
        "--system-site-packages so the venv can see it. Elsewhere: pip install gmpy2."
    ) from _exc
from Crypto.PublicKey import ECC
from Crypto.PublicKey._point import EccPoint

CURVE_NAME = "P-256"

Point = EccPoint

# Domain parameters of P-256 (SEC 2 / FIPS 186-4).
_Gx = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
_Gy = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
q = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551

#: The generator P of the paper (called G here to avoid a clash with "point").
G: Point = EccPoint(_Gx, _Gy, CURVE_NAME)
INFINITY: Point = G.point_at_infinity()

POINT_LEN = 33  # SEC1 compressed


class PointDecodeError(ValueError):
    """Raised when bytes do not encode a valid, finite point of G."""


# --------------------------------------------------------------------- scalars

def rand_scalar() -> int:
    """x <-R Z_q^* (uniform in [1, q-1])."""
    return secrets.randbelow(q - 1) + 1


def add_mod(a: int, b: int) -> int:
    """a + b mod q."""
    return (a + b) % q


def mul_mod(a: int, b: int) -> int:
    """a · b mod q."""
    return (a * b) % q


def inv(a: int) -> int:
    """a^{-1} mod q (gmpy2). Raises ZeroDivisionError if a ≡ 0 (mod q)."""
    a %= q
    if a == 0:
        raise ZeroDivisionError("0 has no inverse mod q")
    return int(gmpy2.invert(a, q))


# ---------------------------------------------------------------------- points

def mul_G(k: int) -> Point:
    """k·P for the fixed generator P (precomputed-table path)."""
    return G * (k % q)


def mul(k: int, Q: Point) -> Point:
    """k·Q for an arbitrary point Q."""
    return Q * (k % q)


def add(*points: Point) -> Point:
    """Q1 + Q2 + ... (returns a new point; never mutates the inputs)."""
    acc = INFINITY
    for pt in points:
        acc = acc + pt
    return acc


def compress(Q: Point) -> bytes:
    """SEC1 compressed encoding (33 B). The point at infinity has no encoding here."""
    if Q.is_point_at_infinity():
        raise ValueError("cannot encode the point at infinity")
    x, y = Q.xy
    return bytes([0x02 | (int(y) & 1)]) + int(x).to_bytes(32, "big")


def decompress(data: bytes) -> Point:
    """Decode a SEC1 compressed point, checking it lies on P-256 (and is finite)."""
    if len(data) != POINT_LEN or data[0] not in (0x02, 0x03):
        raise PointDecodeError("expected a 33-byte SEC1 compressed point")
    try:
        return ECC.import_key(bytes(data), curve_name=CURVE_NAME).pointQ
    except ValueError as exc:
        raise PointDecodeError(str(exc)) from exc
