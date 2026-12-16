"""ec / hashes / encoding (D4, D5)."""

import secrets

import pytest

from psoosc import ec
from psoosc.encoding import (Ciphertext, DecodeError, PartialKeyResponse, RG1Request, RG4Request,
                             cat, dec_scalar, enc_scalar, xor)
from psoosc.hashes import H1, H2, H3, H4, H5, H6


def test_group_basics():
    assert ec.mul_G(ec.q).is_point_at_infinity()
    k = ec.rand_scalar()
    assert ec.mul_G(k) == ec.mul(k, ec.G)
    a, b = ec.rand_scalar(), ec.rand_scalar()
    assert ec.add(ec.mul_G(a), ec.mul_G(b)) == ec.mul_G(a + b)
    assert ec.mul_mod(a, ec.inv(a)) == 1


def test_add_does_not_mutate_inputs():
    A = ec.mul_G(3)
    A_copy = ec.decompress(ec.compress(A))
    ec.add(A, ec.G)
    assert A == A_copy


def test_point_compression_roundtrip_and_validation():
    for _ in range(20):
        Q = ec.mul_G(ec.rand_scalar())
        b = ec.compress(Q)
        assert len(b) == 33 and ec.decompress(b) == Q
    with pytest.raises(ec.PointDecodeError):
        ec.decompress(b"\x02" + b"\xff" * 32)       # x >= p / not on curve
    with pytest.raises(ec.PointDecodeError):
        ec.decompress(b"\x04" + b"\x00" * 32)       # wrong prefix
    with pytest.raises(ec.PointDecodeError):
        ec.decompress(b"\x02" + b"\x00" * 31)       # wrong length
    with pytest.raises(ValueError):
        ec.compress(ec.INFINITY)


def test_hash_lengths_and_domain_separation():
    d = b"same input"
    Q = ec.mul_G(5)
    assert len(H1(d)) == 32 and len(H2(d)) == 32 and H1(d) != H2(d)
    assert len(H3(Q)) == 16 and len(H5(Q, 100)) == 100
    assert H3(Q) != H5(Q, 16)
    assert 0 < H4(d) < ec.q and 0 < H6(d) < ec.q and H4(d) != H6(d)
    assert len(H5(Q, 7)) == 7  # |m| configurable


def test_cat_is_unambiguous():
    assert cat(b"a", b"bc") != cat(b"ab", b"c")
    assert cat(b"ab") == b"\x00\x02ab"


def test_scalar_encoding():
    assert dec_scalar(enc_scalar(ec.q - 1)) == ec.q - 1
    with pytest.raises(DecodeError):
        dec_scalar(ec.q.to_bytes(32, "big"))
    with pytest.raises(DecodeError):
        dec_scalar(bytes(32))
    assert dec_scalar(bytes(32), nonzero=False) == 0


def test_xor():
    a, b = secrets.token_bytes(16), secrets.token_bytes(16)
    assert xor(xor(a, b), b) == a
    with pytest.raises(ValueError):
        xor(a, b[:-1])


def test_wire_sizes_and_roundtrip():
    Q = ec.mul_G(ec.rand_scalar())
    pid = secrets.token_bytes(16)
    assert len(RG1Request(pid, Q).to_bytes()) == 49
    assert len(RG4Request(Q, pid).to_bytes()) == 49
    resp = PartialKeyResponse(Q, 12345)
    assert len(resp.to_bytes()) == 65 and PartialKeyResponse.from_bytes(resp.to_bytes()) == resp
    ct = Ciphertext(pid, secrets.token_bytes(100), ec.rand_scalar(), Q, 1_765_000_000_000)
    b = ct.to_bytes()
    assert len(b) == Ciphertext.wire_size(100) == 189
    assert Ciphertext.from_bytes(b, 100) == ct
    with pytest.raises(DecodeError):
        Ciphertext.from_bytes(b[:-1], 100)
