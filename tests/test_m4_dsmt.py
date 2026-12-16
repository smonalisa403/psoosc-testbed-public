"""M4: DSMT, hash-chained ledger and IV-F pseudonym management (paper Section IV-F, README: Tests; D9, D10)."""

from __future__ import annotations

import secrets

import pytest

from psoosc import dsmt, ec
from psoosc.directory import Status
from psoosc.ledger import ChainError, RegPseudonymTx, RevokeTx, SQLiteLedger
from psoosc.pseudonym import LedgerDirectory, LocalRegistry, RegistryError, validate
from psoosc.rsu import Outcome
from psoosc.rta import RTA, RTAIndex, RegistrationError, make_system
from psoosc.vehicle import Vehicle

from conftest import FakeClock


def rand_leaf() -> bytes:
    return secrets.token_bytes(32)


# ================================================================== DSMT

def test_empty_tree_root_is_empty_subtree_hash():
    t = dsmt.DSMT()
    assert t.root == dsmt.empty_hashes(32)[32]
    assert dsmt.REVOKED != dsmt.EMPTY


@pytest.mark.parametrize("n", [1, 2, 3, 7, 8, 33])
def test_incremental_equals_bulk_build(n):
    leaves = [rand_leaf() for _ in range(n)]
    t = dsmt.DSMT()
    for i, x in enumerate(leaves):
        assert t.insert(x) == i                       # first free leaf
    assert t.root == dsmt.DSMT.from_leaves(leaves).root
    for i, x in enumerate(leaves):
        assert dsmt.verify(t.root, i, x, t.prove(i))


def test_small_tree_root_by_hand():
    t = dsmt.DSMT(depth=2)
    a, b, c = rand_leaf(), rand_leaf(), rand_leaf()
    for x in (a, b, c):
        t.insert(x)
    H = dsmt.node_hash
    assert t.root == H(H(a, b), H(c, dsmt.EMPTY))


def test_truncate_restores_root():
    t = dsmt.DSMT()
    for _ in range(5):
        t.insert(rand_leaf())
    r5 = t.root
    t.insert(rand_leaf())
    t.insert(rand_leaf())
    t.truncate(5)
    assert t.root == r5 and t.n == 5
    t.truncate(0)
    assert t.root == dsmt.empty_hashes(32)[32]


def _proof_setup():
    t = dsmt.DSMT()
    leaves = [rand_leaf() for _ in range(11)]
    for x in leaves:
        t.insert(x)
    return t, leaves


def test_proof_tampering_rejected():
    t, leaves = _proof_setup()
    i, root = 6, t.root
    p = t.prove_member(i, leaves[i])
    assert dsmt.verify(root, i, leaves[i], p)
    # flipped sibling at every level
    for lvl in range(32):
        s = list(p.siblings)
        s[lvl] = bytes([s[lvl][0] ^ 1]) + s[lvl][1:]
        assert not dsmt.verify(root, i, leaves[i], dsmt.Proof(i, tuple(s)))
    assert not dsmt.verify(root, i, leaves[5], p)                                   # wrong leaf
    assert not dsmt.verify(root, 5, leaves[i], p)                                   # wrong index
    assert not dsmt.verify(root, 5, leaves[i], dsmt.Proof(5, p.siblings))           # proof moved
    assert not dsmt.verify(root, i, leaves[i], dsmt.Proof(i, p.siblings[:-1]))      # truncated
    assert not dsmt.verify(root, i, leaves[i], dsmt.Proof(i, p.siblings + (dsmt.EMPTY,)))  # extra
    assert not dsmt.verify(root, 1 << 32, leaves[i], dsmt.Proof(1 << 32, p.siblings))   # out of range
    t.insert(rand_leaf())
    assert not dsmt.verify(t.root, i, leaves[i], p)                                 # old proof, new root
    assert not dsmt.verify(root[:31] + bytes([root[31] ^ 1]), i, leaves[i], p)      # wrong root


@pytest.mark.parametrize("compressed", [True, False])
def test_proof_serialization_round_trip(compressed):
    t, leaves = _proof_setup()
    for i in (0, 6, 10):
        p = t.prove(i)
        data = p.to_bytes(compressed)
        assert dsmt.Proof.from_bytes(data, compressed) == p
    full = t.prove(6).to_bytes(False)
    assert len(full) == 5 + 32 * 32
    # 11 leaves: at most 4 non-empty siblings -> 5 + 4 + 4·32 bytes
    assert len(t.prove(6).to_bytes(True)) <= 5 + 4 + 4 * 32


def test_proof_decode_rejects_garbage():
    t, _ = _proof_setup()
    data = t.prove(3).to_bytes(True)
    for bad in (data[:-1], data + b"\x00", data[:4]):
        with pytest.raises(dsmt.ProofDecodeError):
            dsmt.Proof.from_bytes(bad, True)


def test_revoked_and_empty_proofs():
    t, leaves = _proof_setup()
    t.update(4, dsmt.REVOKED)
    p = t.prove_revoked(4)
    assert dsmt.verify(t.root, 4, dsmt.REVOKED, p)
    assert not dsmt.verify(t.root, 4, leaves[4], p)
    with pytest.raises(ValueError):
        t.prove_revoked(3)
    # non-membership: leaf 11 (first free) and a far leaf are EMPTY
    for i in (11, 1000, (1 << 32) - 1):
        pe = t.prove_empty(i)
        assert dsmt.verify(t.root, i, dsmt.EMPTY, pe)
        assert not dsmt.verify(t.root, i, rand_leaf(), pe)
    with pytest.raises(ValueError):
        t.prove_empty(10)


# ================================================================== ledger / IV-F

def test_dsmt_register(world):
    """Register: pseudonym at the first free leaf, root updated, block appended, index stored."""
    reg = world.registry
    h0, r0 = reg.height(), reg.latest_root()
    v1 = world.add_vehicle()
    v2 = world.add_vehicle()
    e1, e2 = reg.get_entry(v1.PID), reg.get_entry(v2.PID)
    assert (e1.leaf, e2.leaf) == (0, 1)
    assert reg.height() == h0 + 2 and reg.latest_root() != r0
    head = reg.ledger.head()
    assert head.dsmt_root == reg.latest_root()
    [tx] = head.txs
    assert tx == RegPseudonymTx(v2.PID, ec.compress(v2.X_v), ec.compress(v2.R_v), 1)
    rec = world.rta.index.record(v2.RID)
    assert rec.pseudonyms == ((v2.PID, 1),) and not rec.revoked


def test_dsmt_validate_with_proof(world):
    """Validate: the RSU/vehicle checks the pseudonym's Merkle proof and status against the root."""
    v = world.add_vehicle()
    vd = world.registry.validation_data(v.PID)
    assert vd.root == world.registry.latest_root() == world.registry.ledger.head().dsmt_root
    assert validate(vd) is Status.ACTIVE
    leaf = dsmt.leaf_hash_enc(v.PID, ec.compress(v.X_v), ec.compress(v.R_v))
    assert dsmt.verify(vd.root, vd.entry.leaf, leaf, vd.proof)
    d = LedgerDirectory(world.registry)
    st, e = d.resolve(v.PID)
    assert st is Status.ACTIVE and (e.X, e.R) == (v.X_v, v.R_v)
    assert d.resolve(secrets.token_bytes(16)) == (Status.UNKNOWN, None)


def test_dsmt_revoke(world):
    """Revoke: all leaves -> H("0"), root updated, one block appended, index set removed, revoked."""
    v = world.add_vehicle()
    other = world.add_vehicle()
    reg = world.registry
    h, r = reg.height(), reg.latest_root()
    receipt = world.rta.revoke(v.PID)
    assert reg.height() == h + 1 and reg.latest_root() != r
    assert receipt.leaves == (reg.get_entry(v.PID).leaf,)
    assert reg.tree.leaf(receipt.leaves[0]) == dsmt.REVOKED
    [tx] = reg.ledger.head().txs
    assert isinstance(tx, RevokeTx) and tx.items == ((v.PID, receipt.leaves[0]),)
    rec = world.rta.index.record(v.RID)
    assert rec.revoked and rec.pseudonyms == ()
    vd = reg.validation_data(v.PID)
    assert validate(vd) is Status.REVOKED
    assert validate(reg.validation_data(other.PID)) is Status.ACTIVE
    with pytest.raises(RegistrationError):
        world.rta.revoke_vehicle(v.RID)


def test_three_pseudonyms_revoked_together(world):
    RID = secrets.token_bytes(16)
    vs = []
    for _ in range(3):
        v = Vehicle(RID, world.params, world.directory, clock=world.clock)
        v.finish_registration(world.rta.register_vehicle(v.make_request()))
        vs.append(v)
    rsu = world.add_rsu()
    cts = [v.signcrypt(world.msg(), rsu.ID_rsu) for v in vs]
    assert all(x.accepted for x in rsu.unsigncrypt(cts))    # warms the RSU cache
    h = world.registry.height()
    receipt = world.rta.revoke(vs[1].PID)                    # any PID revokes the whole vehicle
    assert world.registry.height() == h + 1                  # one block
    assert len(receipt.leaves) == 3
    assert all(world.registry.tree.leaf(i) == dsmt.REVOKED for i in receipt.leaves)
    cts = [v.signcrypt(world.msg(), rsu.ID_rsu) for v in vs]
    assert [x.outcome for x in rsu.unsigncrypt(cts)] == [Outcome.REVOKED] * 3
    assert [x.outcome for x in rsu.unsigncrypt_individual(cts)] == [Outcome.REVOKED] * 3
    v4 = Vehicle(RID, world.params, world.directory)
    with pytest.raises(RegistrationError, match="revoked"):
        world.rta.register_vehicle(v4.make_request())


def test_revoked_pid_rejected_right_after_revocation_block(world):
    """A warm RSU cache must not accept a PID once the revocation block is on the ledger."""
    rsu = world.add_rsu()
    v = world.add_vehicle()
    keep = world.add_vehicle()
    assert rsu.unsigncrypt([v.signcrypt(world.msg(), rsu.ID_rsu)])[0].accepted
    assert v.PID in rsu.directory._cache
    world.rta.revoke(v.PID)
    out = rsu.unsigncrypt([v.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - 1),
                           keep.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - 1)])
    assert [x.outcome for x in out] == [Outcome.REVOKED, Outcome.ACCEPT]
    out = rsu.unsigncrypt_individual([v.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - 2)])
    assert out[0].outcome is Outcome.REVOKED


def test_duplicate_x_rejected(world):
    v = world.add_vehicle()
    v2 = Vehicle(v.RID, world.params, world.directory)
    req = v2.make_request()
    req = type(req)(PID=req.PID, X_v=v.X_v)  # reuse an already registered X_v
    with pytest.raises(RegistrationError, match="X_v"):
        world.rta.register_vehicle(req)


def test_publish_without_issuance_rejected(world):
    v = world.add_vehicle()
    with pytest.raises(RegistrationError):                         # wrong R_v for a real PID
        world.rta.register_pseudonym(v.PID, v.X_v, ec.mul_G(ec.rand_scalar()))
    with pytest.raises(RegistrationError):                         # never issued
        world.rta.register_pseudonym(secrets.token_bytes(16), ec.mul_G(2), ec.mul_G(3))
    with pytest.raises(RegistrationError):                         # issued once, published twice
        world.rta.register_pseudonym(v.PID, v.X_v, v.R_v)


def test_revoked_between_rg2_and_rg3(world):
    v1 = world.add_vehicle()
    v2 = Vehicle(v1.RID, world.params, world.directory)
    resp = world.rta.register_vehicle(v2.make_request())
    world.rta.revoke(v1.PID)
    with pytest.raises(RegistrationError):
        v2.finish_registration(resp)
    assert world.registry.get_entry(v2.PID) is None


def test_trace_via_ledger_including_revoked(world):
    v = world.add_vehicle()
    assert world.rta.trace(v.PID) == v.RID
    world.rta.revoke(v.PID)
    assert world.rta.trace(v.PID) == v.RID
    with pytest.raises(KeyError):
        world.rta.trace(secrets.token_bytes(16))


def test_tampered_world_state_rejected_by_rsu(world):
    """The RSU trusts only the Merkle proof: a world-state row with a swapped X_v is not accepted."""
    rsu = world.add_rsu()
    v = world.add_vehicle()
    ct = v.signcrypt(world.msg(), rsu.ID_rsu)
    world.registry.ledger.db.execute("UPDATE pseudonyms SET X=? WHERE PID=?",
                                     (ec.compress(ec.mul_G(ec.rand_scalar())), v.PID))
    assert rsu.unsigncrypt([ct])[0].outcome is Outcome.UNKNOWN_PID
    assert rsu.directory.proof_failures == 1


# ================================================================== chain verification

def _ledger_with_blocks(tmp_path=None):
    path = str(tmp_path / "ledger.sqlite") if tmp_path else ":memory:"
    clock = FakeClock()
    rta, reg, d = make_system(ledger_path=path, clock=clock)
    vs = []
    for _ in range(4):
        v = Vehicle(secrets.token_bytes(16), rta.params, d)
        v.finish_registration(rta.register_vehicle(v.make_request()))
        vs.append(v)
    rta.revoke(vs[2].PID)
    return rta, reg, vs


def test_chain_verifies():
    _, reg, _ = _ledger_with_blocks()
    assert reg.verify_chain(replay=True) == reg.height() == 5
    assert reg.verify_chain(replay=False) == 5


@pytest.mark.parametrize("edit,replay", [
    ("UPDATE blocks SET body = CAST(body || x'00' AS BLOB) WHERE height = 2", False),            # modified txs
    ("UPDATE blocks SET root = randomblob(32) WHERE height = 2", False),            # modified root
    ("UPDATE blocks SET prev_hash = randomblob(32) WHERE height = 3", False),       # broken link
    ("UPDATE blocks SET ts = ts - 1 WHERE height = 3", False),                      # header field
    ("DELETE FROM blocks WHERE height = 2", False),                                 # deleted block
    ("UPDATE blocks SET root = randomblob(32) WHERE height = 5", True),             # head root
])
def test_modified_chain_fails_verification(edit, replay):
    _, reg, _ = _ledger_with_blocks()
    reg.ledger.db.execute(edit)
    reg.ledger._load_head()
    with pytest.raises(ChainError):
        reg.verify_chain(replay=replay)


def test_consistent_forgery_caught_by_replay():
    """Recomputing every hash after changing a tx keeps the links intact; replay still fails
    because a register tx that does not use the first free leaf (or a wrong root) is caught."""
    _, reg, vs = _ledger_with_blocks()
    led = reg.ledger
    blocks = list(led.iter_blocks())
    from psoosc.ledger import Block, encode_body, tx_root
    fake = RegPseudonymTx(vs[0].PID, ec.compress(ec.mul_G(5)), ec.compress(ec.mul_G(6)), 0)
    raw = [fake.to_bytes()]
    b1 = blocks[0]
    new = [Block(1, b1.prev_hash, b1.ts_ms, b1.dsmt_root, tx_root(raw), encode_body(raw))]
    for b in blocks[1:]:
        new.append(Block(b.height, new[-1].hash, b.ts_ms, b.dsmt_root, b.tx_root, b.body))
    for b in new:
        led.db.execute("UPDATE blocks SET hash=?, prev_hash=?, tx_root=?, body=? WHERE height=?",
                       (b.hash, b.prev_hash, b.tx_root, b.body, b.height))
    led._load_head()
    assert led.verify_chain(replay=False) == 5          # links are consistent
    with pytest.raises(ChainError, match="root"):
        led.verify_chain(replay=True)


# ================================================================== persistence

def test_restart_keeps_ledger_and_index(tmp_path):
    lp, ip = tmp_path / "ledger.sqlite", tmp_path / "rta_index.sqlite"
    rta, reg, d = make_system(ledger_path=lp, index_path=ip)
    vs = []
    for _ in range(3):
        v = Vehicle(secrets.token_bytes(16), rta.params, d)
        v.finish_registration(rta.register_vehicle(v.make_request()))
        vs.append(v)
    rta.revoke(vs[0].PID)
    root, height = reg.latest_root(), reg.height()
    reg.ledger.close()
    rta.index.close()

    reg2 = LocalRegistry(SQLiteLedger(lp))
    assert (reg2.latest_root(), reg2.height()) == (root, height)
    assert reg2.verify_chain() == height
    d2 = LedgerDirectory(reg2)
    assert d2.resolve(vs[0].PID)[0] is Status.REVOKED
    st, e = d2.resolve(vs[1].PID)
    assert st is Status.ACTIVE and e.X == vs[1].X_v
    idx = RTAIndex(ip)
    assert idx.is_revoked(vs[0].RID) and idx.record(vs[1].RID).pseudonyms == ((vs[1].PID, 1),)
    # the registry and a new RTA keep working on the reopened files
    rta2 = RTA(reg2, rta._source, index=idx)
    rta2.params, rta2.record = rta.params, rta.record
    v = Vehicle(vs[1].RID, rta2.params, LedgerDirectory(reg2, rta2))
    v.finish_registration(rta2.register_vehicle(v.make_request()))
    assert reg2.get_entry(v.PID).leaf == 3


def test_restart_detects_root_mismatch(tmp_path):
    lp = tmp_path / "ledger.sqlite"
    rta, reg, d = make_system(ledger_path=lp)
    v = Vehicle(secrets.token_bytes(16), rta.params, d)
    v.finish_registration(rta.register_vehicle(v.make_request()))
    reg.ledger.db.execute("UPDATE pseudonyms SET R=?", (ec.compress(ec.mul_G(7)),))
    reg.ledger.close()
    with pytest.raises(RegistryError):
        LocalRegistry(SQLiteLedger(lp))


def test_undo_last_restores_state():
    rta, reg, vs = _ledger_with_blocks()
    root, h = reg.latest_root(), reg.height()
    v = Vehicle(secrets.token_bytes(16), rta.params, LedgerDirectory(reg, rta))
    v.finish_registration(rta.register_vehicle(v.make_request()))
    reg._undo_last()
    assert (reg.latest_root(), reg.height()) == (root, h) and reg.get_entry(v.PID) is None
    rta.revoke(vs[0].PID)
    reg._undo_last()
    assert (reg.latest_root(), reg.height()) == (root, h)
    assert not reg.get_entry(vs[0].PID).revoked
    assert reg.verify_chain() == h


def test_sqlite_cache_configuration(tmp_path):
    """D10: 64 MB page cache by default on both connections; cache_mb=None keeps SQLite's default."""
    led = SQLiteLedger(tmp_path / "l.sqlite")
    idx = RTAIndex(tmp_path / "i.sqlite")
    for db in (led.db, idx.db):
        assert db.execute("PRAGMA cache_size").fetchone()[0] == -64 * 1024
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    plain = SQLiteLedger(tmp_path / "p.sqlite", cache_mb=None)
    assert plain.db.execute("PRAGMA cache_size").fetchone()[0] == -2000


def test_bench_dsmt_writes_each_size_and_resumes(monkeypatch, tmp_path):
    """bench_dsmt saves every size as soon as it is done; --resume skips saved sizes only for the
    same commit and settings and still rebuilds the ledger to them."""
    import csv
    import json

    import scripts.env_report as env_report
    from bench import bench_dsmt

    fake_git = lambda: {"commit": "c0ffee", "dirty": False}
    monkeypatch.setattr(env_report, "_git", fake_git)
    monkeypatch.setattr(bench_dsmt, "git_state", fake_git)
    args = ["--quick", "--out", str(tmp_path), "--host", "t", "--N", "400", "500", "--resume"]

    bench_dsmt.main(args)
    for N in (400, 500):
        assert len(list(tmp_path.glob(f"dsmt_t_*_N{N}.csv"))) == 1
        assert len(list(tmp_path.glob(f"dsmt_sizes_t_*_N{N}.csv"))) == 1
    env = json.loads(next(tmp_path.glob("dsmt_t_*_N500_env.json")).read_text())
    assert env["size_N"] == 500 and env["sqlite_cache_mb"] == 64 and "power_wait_s" in env
    cfg, _ = bench_dsmt.parse_args("dsmt", "t", argv=["--quick", "--out", str(tmp_path), "--host", "t"])
    assert set(bench_dsmt.saved_sizes(cfg, 64, False)) == {400, 500}

    # Lose the 500 size (as if the run had been killed during it), then resume.
    for f in tmp_path.glob("dsmt*_N500*"):
        f.unlink()
    bench_dsmt.main(args)
    assert len(list(tmp_path.glob("dsmt_t_*_N400.csv"))) == 1      # not re-measured
    assert len(list(tmp_path.glob("dsmt_t_*_N500.csv"))) == 1      # measured again
    env = json.loads(next(tmp_path.glob("dsmt_t_*_N500_env.json")).read_text())
    assert list(env["resumed_sizes"]) == ["400"]
    sizes = [r for r in csv.DictReader(next(tmp_path.glob("dsmt_sizes_t_*_N500.csv")).open())]
    assert {r["kind"]: r for r in sizes}["ledger_disk"]["blocks"] == "500"   # ledger rebuilt

    # Saved sizes do not count for another cache setting, another commit or a dirty tree.
    assert bench_dsmt.saved_sizes(cfg, 0, False) == {}
    assert bench_dsmt.saved_sizes(cfg, 64, True) == {}
    monkeypatch.setattr(bench_dsmt, "git_state", lambda: {"commit": "beef", "dirty": False})
    assert bench_dsmt.saved_sizes(cfg, 64, False) == {}
    monkeypatch.setattr(bench_dsmt, "git_state", lambda: {"commit": "c0ffee", "dirty": True})
    assert bench_dsmt.saved_sizes(cfg, 64, False) == {}
