"""Negative tests (README: Tests): every case must be rejected."""

import dataclasses
import random
import secrets

import pytest

from psoosc import ec, scheme
from psoosc.msk import EmulatedKeySource, MskError, MskTamperedError
from psoosc.rsu import Outcome

from conftest import make_batch


@pytest.fixture
def setup1(world):
    rsu = world.add_rsu()
    v = world.add_vehicle()
    ct = v.signcrypt(world.msg(), rsu.ID_rsu)
    return world, rsu, v, ct


def _flip(b: bytes, i: int = 0) -> bytes:
    return b[:i] + bytes([b[i] ^ 0x01]) + b[i + 1:]


def _one(rsu, ct):
    [v] = rsu.unsigncrypt([ct])
    return v.outcome


# ----------------------------------------------------------------- tampering

def test_tampered_delta(setup1):
    _, rsu, _, ct = setup1
    assert _one(rsu, dataclasses.replace(ct, delta=_flip(ct.delta, 50))) is Outcome.INVALID


def test_tampered_beta(setup1):
    _, rsu, _, ct = setup1
    assert _one(rsu, dataclasses.replace(ct, beta=(ct.beta + 1) % ec.q)) is Outcome.INVALID


def test_tampered_M(setup1):
    _, rsu, _, ct = setup1
    bad = dataclasses.replace(ct, M_v=ec.add(ct.M_v, ec.G))
    assert _one(rsu, bad) is Outcome.INVALID


def test_tampered_M_bytes_not_on_curve(setup1):
    _, rsu, _, ct = setup1
    wire = ct.to_bytes()
    off = 16 + 100 + 32  # start of M_v
    bad = wire[:off] + b"\x02" + b"\xff" * 32 + wire[off + 33:]
    assert _one(rsu, bad) is Outcome.MALFORMED


def test_tampered_pid_unknown(setup1):
    _, rsu, _, ct = setup1
    assert _one(rsu, dataclasses.replace(ct, PID=_flip(ct.PID))) is Outcome.UNKNOWN_PID


def test_tampered_pid_other_vehicle(setup1):
    world, rsu, _, ct = setup1
    other = world.add_vehicle()
    assert _one(rsu, dataclasses.replace(ct, PID=other.PID)) is Outcome.INVALID


def test_tampered_ts(setup1):
    _, rsu, _, ct = setup1
    assert _one(rsu, dataclasses.replace(ct, Ts=ct.Ts - 1)) is Outcome.INVALID  # still fresh


# ----------------------------------------------------------- freshness / replay

def test_replay_within_window(setup1):
    world, rsu, _, ct = setup1
    wire = ct.to_bytes()
    assert _one(rsu, wire) is Outcome.ACCEPT
    world.clock.t += 500
    assert _one(rsu, wire) is Outcome.REPLAY


def test_replay_inside_one_batch(setup1):
    _, rsu, _, ct = setup1
    out = rsu.unsigncrypt([ct, ct])
    assert [x.outcome for x in out] == [Outcome.ACCEPT, Outcome.REPLAY]


def test_replay_after_window_is_stale(setup1):
    world, rsu, _, ct = setup1
    assert _one(rsu, ct) is Outcome.ACCEPT
    world.clock.t += rsu.delta_T_ms + 1
    assert _one(rsu, ct) is Outcome.STALE


def test_stale_and_future_ts(world):
    rsu = world.add_rsu()
    v = world.add_vehicle()
    old = v.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - rsu.delta_T_ms - 1)
    future = v.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() + rsu.delta_T_ms + 1)
    edge = v.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - rsu.delta_T_ms)
    assert [x.outcome for x in rsu.unsigncrypt([old, future, edge])] == \
        [Outcome.STALE, Outcome.STALE, Outcome.ACCEPT]


def test_rejected_ct_not_added_to_replay_cache(setup1):
    _, rsu, _, ct = setup1
    assert _one(rsu, dataclasses.replace(ct, delta=_flip(ct.delta))) is Outcome.INVALID
    assert _one(rsu, ct) is Outcome.ACCEPT


# ------------------------------------------------------------ ledger status

def test_revoked_pid(setup1):
    world, rsu, v, ct = setup1
    world.rta.revoke(v.PID)
    assert _one(rsu, ct) is Outcome.REVOKED


def test_unknown_pid(world):
    """A vehicle that never published its keys (RG3 not completed) is unknown to the RSU."""
    from psoosc.vehicle import Vehicle
    rsu = world.add_rsu()
    v = Vehicle(secrets.token_bytes(16), world.params, world.directory, clock=world.clock)
    resp = world.rta.register_vehicle(v.make_request())
    v.mu_v, v.R_v = resp.mu, resp.R  # keys issued but never written to the ledger
    assert _one(rsu, v.signcrypt(world.msg(), rsu.ID_rsu)) is Outcome.UNKNOWN_PID


def test_wrong_rsu_key(world):
    rsu_a, rsu_b = world.add_rsu(), world.add_rsu()
    v = world.add_vehicle()
    ct = v.signcrypt(world.msg(), rsu_a.ID_rsu)
    [verdict] = rsu_b.unsigncrypt([ct])
    assert verdict.outcome is Outcome.INVALID and verdict.m is None
    [verdict] = rsu_b.unsigncrypt_individual([ct])
    assert verdict.outcome is Outcome.INVALID


# ------------------------------------------------------------- msk protection

# Helper data = sketch || extractor seed (16 B). tau_TA: sketch 32 B (seed at bytes 32-47);
# B_TA: sketch 192 B (seed at bytes 192-207). Byte 3 is in the sketch, bytes 40 / 200 in the seed. Any change alters T_TA or A_TA, so either the next fuzzy-extractor stage
# cannot decode (MskRecoveryError) or the ch_TA check fails (MskTamperedError); both are MskError.
@pytest.mark.parametrize("field,byte", [("D_TA", 3), ("ch_TA", 3), ("tau_TA", 3), ("tau_TA", 40),
                                        ("B_TA", 3), ("B_TA", 200)])
def test_altered_msk_record(world, field, byte):
    from psoosc.vehicle import Vehicle
    rec = world.rta.record
    world.rta.record = dataclasses.replace(rec, **{field: _flip(getattr(rec, field), byte)})
    v = Vehicle(secrets.token_bytes(16), world.params, world.directory)
    expected = MskTamperedError if field in ("D_TA", "ch_TA") else MskError
    with pytest.raises(expected):
        world.rta.register_vehicle(v.make_request())
    with pytest.raises(expected):
        scheme.recover_msk(world.rta.record, world.rta._source)


def test_wrong_physical_source(world):
    """A different (person, token, device) cannot recover s."""
    with pytest.raises(MskError):
        scheme.recover_msk(world.rta.record, EmulatedKeySource())


# ------------------------------------------------------------ batch with invalid

def _corrupt(ct):
    return dataclasses.replace(ct, beta=(ct.beta + 1) % ec.q)


@pytest.mark.parametrize("n", [2, 10, 100])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_batch_one_invalid_located_by_us4(world, n, seed):
    rsu_lit = world.add_rsu(us4_variant="literal")
    msgs, cts = make_batch(world, rsu_lit, n)
    bad = random.Random(seed * 1000 + n).randrange(n)
    cts[bad] = _corrupt(cts[bad])

    # Same ciphertexts, both US4 variants, on fresh RSU state (same keys -> share replay-free view).
    rsu_sc = type(rsu_lit)(rsu_lit.ID_rsu, world.params, world.directory, clock=world.clock,
                           us4_variant="shortcut")
    rsu_sc.x_rsu, rsu_sc.X_rsu, rsu_sc.mu_rsu, rsu_sc.R_rsu = (
        rsu_lit.x_rsu, rsu_lit.X_rsu, rsu_lit.mu_rsu, rsu_lit.R_rsu)

    out_lit = rsu_lit.unsigncrypt(cts)
    out_sc = rsu_sc.unsigncrypt(cts)
    for out in (out_lit, out_sc):
        assert [i for i, x in enumerate(out) if x.outcome is Outcome.INVALID] == [bad]
        assert all(out[i].accepted and out[i].m == msgs[i] for i in range(n) if i != bad)
    assert rsu_lit.last_search.invalid == rsu_sc.last_search.invalid == [bad]
    lit_cost = rsu_lit.last_search.batch_checks + rsu_lit.last_search.individual_checks
    sc_cost = rsu_sc.last_search.batch_checks + rsu_sc.last_search.individual_checks
    assert sc_cost <= lit_cost


@pytest.mark.parametrize("n,bad", [(10, [0, 9]), (100, [3, 4, 77]), (7, list(range(7)))])
def test_batch_multiple_invalid_both_variants(world, n, bad):
    rsu = world.add_rsu()
    _, cts = make_batch(world, rsu, n)
    for i in bad:
        cts[i] = _corrupt(cts[i])
    inv_rsu = scheme.rsu_key_inverse(rsu.mu_rsu, rsu.x_rsu)
    items = []
    for ct in cts:
        e = world.directory.lookup_vehicle(ct.PID)
        items.append(scheme.prepare(ct, e.X, e.R, e.h, inv_rsu)[1])
    assert not scheme.batch_check(items, world.params.P_pub)
    lit = scheme.locate_invalid(items, world.params.P_pub, "literal")
    sc = scheme.locate_invalid(items, world.params.P_pub, "shortcut")
    assert lit.invalid == sc.invalid == bad
    out = rsu.unsigncrypt(cts)
    assert [i for i, x in enumerate(out) if not x.accepted] == bad


def test_us4_rejects_unknown_variant(world):
    with pytest.raises(ValueError):
        scheme.locate_invalid([], world.params.P_pub, "binary")


# ------------------------------------------------ known property (not a failure)

def test_known_property_plain_sum_check_accepts_cancelling_errors(world):
    """KNOWN PROPERTY of US3 as written in the paper — documented, not a test failure.

    US3 checks only the SUM of the beta_i. Two ciphertexts whose errors cancel,
    beta_1 + e and beta_2 - e, are each invalid, yet the batch check accepts both.
    Individual verification (D7 baseline) rejects both. See DEVIATIONS.md,
    "Notes for the authors". (Standard fix in the literature: small random
    exponents in the batch equation; not applied, since US3 is implemented as written.)
    """
    rsu = world.add_rsu()
    msgs, cts = make_batch(world, rsu, 4)
    e = ec.rand_scalar()
    cts[1] = dataclasses.replace(cts[1], beta=(cts[1].beta + e) % ec.q)
    cts[2] = dataclasses.replace(cts[2], beta=(cts[2].beta - e) % ec.q)

    # Individual verification rejects both tampered ciphertexts (rejected ones are not
    # added to the replay cache, so they can be submitted again below).
    indiv = rsu.unsigncrypt_individual(cts)
    assert [x.outcome for x in indiv] == [Outcome.ACCEPT, Outcome.INVALID, Outcome.INVALID, Outcome.ACCEPT]

    # The plain sum check (US3) accepts the pair, and so US4 is never triggered.
    batch = rsu.unsigncrypt([cts[1], cts[2]])
    assert all(x.accepted for x in batch)
    assert rsu.last_search is None
