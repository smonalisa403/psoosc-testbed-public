"""--demo evidence mode (net/demo.py): same verdicts as the measured path, short lines, no secrets."""

from __future__ import annotations

import re
import secrets
import threading
import time
from argparse import Namespace
from dataclasses import replace

import pytest

from net import demo
from psoosc.rsu import Outcome


def _cases(world, rsu, v):
    """(name, ciphertext bytes, expected outcome), in this order (the replay resends the valid one)."""
    ct, c2, c3 = (v.signcrypt(world.msg(), rsu.ID_rsu) for _ in range(3))
    return [
        ("valid", ct.to_bytes(), Outcome.ACCEPT),
        ("replay", ct.to_bytes(), Outcome.REPLAY),
        ("tampered delta", replace(c2, delta=bytes([c2.delta[0] ^ 1]) + c2.delta[1:]).to_bytes(),
         Outcome.INVALID),
        ("tampered beta", replace(c3, beta=c3.beta + 1).to_bytes(), Outcome.INVALID),
        ("stale", replace(ct, Ts=ct.Ts - 10 * rsu.delta_T_ms).to_bytes(), Outcome.STALE),
        ("unknown PID", replace(ct, PID=secrets.token_bytes(16)).to_bytes(), Outcome.UNKNOWN_PID),
        ("malformed", ct.to_bytes()[:-1], Outcome.MALFORMED),
    ]


@pytest.mark.parametrize("mode", ["faithful", "optimized"])
def test_demo_unsigncrypt_matches_rsu_unsigncrypt(world, mode):
    """Two RSUs with the same history: one runs RSU.unsigncrypt, the other demo_unsigncrypt."""
    a, b = world.add_rsu(mode), world.add_rsu(mode)
    v = world.add_vehicle("optimized")
    for (name, raw_a, exp), (_, raw_b, _) in zip(_cases(world, a, v), _cases(world, b, v)):
        ref = a.unsigncrypt([raw_a])[0]
        got, st = demo.demo_unsigncrypt(b, raw_b)
        assert ref.outcome is exp and got.outcome is exp, name
        assert (got.m is None) == (ref.m is None), name
        if exp is Outcome.ACCEPT:
            assert {"pre", "US1", "US2", "US3"} <= set(st) and st["US3_ok"]
        if exp is Outcome.INVALID:
            assert not st["US3_ok"] and "US4" in st and b.last_search.invalid == [0]
    # revoked
    world.rta.revoke(v.PID)
    raw = v.signcrypt(world.msg(), b.ID_rsu).to_bytes()
    assert demo.demo_unsigncrypt(b, raw)[0].outcome is Outcome.REVOKED


def test_demo_unsigncrypt_recovers_the_message(world):
    rsu, v = world.add_rsu("optimized"), world.add_vehicle()
    m = world.msg()
    got, _ = demo.demo_unsigncrypt(rsu, v.signcrypt(m, rsu.ID_rsu).to_bytes())
    assert got.accepted and got.m == m


def test_demo_session_on_localhost():
    """Laptop demo server + vehicle demo over 127.0.0.1: exit 0, every line <= 79 columns, no secrets."""
    mac, pi = [], []
    box, ready = {}, threading.Event()

    def run():
        srv = demo.DemoMacServers("127.0.0.1", 0, 0, emit=mac.append)
        box["srv"] = srv
        ready.set()
        srv.serve_forever(poll_interval=0.05)

    threading.Thread(target=run, daemon=True).start()
    assert ready.wait(60)
    srv = box["srv"]
    try:
        rc = demo.run_vehicle(Namespace(server="127.0.0.1", port=srv.rsu_port, rta_port=srv.rta_port,
                                        mode="optimized"), pi.append)
        for _ in range(100):                     # the session-end block follows the connection close
            if any("session end" in line for line in mac):
                break
            time.sleep(0.05)
    finally:
        srv.shutdown()
    assert rc == 0, pi[-5:]
    for name, lines in (("mac", mac), ("pi", pi)):
        text = "\n".join(lines)
        long = [line for line in lines if len(line) > demo.WIDTH]
        assert not long, (name, long)
        assert "[--demo evidence mode]" in text and demo.CONSOLE_NOTE[0] in text and demo.CONSOLE_NOTE[1] in text
        assert "git commit :" in text and "curve P-256, ΔT = 2000 ms, |m| = 100 B" in text
        assert demo.TESTBED_NOTE[0] in text
        # no long hex strings (scalars, keys, messages, RIDs) except the git commit hash
        for line in lines:
            if not line.startswith("git commit"):
                assert not re.search(r"[0-9a-f]{20,}", line), (name, line)
    m, p_ = "\n".join(mac), "\n".join(pi)
    for step in ("RG2 msk recovered", "(R_v, mu_v)", "block #3", "US1", "US2", "US3", "holds", "ACCEPT",
                 "RSU processing", "US4", "REJECT (replay)", "REJECT (revoked)", "block #4", "Trace RID",
                 "session end", "1 ACCEPT; REJECT: 1 invalid, 1 replay, 1 revoked"):
        assert step in m, step
    for step in ("RG1", "RG2", "RG3", "Off-Sign", "On-Sign", "frame 194 B", "<- ACCEPT", "SESSION COMPLETE",
                 "t_offsign", "t_onsign", "t_encode", "t_network", "t_rsu", "t_total", "INVALID", "REPLAY",
                 "REVOKED", "MATCH", "DEMO PASSED"):
        assert step in p_, step
    # both headers carry the same config hash
    cfg = {re.search(r"sha256=([0-9a-f]{16})", t).group(1) for t in (m, p_)}
    assert len(cfg) == 1
    # message and RID fingerprints match across the two consoles
    m_fp = re.search(r"message m ready: \d+ B, fp ([0-9a-f]{8})", p_).group(1)
    assert f"ACCEPT, m fp {m_fp}" in m
    rid_fp = re.search(r"RID fp ([0-9a-f]{8}) vs own", p_).group(1)
    assert f"Trace RID = PID xor H3(s.X_v), fp {rid_fp}" in m
