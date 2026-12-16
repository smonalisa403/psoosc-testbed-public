"""D6b and D6c (optimized mode only).

D6b: compress(L_v) and H5(L_v) are precomputed offline and stored in the token.
D6c: the encodings of PID, X_v, R_v (cat(PID, X_v, R_v)) are cached after registration.
The equations are unchanged, so ciphertexts must be bit-identical and interoperable."""

import dataclasses

import pytest

from psoosc import ec, scheme
from psoosc.encoding import cat, enc_point, enc_ts
from psoosc.hashes import H5, H5_enc


def test_h5_enc_equals_h5():
    for _ in range(10):
        Q = ec.mul_G(ec.rand_scalar())
        assert H5_enc(enc_point(Q), 100) == H5(Q, 100)


def test_precomputed_token_gives_identical_ciphertext(world):
    rsu = world.add_rsu()
    v = world.add_vehicle("faithful")
    plain = v.offline(rsu.ID_rsu)
    assert plain.mask is None and plain.L_enc is None  # faithful mode is unchanged
    pre = scheme.precompute_online_inputs(plain, world.params.msg_len)
    assert pre.L_enc == enc_point(plain.L_v) and pre.mask == H5(plain.L_v, world.params.msg_len)
    m, Ts = world.msg(), world.clock()
    sk_sum = (v.mu_v + v.x_v) % ec.q
    a = scheme.on_signcrypt(m, plain, v.PID, v.X_v, v.R_v, sk_sum, Ts)
    b = scheme.on_signcrypt(m, pre, v.PID, v.X_v, v.R_v, sk_sum, Ts)
    assert a == b and a.to_bytes() == b.to_bytes()


def test_identity_block_splits_the_h6_input(world):
    v = world.add_vehicle("faithful")
    m, L = world.msg(), ec.mul_G(ec.rand_scalar())
    Ts = world.clock()
    full = cat(m, v.PID, enc_point(v.X_v), enc_point(v.R_v), enc_point(L), enc_ts(Ts))
    assert cat(m) + scheme.identity_block(v.PID, v.X_v, v.R_v) + cat(enc_point(L), enc_ts(Ts)) == full
    assert scheme.alpha_of_cached(m, scheme.identity_block(v.PID, v.X_v, v.R_v), enc_point(L), Ts) \
        == scheme.alpha_of(m, v.PID, v.X_v, v.R_v, L, Ts)


def test_optimized_vehicle_matches_faithful_equations_bit_for_bit(world):
    """The optimized vehicle (D6, D6b, D6c) and the IV-D equations as written give the same γ."""
    rsu = world.add_rsu()
    v = world.add_vehicle("optimized")
    for i in range(5):
        tok = v.offline(rsu.ID_rsu)
        assert tok.mask is not None and tok.L_enc is not None
        plain = dataclasses.replace(tok, mask=None, L_enc=None)
        m, Ts = world.msg(), world.clock() - i
        got = v.online(m, tok, Ts)
        ref = scheme.on_signcrypt(m, plain, v.PID, v.X_v, v.R_v, (v.mu_v + v.x_v) % ec.q, Ts)
        assert got.to_bytes() == ref.to_bytes()


@pytest.mark.parametrize("use_mask", [False, True])
@pytest.mark.parametrize("use_id_block", [False, True])
def test_every_combination_of_cached_values_is_identical(world, use_mask, use_id_block):
    rsu = world.add_rsu()
    v = world.add_vehicle("faithful")
    plain = v.offline(rsu.ID_rsu)
    tok = scheme.precompute_online_inputs(plain, world.params.msg_len) if use_mask else plain
    idb = scheme.identity_block(v.PID, v.X_v, v.R_v) if use_id_block else None
    m, Ts, sk = world.msg(), world.clock(), (v.mu_v + v.x_v) % ec.q
    ref = scheme.on_signcrypt(m, plain, v.PID, v.X_v, v.R_v, sk, Ts)
    assert scheme.on_signcrypt(m, tok, v.PID, v.X_v, v.R_v, sk, Ts, id_block=idb) == ref


@pytest.mark.parametrize("sender", ["faithful", "optimized"])
@pytest.mark.parametrize("receiver", ["faithful", "optimized"])
def test_modes_interoperate_with_d6b(world, sender, receiver):
    rsu = world.add_rsu(mode=receiver)
    vs = [world.add_vehicle(sender) for _ in range(3)]
    if sender == "optimized":
        assert vs[0].offline(rsu.ID_rsu).mask is not None
    msgs = [world.msg() for _ in range(6)]
    cts = [vs[i % 3].signcrypt(m, rsu.ID_rsu, Ts=world.clock() - i) for i, m in enumerate(msgs)]
    out = rsu.unsigncrypt([c.to_bytes() for c in cts])
    assert all(o.accepted for o in out)
    assert [o.m for o in out] == msgs
    # a mixed batch from both modes is accepted too
    other = world.add_vehicle("faithful" if sender == "optimized" else "optimized")
    mixed = [vs[0].signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - 10),
             other.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - 11)]
    assert all(o.accepted for o in rsu.unsigncrypt(mixed))


@pytest.mark.parametrize("field", ["delta", "beta", "M_v", "Ts", "PID"])
def test_optimized_ciphertext_tamper_still_rejected(world, field):
    rsu = world.add_rsu()
    v = world.add_vehicle("optimized")
    other = world.add_vehicle("optimized")
    ct = v.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock())
    tampered = {
        "delta": bytes([ct.delta[0] ^ 1]) + ct.delta[1:],
        "beta": (ct.beta + 1) % ec.q,
        "M_v": ec.add(ct.M_v, ec.G),
        "Ts": ct.Ts - 1,
        "PID": other.PID,           # a registered PID of another vehicle
    }
    bad = dataclasses.replace(ct, **{field: tampered[field]})
    assert not rsu.unsigncrypt([bad])[0].accepted
    assert rsu.unsigncrypt([ct])[0].accepted  # the genuine one still passes


def test_precomputed_mask_length_must_match(world):
    rsu = world.add_rsu()
    v = world.add_vehicle("optimized")
    tok = v.offline(rsu.ID_rsu)
    with pytest.raises(ValueError):
        scheme.on_signcrypt(b"x" * (world.params.msg_len + 1), tok, v.PID, v.X_v, v.R_v,
                            (v.mu_v + v.x_v) % ec.q, world.clock())
