"""Primitive operations on P-256 and the hashes H1..H6 (README: Measurement methodology).

Row names match the operation names counted by ``psoosc.opcount`` so that
``analysis/model_vs_measured.py`` can price each counted operation:

    mul_G        k·P for the fixed generator (ec.mul_G)
    mul          k·Q for an arbitrary point (ec.mul)
    point_add    Q1 + Q2 (finite points)
    point_add_inf  INFINITY + Q (start of an accumulator)
    point_eq     Q1 == Q2 (equal points, as in every verification check)
    compress     SEC1 compression (33 B)
    decompress   SEC1 decompression + on-curve check
    mul_mod, add_mod, inv   arithmetic mod q
    H5_enc       H5 on an already-compressed point (D6b)
    xor, cat_6fields, ct_new   byte handling: |m|-byte XOR, a 6-field ``||``, a Ciphertext object
    H1..H6       at the input sizes the scheme actually uses (|m| = 100 B by default)

Plus ciphertext encode/decode and the msk path through the emulated source (M3; stage
breakdown in bench_msk): msk_enroll, msk_reproduce, protect_msk, recover_msk.

Usage: python -m bench.bench_primitives [--quick] [--host LABEL] [--msg-len 100]
"""

from __future__ import annotations

import secrets

from psoosc import ec, scheme
from psoosc.encoding import ID_LEN, Ciphertext, cat, enc_point, enc_ts, xor
from psoosc.hashes import H1, H2, H3, H4, H5, H5_enc, H6
from psoosc.msk import EmulatedKeySource

from bench.common import Recorder, banner, parse_args


def rand_point() -> ec.Point:
    return ec.mul_G(ec.rand_scalar())


def rand_bytes(n: int) -> bytes:
    return secrets.token_bytes(n)


def points(k: int) -> list:
    return [rand_point() for _ in range(k)]


def main(argv=None) -> None:
    cfg, ns = parse_args("primitives", __doc__.splitlines()[0],
                         lambda p: p.add_argument("--msg-len", type=int, default=100),
                         argv)
    banner(cfg)
    rec = Recorder(cfg)
    L = ns.msg_len

    # ---------------------------------------------------------------- group
    rec.measure("mul_G", lambda k: [ec.rand_scalar() for _ in range(k)], ec.mul_G)
    rec.measure("mul", lambda k: [(ec.rand_scalar(), rand_point()) for _ in range(k)],
                lambda x: ec.mul(x[0], x[1]))
    rec.measure("point_add", lambda k: [(rand_point(), rand_point()) for _ in range(k)],
                lambda x: x[0] + x[1])
    # accumulator start (INFINITY + Q), counted separately by psoosc.opcount
    rec.measure("point_add_inf", points, lambda Q: ec.INFINITY + Q)

    def eq_inputs(k):
        out = []
        for _ in range(k):
            a, b = ec.rand_scalar(), ec.rand_scalar()
            out.append((ec.mul_G(a + b), ec.mul_G(a) + ec.mul_G(b)))  # equal, computed differently
        return out

    rec.measure("point_eq", eq_inputs, lambda x: x[0] == x[1])
    rec.measure("compress", points, ec.compress)
    rec.measure("decompress", lambda k: [ec.compress(p) for p in points(k)], ec.decompress)

    # ---------------------------------------------------------------- Z_q
    pairs = lambda k: [(ec.rand_scalar(), ec.rand_scalar()) for _ in range(k)]  # noqa: E731
    rec.measure("mul_mod", pairs, lambda x: ec.mul_mod(x[0], x[1]), inner=100)
    rec.measure("add_mod", pairs, lambda x: ec.add_mod(x[0], x[1]), inner=100)
    rec.measure("inv", lambda k: [ec.rand_scalar() for _ in range(k)], ec.inv)

    # ---------------------------------------------------------------- hashes
    # Input sizes are exactly those built by scheme.py (cat adds 2 B per field).
    h1_in = lambda k: [cat(rand_bytes(32), rand_bytes(32), rand_bytes(32), enc_point(rand_point()))  # noqa: E731
                       for _ in range(k)]
    rec.measure("H1", h1_in, H1, meta={"input_bytes": 137})
    rec.measure("H2", lambda k: [cat(rand_bytes(32), rand_bytes(32)) for _ in range(k)], H2,
                meta={"input_bytes": 68})
    rec.measure("H3", points, lambda Q: H3(Q, ID_LEN), meta={"input_bytes": 33, "output_bytes": ID_LEN})
    rec.measure("H4", lambda k: [cat(enc_point(rand_point()), rand_bytes(ID_LEN), enc_point(rand_point()))
                                 for _ in range(k)], H4, meta={"input_bytes": 88})
    rec.measure("H5", points, lambda Q: H5(Q, L), meta={"input_bytes": 33, "output_bytes": L})
    rec.measure("H5_enc", lambda k: [ec.compress(p) for p in points(k)], lambda b: H5_enc(b, L),
                meta={"input_bytes": 33, "output_bytes": L})
    h6_in = lambda k: [cat(rand_bytes(L), rand_bytes(ID_LEN), enc_point(rand_point()),  # noqa: E731
                           enc_point(rand_point()), enc_point(rand_point()), enc_ts(1_765_000_000_000 + i))
                       for i in range(k)]
    rec.measure("H6", h6_in, H6, meta={"input_bytes": L + 135})

    # ---------------------------------------------------------------- byte handling
    # Counted by psoosc.opcount; they matter once the EC work leaves a phase (D6b, D6c).
    rec.measure("xor", lambda k: [(rand_bytes(L), rand_bytes(L)) for _ in range(k)],
                lambda x: xor(x[0], x[1]), inner=10, meta={"bytes": L})
    # the 6-field H6 input (m, PID, X, R, L, Ts); the cost model uses median / 6 per field
    six = lambda k: [(rand_bytes(L), rand_bytes(ID_LEN), rand_bytes(33), rand_bytes(33),  # noqa: E731
                      rand_bytes(33), rand_bytes(8)) for _ in range(k)]
    rec.measure("cat_6fields", six, lambda f: cat(*f), inner=10, meta={"fields": 6})
    rec.measure("ct_new", lambda k: [(rand_bytes(ID_LEN), rand_bytes(L), ec.rand_scalar(), rand_point())
                                     for _ in range(k)],
                lambda x: Ciphertext(PID=x[0], delta=x[1], beta=x[2], M_v=x[3], Ts=1_765_000_000_000),
                inner=10)

    # ---------------------------------------------------------------- encoding
    def cts(k):
        return [Ciphertext(PID=rand_bytes(ID_LEN), delta=rand_bytes(L), beta=ec.rand_scalar(),
                           M_v=rand_point(), Ts=1_765_000_000_000 + i) for i in range(k)]

    rec.measure("ct_encode", cts, lambda c: c.to_bytes(), meta={"bytes": Ciphertext.wire_size(L)})
    rec.measure("ct_decode", lambda k: [c.to_bytes() for c in cts(k)],
                lambda b: Ciphertext.from_bytes(b, L), meta={"bytes": Ciphertext.wire_size(L)})

    # ---------------------------------------------------------------- msk path (emulated source, M3)
    rec.measure("msk_enroll", lambda k: [EmulatedKeySource() for _ in range(k)], lambda src: src.enroll())

    def protected(k):
        out = []
        for _ in range(k):
            src = EmulatedKeySource()
            s = ec.rand_scalar()
            out.append((scheme.protect_msk(s, ec.mul_G(s), src), src, s))
        return out

    rec.measure("msk_reproduce", protected, lambda x: x[1].reproduce(x[0].tau_TA, x[0].B_TA))
    rec.measure("protect_msk",
                lambda k: [(s := ec.rand_scalar(), ec.mul_G(s), EmulatedKeySource()) for _ in range(k)],
                lambda x: scheme.protect_msk(x[0], x[1], x[2]))

    def check_recovered(x, s):
        assert s == x[2], "msk recovery returned a wrong s"

    rec.measure("recover_msk", protected, lambda x: scheme.recover_msk(x[0], x[1]), after=check_recovered)
    rec.write()


if __name__ == "__main__":
    main()
