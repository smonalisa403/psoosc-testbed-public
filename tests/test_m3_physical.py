"""M3: emulated cancelable biometric, noisy PUF and the msk protection built on them
(paper Sections IV-A/IV-B, docs/DEVIATIONS.md D3, README: Emulated physical-security components, README: Tests)."""

import math
import pickle

import numpy as np
import pytest

from psoosc import ec, scheme
from psoosc.biometric import CancelableTemplate, SyntheticFeatureSource
from psoosc.msk import EmulatedKeySource, MskError
from psoosc.puf import EmulatedPUF


def _hd(a: bytes, b: bytes) -> int:
    return bin(int.from_bytes(a, "big") ^ int.from_bytes(b, "big")).count("1")


@pytest.fixture
def rng():
    return np.random.default_rng(20261208)


# ------------------------------------------------------------------ biometric

def test_template_deterministic_and_cancelable(rng):
    f = SyntheticFeatureSource(rng=rng).enrolment()
    t = CancelableTemplate(b"token-1")
    assert t(f) == CancelableTemplate(b"token-1")(f) and len(t(f)) == 32
    d = _hd(t(f), t.revoked()(f))
    assert 90 < d < 166  # a new token gives an unrelated template (~128 of 256 bits)


def test_template_ber_matches_arctan(rng):
    sigma = 0.2
    errs = []
    for _ in range(40):
        src, t = SyntheticFeatureSource(sigma=sigma, rng=rng), CancelableTemplate()
        b = t(src.enrolment())
        errs += [_hd(b, t(src.reading())) for _ in range(20)]
    assert abs(np.mean(errs) / 256 - math.atan(sigma) / math.pi) < 0.01


def test_different_people_templates_unrelated(rng):
    t = CancelableTemplate()
    a, b = SyntheticFeatureSource(rng=rng), SyntheticFeatureSource(rng=rng)
    assert 90 < _hd(t(a.enrolment()), t(b.enrolment())) < 166


# ------------------------------------------------------------------ PUF

def test_puf_noise_and_devices(rng):
    p0 = EmulatedPUF(p_noise=0, rng=rng)
    assert p0(b"c") == p0(b"c")
    p = EmulatedPUF(p_noise=0.03, rng=rng)
    ref = p.ideal(b"c")
    assert p.response_bits == 1533 and len(ref) == 192 and int.from_bytes(ref, "big") >> 1533 == 0
    assert abs(np.mean([_hd(ref, p(b"c")) for _ in range(500)]) / 1533 - 0.03) < 0.003
    assert all(int.from_bytes(p(b"c"), "big") >> 1533 == 0 for _ in range(20))
    assert _hd(p.enroll_response(b"c"), ref) <= 3
    assert 1533 * 0.45 < _hd(ref, EmulatedPUF(rng=rng).ideal(b"c")) < 1533 * 0.55


def test_puf_secret_not_exposed(rng):
    p = EmulatedPUF(rng=rng)
    public = {k: v for k, v in vars(p).items() if not k.startswith("_EmulatedPUF__")}
    assert not any(isinstance(v, bytes) and len(v) == 32 for v in public.values())
    assert "secret" not in repr(p)
    with pytest.raises(TypeError):
        pickle.dumps(p)


# ------------------------------------------------------------------ msk protection (Section 6)

def _protected(rng, **kw):
    src = EmulatedKeySource(rng=rng, **kw)
    params, record = scheme.setup(src)
    return src, params, record


def test_wrong_biometric_rejected(rng):
    """Another person's reading (even with the stolen token) and a revoked token fail."""
    src, _, rec = _protected(rng)
    other_person = EmulatedKeySource(SyntheticFeatureSource(rng=rng), src.template, src.puf)
    revoked_token = EmulatedKeySource(src.features, src.template.revoked(), src.puf)
    for bad in (other_person, revoked_token):
        for _ in range(20):
            with pytest.raises(MskError):
                scheme.recover_msk(rec, bad)


def test_wrong_puf_device_rejected(rng):
    """The right biometric on a different PUF device fails."""
    src, _, rec = _protected(rng)
    other_device = EmulatedKeySource(src.features, src.template, EmulatedPUF(rng=rng))
    for _ in range(20):
        with pytest.raises(MskError):
            scheme.recover_msk(rec, other_device)


def test_msk_recovery_under_noise(rng):
    """sigma = 0.1 and p_noise = 0.03 (defaults): every recovery returns s."""
    for _ in range(10):
        src, params, rec = _protected(rng, sigma=0.1, p_noise=0.03)
        for _ in range(20):
            assert ec.mul_G(scheme.recover_msk(rec, src)) == params.P_pub


def test_rta_uses_emulated_source_by_default(world):
    assert isinstance(world.rta._source, EmulatedKeySource)
    assert world.rta.trace(world.add_vehicle().PID)
