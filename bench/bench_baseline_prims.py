"""Primitives needed to price the compared schemes [14]-[16], [24]-[27] (M6), on this device.

The paper's Table V counts seven operation classes. Five are measured by bench_primitives (P-256 / mod q):
Esmc = mul, Eepac = point_add, Ehc = H1, Emmc = mul_mod, Einvc = inv. This script measures the other two,
with native code on both devices, plus reference rows:

    pairing          Ebpc: optimal ate pairing e(P, Q) on BLS12-381, fresh random P in G1, Q in G2
                     (py_arkworks_bls12381, Rust arkworks; the library the B-FAIL testbed used)
    modexp_3072_e256 Eexc: g^e mod p with GMP (gmpy2.powmod), 3072-bit modulus, 256-bit exponent
                     (128-bit security, as P-256; the exponent size of a 256-bit prime-order subgroup)
  reference only (not used for pricing):
    modexp_1024_e256, modexp_2048_e256   smaller moduli, 256-bit exponent
    modexp_1024_full                     1024-bit modulus and 1024-bit exponent (older papers' convention)
    bls_g1_mul       k·P in G1 of BLS12-381 (scalar multiplication in the pairing group)
    gt_mul           one multiplication in GT (Fp12)
    gt_exp_py        GT exponentiation by square-and-multiply in Python over gt_mul (the library has no
                     native GT exponentiation; this overstates a native one, so it is never used to price)

The moduli are random primes of exactly the given size, generated from a fixed seed (the cost of powmod
does not depend on which prime it is); their SHA-256 is recorded in the CSV. Methodology as bench_primitives:
100 warm-up + 5 x 1000 timed calls, fresh random inputs before each timed loop, GC off.

Usage: python -m bench.bench_baseline_prims [--quick] [--only pairing modexp_3072_e256 ...]
"""

from __future__ import annotations

import hashlib
import random
import secrets

import gmpy2

from bench.common import Recorder, banner, parse_args

MODEXP = (("modexp_1024_e256", 1024, 256), ("modexp_2048_e256", 2048, 256),
          ("modexp_3072_e256", 3072, 256), ("modexp_1024_full", 1024, 1024))
PRICING = {"Ebpc": "pairing", "Eexc": "modexp_3072_e256"}
SEED = 20261212


def prime_of_bits(bits: int, seed: int = SEED) -> gmpy2.mpz:
    """A random prime of exactly ``bits`` bits, reproducible from the seed."""
    rng = random.Random(f"{seed}-{bits}")
    while True:
        p = gmpy2.next_prime(gmpy2.mpz(rng.getrandbits(bits) | (1 << (bits - 1))))
        if p.bit_length() == bits:
            return p


def _scalar():
    from py_arkworks_bls12381 import Scalar
    return Scalar.from_le_bytes_mod_order(secrets.token_bytes(64))


def gt_pow(g, e: int):
    """g^e in GT by left-to-right square-and-multiply over the library's GT multiplication."""
    from py_arkworks_bls12381 import GT
    r = GT.one()
    for bit in bin(e)[2:]:
        r = r * r
        if bit == "1":
            r = r * g
    return r


def main(argv=None) -> None:
    cfg, ns = parse_args("baseline_prims", __doc__.splitlines()[0], None, argv)
    banner(cfg)
    rec = Recorder(cfg)

    # ------------------------------------------------------------ GMP modular exponentiation
    for name, bits, ebits in MODEXP:
        if cfg.only is not None and name not in cfg.only:
            continue
        p = prime_of_bits(bits)
        meta = {"modulus_bits": bits, "exponent_bits": ebits,
                "modulus_sha256": hashlib.sha256(gmpy2.to_binary(p)).hexdigest()[:16],
                "prices": "Eexc" if name == PRICING["Eexc"] else ""}
        rec.measure(name, lambda k, p=p, ebits=ebits: [
            (gmpy2.mpz(secrets.randbelow(int(p) - 2) + 2), gmpy2.mpz(secrets.randbits(ebits) | (1 << (ebits - 1))))
            for _ in range(k)],
            lambda x, p=p: gmpy2.powmod(x[0], x[1], p), meta=meta)

    # ------------------------------------------------------------ BLS12-381 (arkworks)
    want = {"pairing", "bls_g1_mul", "gt_mul", "gt_exp_py"}
    if cfg.only is None or want & set(cfg.only):
        from py_arkworks_bls12381 import G1Point, G2Point, GT   # fails loudly if the library is missing
        g1, g2 = G1Point(), G2Point()
        lib = {"library": "py_arkworks_bls12381", "curve": "BLS12-381"}

        def g1s(k):
            return [g1 * _scalar() for _ in range(k)]

        def gts(k):
            return [GT.pairing(P, g2) for P in g1s(k)]

        rec.measure("pairing", lambda k: [(g1 * _scalar(), g2 * _scalar()) for _ in range(k)],
                    lambda x: GT.pairing(x[0], x[1]), meta={**lib, "prices": "Ebpc"})
        rec.measure("bls_g1_mul", lambda k: [(_scalar(), P) for P in g1s(k)], lambda x: x[1] * x[0],
                    meta={**lib, "prices": ""})
        rec.measure("gt_mul", lambda k: list(zip(gts(k), gts(k))), lambda x: x[0] * x[1],
                    meta={**lib, "prices": ""})
        rec.measure("gt_exp_py", lambda k: [(g, secrets.randbits(256) | (1 << 255)) for g in gts(k)],
                    lambda x: gt_pow(x[0], x[1]), meta={**lib, "exponent_bits": 256, "prices": ""})

    rec.env_extra["pricing"] = {**PRICING, "seed": SEED,
                                "note": "Esmc, Eepac, Ehc, Emmc, Einvc are priced from bench_primitives "
                                        "(mul, point_add, H1, mul_mod, inv)"}
    rec.write()


if __name__ == "__main__":
    main()
