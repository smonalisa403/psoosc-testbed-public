"""M6 baseline primitives: the GT exponentiation helper and the reproducible moduli."""

from __future__ import annotations

import secrets

import gmpy2
import pytest

from bench.bench_baseline_prims import MODEXP, gt_pow, prime_of_bits

ark = pytest.importorskip("py_arkworks_bls12381")


@pytest.mark.parametrize("bits", sorted({b for _, b, _ in MODEXP}))
def test_prime_of_bits_exact_size_and_reproducible(bits):
    p = prime_of_bits(bits)
    assert p.bit_length() == bits and gmpy2.is_prime(p) and p == prime_of_bits(bits)


def test_gt_pow_matches_pairing_bilinearity():
    G1, G2, GT, Scalar = ark.G1Point, ark.G2Point, ark.GT, ark.Scalar
    g1, g2 = G1(), G2()
    base = GT.pairing(g1, g2)
    for _ in range(3):
        k = secrets.randbits(250) | 1
        expected = GT.pairing(g1 * Scalar.from_le_bytes_mod_order(k.to_bytes(32, "little")), g2)
        assert gt_pow(base, k) == expected
    assert gt_pow(base, 1) == base


def test_pairing_is_bilinear():
    a, b = ark.Scalar(7), ark.Scalar(11)
    g1, g2 = ark.G1Point(), ark.G2Point()
    assert ark.GT.pairing(g1 * a, g2 * b) == ark.GT.pairing(g1 * b, g2 * a)
