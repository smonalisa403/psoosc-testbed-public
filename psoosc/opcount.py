"""Optional operation counter (instrumentation only; never active in timed loops).

``with count_ops() as c: ...`` temporarily wraps the primitive operations of the library and
counts how often each is executed; everything is restored on exit and results are unchanged.

Counted operations (names match the rows of ``bench/bench_primitives.py``):

    mul_G, mul          scalar multiplication, fixed base P / arbitrary point
    point_add           EccPoint + EccPoint, both operands finite
    point_eq            EccPoint == EccPoint (the final comparison of each check)
    compress            SEC1 compression (inside hash inputs and wire encoding)
    decompress          SEC1 decompression
    mul_mod, add_mod    arithmetic mod q through psoosc.ec
    inv                 inversion mod q
    H1 .. H6, H5_enc    the scheme's hashes (H5_enc = H5 on an already-compressed point, D6b)
    xor                 byte-string XOR (masks: delta, PID, D_TA)
    cat_field           one field of a ``||`` concatenation (encoding.cat counts len(fields))
    ct_new              creation of a Ciphertext object

Rules:
* A call made *inside* another counted operation is not counted again (for example the
  point compression inside H3/H5, or the equality test inside ``is_point_at_infinity``);
  its cost is part of the outer operation's measured time.
* An addition where either operand is the point at infinity (the start value of an
  accumulator) is not counted as a point addition; it is reported as ``point_add_inf``.
* Arithmetic written inline with Python operators (e.g. ``(mu_v + x_v) % q`` in vehicle.py)
  is not seen; it costs well under a microsecond.

Paper mapping (Table V): Esmc = mul_G + mul, Eepac = point_add, Ehc = H1..H6, Einvc = inv.
"""

from __future__ import annotations

import contextlib
import functools
from collections import Counter
from typing import Iterator

from Crypto.PublicKey._point import EccPoint

from . import ec, encoding, hashes, scheme
from .encoding import Ciphertext

EC_OPS = ("mul_G", "mul", "inv", "mul_mod", "add_mod", "compress", "decompress")
HASH_OPS = ("H1", "H2", "H3", "H4", "H5", "H5_enc", "H6")
BYTE_OPS = ("xor", "cat_field", "ct_new")
ALL_OPS = EC_OPS + HASH_OPS + ("point_add", "point_eq") + BYTE_OPS

PAPER_CLASSES = {
    "Esmc": ("mul_G", "mul"),
    "Eepac": ("point_add",),
    "Ehc": HASH_OPS,
    "Einvc": ("inv",),
}


def paper_classes(c: Counter) -> dict[str, int]:
    """Collapse detailed counts into the paper's Table V operation classes."""
    return {cls: sum(c.get(op, 0) for op in ops) for cls, ops in PAPER_CLASSES.items()}


@contextlib.contextmanager
def count_ops() -> Iterator[Counter]:
    counts: Counter = Counter()
    depth = [0]

    def wrap(name, fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            if depth[0] == 0:
                counts[name] += 1
            depth[0] += 1
            try:
                return fn(*a, **kw)
            finally:
                depth[0] -= 1
        return wrapper

    orig_add = EccPoint.__add__
    orig_eq = EccPoint.__eq__

    def add(self, other):
        outer = depth[0] == 0
        depth[0] += 1
        try:
            if outer:
                inf = self.is_point_at_infinity() or other.is_point_at_infinity()
                counts["point_add_inf" if inf else "point_add"] += 1
            return orig_add(self, other)
        finally:
            depth[0] -= 1

    def eq(self, other):
        if depth[0] == 0:
            counts["point_eq"] += 1
        depth[0] += 1
        try:
            return orig_eq(self, other)
        finally:
            depth[0] -= 1

    saved: list[tuple[object, str, object]] = []

    def patch(obj, attr, new):
        saved.append((obj, attr, getattr(obj, attr)))
        setattr(obj, attr, new)

    try:
        for name in EC_OPS:
            patch(ec, name, wrap(name, getattr(ec, name)))
        for name in HASH_OPS:
            w = wrap(name, getattr(hashes, name))
            patch(hashes, name, w)
            patch(scheme, name, w)  # scheme imported the hashes by name
        patch(EccPoint, "__add__", add)
        patch(EccPoint, "__eq__", eq)
        w = wrap("xor", encoding.xor)
        patch(encoding, "xor", w)
        patch(scheme, "xor", w)

        orig_cat = encoding.cat

        def cat(*fields):
            if depth[0] == 0:
                counts["cat_field"] += len(fields)
            depth[0] += 1
            try:
                return orig_cat(*fields)
            finally:
                depth[0] -= 1
        patch(encoding, "cat", cat)
        patch(scheme, "cat", cat)
        patch(Ciphertext, "__init__", wrap("ct_new", Ciphertext.__init__))
        yield counts
    finally:
        for obj, attr, old in reversed(saved):
            setattr(obj, attr, old)
