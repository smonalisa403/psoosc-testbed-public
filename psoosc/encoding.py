"""Byte encodings and wire formats (docs/DEVIATIONS.md D5).

* Points: SEC1 compressed, 33 B (on the wire and inside hashes).
* Scalars: 32 B big-endian.
* PID / RID / ID_rsu: 16 B.
* Ts: 8 B unsigned big-endian, unix time in milliseconds.
* |m|: 100 B by default (paper), configurable via SystemParams.msg_len.
* ``||`` inside hash inputs: each field is prefixed with its 2-byte big-endian length
  (``cat``), so field boundaries are unambiguous.
* Wire messages: fixed-size fields concatenated without prefixes; the only
  variable-length field (delta, |m| bytes) is fixed per deployment.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import ec
from .ec import POINT_LEN, Point, PointDecodeError

SCALAR_LEN = 32
ID_LEN = 16  # PID, RID and ID_rsu
TS_LEN = 8
DEFAULT_MSG_LEN = 100


class DecodeError(ValueError):
    """Malformed wire message."""


# ------------------------------------------------------------------ primitives

def cat(*fields: bytes) -> bytes:
    """Unambiguous concatenation ``f1 || f2 || ...`` (2-byte length prefix per field)."""
    out = bytearray()
    for f in fields:
        if len(f) > 0xFFFF:
            raise ValueError("field longer than 65535 bytes")
        out += len(f).to_bytes(2, "big")
        out += f
    return bytes(out)


def xor(a: bytes, b: bytes) -> bytes:
    """Bitwise XOR of two equal-length byte strings."""
    if len(a) != len(b):
        raise ValueError(f"xor length mismatch: {len(a)} != {len(b)}")
    return (int.from_bytes(a, "big") ^ int.from_bytes(b, "big")).to_bytes(len(a), "big")


def enc_scalar(k: int) -> bytes:
    """Scalar in [0, q) -> 32 B big-endian."""
    if not 0 <= k < ec.q:
        raise ValueError("scalar out of range")
    return k.to_bytes(SCALAR_LEN, "big")


def dec_scalar(data: bytes, *, nonzero: bool = True) -> int:
    """32 B big-endian -> scalar; rejects values >= q (and 0 unless nonzero=False)."""
    if len(data) != SCALAR_LEN:
        raise DecodeError("scalar must be 32 bytes")
    k = int.from_bytes(data, "big")
    if k >= ec.q or (nonzero and k == 0):
        raise DecodeError("scalar out of range")
    return k


def enc_ts(ts_ms: int) -> bytes:
    """Ts (unix ms) -> 8 B big-endian."""
    return ts_ms.to_bytes(TS_LEN, "big")


def dec_ts(data: bytes) -> int:
    if len(data) != TS_LEN:
        raise DecodeError("Ts must be 8 bytes")
    return int.from_bytes(data, "big")


def enc_point(Q: Point) -> bytes:
    return ec.compress(Q)


def dec_point(data: bytes) -> Point:
    try:
        return ec.decompress(data)
    except PointDecodeError as exc:
        raise DecodeError(str(exc)) from exc


def _check_id(name: str, value: bytes) -> None:
    if len(value) != ID_LEN:
        raise ValueError(f"{name} must be {ID_LEN} bytes")


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.pos = bytes(data), 0

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise DecodeError("message too short")
        out = self.data[self.pos:self.pos + n]
        self.pos += n
        return out

    def done(self) -> None:
        if self.pos != len(self.data):
            raise DecodeError("trailing bytes")


# --------------------------------------------------------------- wire messages

@dataclass(frozen=True)
class RG1Request:
    """RG1: vehicle -> RTA, (PID, X_v). 16 + 33 = 49 B."""

    PID: bytes
    X_v: Point

    def __post_init__(self):
        _check_id("PID", self.PID)

    def to_bytes(self) -> bytes:
        return self.PID + enc_point(self.X_v)

    @classmethod
    def from_bytes(cls, data: bytes) -> "RG1Request":
        r = _Reader(data)
        PID, X = r.take(ID_LEN), dec_point(r.take(POINT_LEN))
        r.done()
        return cls(PID, X)


@dataclass(frozen=True)
class RG4Request:
    """RG4: RSU -> RTA, (X_rsu, ID_rsu). 33 + 16 = 49 B."""

    X_rsu: Point
    ID_rsu: bytes

    def __post_init__(self):
        _check_id("ID_rsu", self.ID_rsu)

    def to_bytes(self) -> bytes:
        return enc_point(self.X_rsu) + self.ID_rsu

    @classmethod
    def from_bytes(cls, data: bytes) -> "RG4Request":
        r = _Reader(data)
        X, ID = dec_point(r.take(POINT_LEN)), r.take(ID_LEN)
        r.done()
        return cls(X, ID)


@dataclass(frozen=True)
class PartialKeyResponse:
    """RG2/RG4: RTA -> entity, (R, mu). 33 + 32 = 65 B."""

    R: Point
    mu: int

    def to_bytes(self) -> bytes:
        return enc_point(self.R) + enc_scalar(self.mu)

    @classmethod
    def from_bytes(cls, data: bytes) -> "PartialKeyResponse":
        r = _Reader(data)
        R, mu = dec_point(r.take(POINT_LEN)), dec_scalar(r.take(SCALAR_LEN))
        r.done()
        return cls(R, mu)


@dataclass(frozen=True)
class Ciphertext:
    """On-SignCryption output gamma = (PID, delta, beta, M_v, Ts).

    Wire size = 16 + |m| + 32 + 33 + 8 = 89 + |m| bytes (189 B for |m| = 100).
    """

    PID: bytes
    delta: bytes
    beta: int
    M_v: Point
    Ts: int

    def __post_init__(self):
        _check_id("PID", self.PID)

    def to_bytes(self) -> bytes:
        return (self.PID + self.delta + enc_scalar(self.beta)
                + enc_point(self.M_v) + enc_ts(self.Ts))

    @staticmethod
    def wire_size(msg_len: int) -> int:
        return ID_LEN + msg_len + SCALAR_LEN + POINT_LEN + TS_LEN

    @classmethod
    def from_bytes(cls, data: bytes, msg_len: int) -> "Ciphertext":
        if len(data) != cls.wire_size(msg_len):
            raise DecodeError("wrong ciphertext length")
        r = _Reader(data)
        PID = r.take(ID_LEN)
        delta = r.take(msg_len)
        beta = dec_scalar(r.take(SCALAR_LEN), nonzero=False)
        M_v = dec_point(r.take(POINT_LEN))
        Ts = dec_ts(r.take(TS_LEN))
        r.done()
        return cls(PID, delta, beta, M_v, Ts)
