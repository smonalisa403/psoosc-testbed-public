"""Correctness tests (README: Tests)."""

import secrets

import pytest

from psoosc import ec, scheme
from psoosc.encoding import Ciphertext
from psoosc.rsu import Outcome
from psoosc.rta import RegistrationError

from conftest import make_batch


# ------------------------------------------------------------------ Setup / msk

def test_setup_keeps_no_msk(world):
    rta = world.rta
    assert not any(isinstance(v, int) and v > 1 for v in vars(rta).values())
    r = rta.record
    assert set(vars(r)) == {"P_pub", "tau_TA", "B_TA", "ch_TA", "D_TA"}


def test_msk_recovery(world):
    s = scheme.recover_msk(world.rta.record, world.rta._source)
    assert ec.mul_G(s) == world.params.P_pub


# ---------------------------------------------------------------- registration

def test_vehicle_registration_rg3(world):
    v = world.add_vehicle()
    # Eq. (1): mu_v·P == R_v + h_v·P_pub, with h_v = H4(R_v || PID || X_v)
    h_v = scheme.h_of(v.R_v, v.PID, v.X_v)
    assert ec.mul_G(v.mu_v) == ec.add(v.R_v, ec.mul(h_v, world.params.P_pub))
    e = world.directory.lookup_vehicle(v.PID)
    assert (e.X, e.R, e.h) == (v.X_v, v.R_v, h_v)


def test_rg3_rejects_bad_mu(world):
    from psoosc.encoding import PartialKeyResponse
    from psoosc.vehicle import Vehicle
    v = Vehicle(secrets.token_bytes(16), world.params, world.directory)
    resp = world.rta.register_vehicle(v.make_request())
    with pytest.raises(RegistrationError):
        v.finish_registration(PartialKeyResponse(resp.R, (resp.mu + 1) % ec.q))


def test_second_pseudonym_for_same_rid_accepted(world):
    """D9: a registered, non-revoked RID may get another pseudonym (fresh key pair)."""
    from psoosc.vehicle import Vehicle
    RID = secrets.token_bytes(16)
    v1 = Vehicle(RID, world.params, world.directory)
    v1.finish_registration(world.rta.register_vehicle(v1.make_request()))
    v2 = Vehicle(RID, world.params, world.directory)
    v2.finish_registration(world.rta.register_vehicle(v2.make_request()))
    assert v1.PID != v2.PID and v1.X_v != v2.X_v
    rec = world.rta.index.record(RID)
    assert [p for p, _ in rec.pseudonyms] == [v1.PID, v2.PID] and not rec.revoked


def test_revoked_rid_rejected(world):
    """D9: RG2 rejects a vehicle whose RID is revoked."""
    from psoosc.vehicle import Vehicle
    v1 = world.add_vehicle()
    world.rta.revoke(v1.PID)
    v2 = Vehicle(v1.RID, world.params, world.directory)
    with pytest.raises(RegistrationError, match="revoked"):
        world.rta.register_vehicle(v2.make_request())


def test_rsu_registration_and_d1_consistency(world):
    rsu = world.add_rsu()
    P_pub = world.params.P_pub
    # RTA side used h_rsu = H4(R_rsu || ID_rsu || X_rsu); RG4 check passes with it ...
    assert scheme.verify_partial_key(rsu.mu_rsu, rsu.R_rsu, rsu.ID_rsu, rsu.X_rsu, P_pub)
    # ... and the vehicle's Off-Sign key with the same order equals (x_rsu + mu_rsu)·P (D1/D2).
    Q = scheme.rsu_composite_key(rsu.X_rsu, rsu.R_rsu, rsu.ID_rsu, P_pub)
    assert Q == ec.mul_G(rsu.x_rsu + rsu.mu_rsu)
    # The original draft's order H4(ID || X || R) does NOT give that key.
    from psoosc.encoding import cat, enc_point
    from psoosc.hashes import H4
    h_old = H4(cat(rsu.ID_rsu, enc_point(rsu.X_rsu), enc_point(rsu.R_rsu)))
    assert ec.add(rsu.X_rsu, rsu.R_rsu, ec.mul(h_old, P_pub)) != Q


# ------------------------------------------------------------------- tracing

def test_trace_recovers_rid(world):
    vs = [world.add_vehicle() for _ in range(3)]
    for v in vs:
        assert world.rta.trace(v.PID) == v.RID
        assert v.PID != v.RID


# --------------------------------------------------------------- round trip

@pytest.mark.parametrize("v_mode", ["faithful", "optimized"])
@pytest.mark.parametrize("r_mode", ["faithful", "optimized"])
def test_roundtrip_and_mode_interop(world, v_mode, r_mode):
    """Offline -> online -> unsigncrypt; all four D6 mode combinations interoperate."""
    rsu = world.add_rsu(mode=r_mode)
    v = world.add_vehicle(mode=v_mode)
    m = world.msg()
    token = v.offline(rsu.ID_rsu)
    ct = v.online(m, token)
    wire = ct.to_bytes()
    assert len(wire) == 189
    [verdict] = rsu.unsigncrypt([wire])
    assert verdict.outcome is Outcome.ACCEPT and verdict.m == m and verdict.PID == v.PID
    # Individual-verification path, second message.
    m2 = world.msg()
    [verdict] = rsu.unsigncrypt_individual([v.signcrypt(m2, rsu.ID_rsu).to_bytes()])
    assert verdict.outcome is Outcome.ACCEPT and verdict.m == m2


def test_l_recovery_correctness(world):
    """Correctness 1): (x_rsu + mu_rsu)^{-1}·M_v == L_v."""
    rsu = world.add_rsu()
    v = world.add_vehicle()
    tok = v.offline(rsu.ID_rsu)
    assert scheme.recover_L(tok.M_v, scheme.rsu_key_inverse(rsu.mu_rsu, rsu.x_rsu)) == tok.L_v


def test_offline_pool(world):
    rsu = world.add_rsu()
    v = world.add_vehicle(mode="optimized")
    v.precompute(rsu.ID_rsu, 5)
    assert v.pool_size(rsu.ID_rsu) == 5
    cts = [v.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - i) for i in range(5)]
    assert v.pool_size(rsu.ID_rsu) == 0
    assert len({c.M_v.xy for c in cts}) == 5  # each token used once
    assert all(x.accepted for x in rsu.unsigncrypt(cts))


# ------------------------------------------------------------ batch verify

@pytest.mark.parametrize("n", [1, 2, 10, 100])
def test_batch_verify(world, n):
    rsu = world.add_rsu()
    msgs, cts = make_batch(world, rsu, n)
    out = rsu.unsigncrypt([c.to_bytes() for c in cts])
    assert [x.outcome for x in out] == [Outcome.ACCEPT] * n
    assert [x.m for x in out] == msgs
    assert rsu.last_search is None  # US3 passed, US4 not needed


@pytest.mark.parametrize("n", [1, 10])
def test_individual_matches_batch(world, n):
    rsu = world.add_rsu()
    msgs, cts = make_batch(world, rsu, n)
    out = rsu.unsigncrypt_individual(cts)
    assert all(x.accepted for x in out) and [x.m for x in out] == msgs


def test_configurable_message_length():
    from psoosc.pseudonym import LedgerDirectory
    from psoosc.rsu import RSU
    from psoosc.rta import make_system
    from psoosc.vehicle import Vehicle
    rta, registry, d = make_system(msg_len=32)
    rsu = RSU(secrets.token_bytes(16), rta.params, LedgerDirectory(registry, rta))
    rsu.finish_registration(rta.register_rsu(rsu.make_request()))
    v = Vehicle(secrets.token_bytes(16), rta.params, d)
    v.finish_registration(rta.register_vehicle(v.make_request()))
    m = secrets.token_bytes(32)
    wire = v.signcrypt(m, rsu.ID_rsu).to_bytes()
    assert len(wire) == 89 + 32
    assert rsu.unsigncrypt([wire])[0].m == m
