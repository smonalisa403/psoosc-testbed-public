"""BCH code (psoosc/bch.py) and code-offset fuzzy extractor (psoosc/fuzzy.py)."""

import random
import secrets

import pytest

from psoosc.bch import BCH, BCHDecodeError, default_code
from psoosc.fuzzy import FGen, FRep, puf_code


def _errors(rng, n, w):
    e = 0
    for p in rng.sample(range(n), w):
        e |= 1 << p
    return e


def test_default_parameters():
    c = default_code()
    # BCH(511, 295) over GF(2^9): deg g = 216, true t = 26; shortened to (256, 40, 26)
    assert (c.n_full, c.k_full, c.n_minus_k) == (511, 295, 216)
    assert (c.n, c.k, c.t) == (256, 40, 26)
    assert c.g.bit_length() - 1 == 216 and c.g & 1


def test_generator_divides_x_n_minus_1():
    c = default_code()
    from psoosc.bch import _clmod
    assert _clmod((1 << 511) | 1, c.g) == 0


@pytest.mark.parametrize("m,t,n,k", [(4, 2, 15, 7), (5, 3, 31, 16), (6, 3, 63, 45)])
def test_small_codes_match_tables(m, t, n, k):
    c = BCH(m=m, t_design=t, n=n)
    assert (c.k, c.t) == (k, t)


def test_encode_is_systematic_codeword():
    c, rng = default_code(), random.Random(1)
    for _ in range(200):
        msg = rng.getrandbits(c.k)
        cw = c.encode(msg)
        assert c.is_codeword(cw) and cw >> c.n_minus_k == msg and cw >> c.n == 0


def test_corrects_up_to_t_errors():
    c, rng = default_code(), random.Random(2)
    for w in range(c.t + 1):
        for _ in range(60):
            cw = c.encode(rng.getrandbits(c.k))
            assert c.decode(cw ^ _errors(rng, c.n, w)) == cw


def test_beyond_t_never_returns_the_sent_codeword_silently():
    """More than t errors: decoding fails, or returns a *different* codeword (miscorrection)."""
    c, rng = default_code(), random.Random(3)
    for _ in range(300):
        cw = c.encode(rng.getrandbits(c.k))
        try:
            d = c.decode(cw ^ _errors(rng, c.n, rng.randrange(c.t + 1, 80)))
        except BCHDecodeError:
            continue
        assert c.is_codeword(d) and d != cw


def test_errors_in_shortened_region_rejected():
    c = default_code()
    with pytest.raises(ValueError):
        c.decode(1 << c.n)


def test_fuzzy_extractor_tolerance():
    rng = random.Random(4)
    w = secrets.token_bytes(32)
    R, P = FGen(w)
    assert len(R) == 32 and len(P) == 48 and FRep(w, P) == R
    wi = int.from_bytes(w, "big")
    for k in (1, 10, 26):
        assert FRep((wi ^ _errors(rng, 256, k)).to_bytes(32, "big"), P) == R
    R2, P2 = FGen(w)
    assert P2 != P and R2 != R  # fresh randomness each FGen


def test_fuzzy_extractor_far_input_or_tampered_helper():
    w = secrets.token_bytes(32)
    R, P = FGen(w)
    for bad_w, bad_P in ((secrets.token_bytes(32), P),
                         (w, P[:3] + bytes([P[3] ^ 1]) + P[4:]),     # sketch
                         (w, P[:40] + bytes([P[40] ^ 1]) + P[41:])):  # seed
        try:
            assert FRep(bad_w, bad_P) != R
        except BCHDecodeError:
            pass


# ------------------------------------------------------------------ PUF-stage concatenated code

def test_puf_code_parameters():
    c = puf_code()
    assert (c.r, c.n, c.k, c.t_outer) == (3, 1533, 421, 10)
    assert (c.outer.n, c.outer.k, c.outer.n_minus_k) == (511, 421, 90)


def test_puf_code_corrects_noise_and_bad_triples():
    c, rng = puf_code(), random.Random(5)
    for _ in range(100):
        cw = c.encode(rng.getrandbits(c.k))
        assert c.decode(cw ^ _errors(rng, c.n, 21)) == cw          # any <= 21 bit errors
        e = 0
        for j in rng.sample(range(c.outer.n), 10):                 # 10 triples, 2 or 3 flips each
            for b in rng.sample(range(3), rng.choice((2, 3))):
                e |= 1 << (3 * j + b)
        assert c.decode(cw ^ e) == cw


def test_puf_code_beyond_capability():
    """11+ wrong majorities: decoding fails or returns a different codeword."""
    c, rng = puf_code(), random.Random(6)
    for _ in range(100):
        cw = c.encode(rng.getrandbits(c.k))
        e = 0
        for j in rng.sample(range(c.outer.n), rng.randrange(11, 40)):
            e |= 0b11 << (3 * j)
        try:
            assert c.decode(cw ^ e) != cw
        except BCHDecodeError:
            pass


def test_fuzzy_extractor_on_puf_code():
    c = puf_code()
    w = (int.from_bytes(secrets.token_bytes(192), "big") >> 3).to_bytes(192, "big")
    R, P = FGen(w, c)
    assert len(P) == 192 + 16 and FRep(w, P, c) == R
    noisy = int.from_bytes(w, "big") ^ _errors(random.Random(7), c.n, 46)   # ~3 % of 1533
    try:
        assert FRep(noisy.to_bytes(192, "big"), P, c) == R
    except BCHDecodeError:
        pytest.fail("3 % noise should decode")
