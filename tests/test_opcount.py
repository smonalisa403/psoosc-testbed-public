"""psoosc.opcount: counts match the paper's operations where expected, and instrumentation
neither changes results nor stays installed."""

from Crypto.PublicKey._point import EccPoint

from psoosc import ec, encoding, hashes, scheme
from psoosc.encoding import Ciphertext
from psoosc.opcount import count_ops, paper_classes


def test_offsign_counts_faithful_and_optimized(world):
    rsu = world.add_rsu()
    vf = world.add_vehicle("faithful")
    vo = world.add_vehicle("optimized")
    vo.offline(rsu.ID_rsu)  # fill the Q_rsu cache
    with count_ops() as cf:
        vf.offline(rsu.ID_rsu)
    with count_ops() as co:
        vo.offline(rsu.ID_rsu)
    assert paper_classes(cf) == {"Esmc": 3, "Eepac": 2, "Ehc": 1, "Einvc": 0}  # Table V
    # D6b: optimized offline also compresses L_v once and computes the mask H5(L_v)
    assert paper_classes(co) == {"Esmc": 2, "Eepac": 0, "Ehc": 1, "Einvc": 0}
    assert co["H5_enc"] == 1 and co["compress"] == 1
    assert cf["mul_G"] == 1 and cf["mul"] == 2


def test_onsign_counts(world):
    rsu = world.add_rsu()
    counts = {}
    for mode in ("faithful", "optimized"):
        v = world.add_vehicle(mode)
        tok = v.offline(rsu.ID_rsu)
        with count_ops() as c:
            v.online(world.msg(), tok, world.clock())
        counts[mode] = c
    assert paper_classes(counts["faithful"]) == {"Esmc": 0, "Eepac": 0, "Ehc": 2, "Einvc": 1}  # Table V
    assert counts["faithful"]["compress"] == 3
    # D6b: compress(L_v) and H5(L_v) done offline; D6c: PID, X_v, R_v encodings cached at RG3
    assert paper_classes(counts["optimized"]) == {"Esmc": 0, "Eepac": 0, "Ehc": 1, "Einvc": 1}
    assert counts["optimized"]["H6"] == 1 and counts["optimized"]["compress"] == 0


def test_nested_ops_not_double_counted():
    Q = ec.mul_G(5)
    with count_ops() as c:
        hashes.H3(Q)
        ec.add(Q, Q)  # INFINITY + Q, then + Q
    assert c["H3"] == 1 and c["compress"] == 0
    assert c["point_add"] == 1 and c["point_add_inf"] == 1
    assert c["point_eq"] == 0  # the infinity tests inside the counter are not counted


def test_results_unchanged_and_patches_restored(world):
    originals = (ec.mul, ec.mul_G, ec.compress, hashes.H6, scheme.H6, EccPoint.__add__, EccPoint.__eq__,
                 encoding.cat, scheme.cat, encoding.xor, scheme.xor, Ciphertext.__init__)
    rsu = world.add_rsu()
    v = world.add_vehicle()
    cts = [v.signcrypt(world.msg(), rsu.ID_rsu, Ts=world.clock() - i) for i in range(3)]
    with count_ops():
        out = rsu.unsigncrypt(cts)
    assert all(x.accepted for x in out)
    assert (ec.mul, ec.mul_G, ec.compress, hashes.H6, scheme.H6, EccPoint.__add__, EccPoint.__eq__,
            encoding.cat, scheme.cat, encoding.xor, scheme.xor, Ciphertext.__init__) == originals
