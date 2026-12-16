"""M5: RTA + RSU servers (net.mac_servers) and the vehicle client over TCP on 127.0.0.1 (ephemeral ports)."""

from __future__ import annotations

import secrets
import threading
from dataclasses import replace

import pytest

from net import protocol as p
from net.mac_servers import MacServers
from net.vehicle_client import ServerError, VehicleClient
from psoosc.encoding import Ciphertext, PartialKeyResponse, RG1Request
from psoosc.vehicle import Vehicle


@pytest.fixture(scope="module")
def server():
    """The server is built inside its own thread (its SQLite connections are thread-bound)."""
    box, ready = {}, threading.Event()

    def run():
        srv = MacServers("127.0.0.1", 0, 0, quiet=True)
        box["srv"] = srv
        ready.set()
        srv.serve_forever(poll_interval=0.05)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert ready.wait(60)
    srv = box["srv"]
    yield srv.rsu_port, srv.rta_port
    srv.shutdown()
    t.join(10)


def _vc(server, mode):
    return VehicleClient("127.0.0.1", server[0], mode, rta_port=server[1])


def _client(server, mode):
    c = _vc(server, mode)
    c.connect()
    c.register()
    return c


@pytest.mark.parametrize("mode", p.MODES)
def test_round_trip_accept(server, mode):
    with _client(server, mode) as c:
        c.fill_pool(3)
        for _ in range(3):
            ct = c.vehicle.signcrypt(secrets.token_bytes(c.params.msg_len), c.ID_rsu)
            verdict, t_rsu = c.send(ct.to_bytes())
            assert verdict == "accept" and t_rsu > 0
        assert c.pool_size() == 0
        assert abs(c.clock_offset_ms) < 100


def test_cross_mode_interoperable(server):
    """A faithful-mode vehicle talking to the optimized RSU (D6: same ciphertext semantics)."""
    with _vc(server, "optimized") as c:
        c.connect()
        v = Vehicle(secrets.token_bytes(16), c.params, c.directory, mode="faithful")
        v.finish_registration(c.rg2(v.make_request().to_bytes())[0])
        ct = v.signcrypt(secrets.token_bytes(c.params.msg_len), c.ID_rsu)
        assert c.send(ct.to_bytes())[0] == "accept"


def test_tampered_replayed_and_malformed(server):
    with _client(server, "optimized") as c:
        m = secrets.token_bytes(c.params.msg_len)
        ct = c.vehicle.signcrypt(m, c.ID_rsu)
        bad = replace(ct, beta=(ct.beta + 1))
        assert c.send(bad.to_bytes())[0] == "invalid"
        assert c.send(ct.to_bytes())[0] == "accept"     # the corrupted copy did not block it (D8)
        assert c.send(ct.to_bytes())[0] == "replay"
        assert c.send(ct.to_bytes()[:-1])[0] == "malformed"
        stale = c.vehicle.signcrypt(m, c.ID_rsu, Ts=ct.Ts - 10 * c.delta_T_ms)
        assert c.send(stale.to_bytes())[0] == "stale"
        unknown = replace(ct, PID=secrets.token_bytes(16))
        assert c.send(unknown.to_bytes())[0] == "unknown_pid"
        assert len(ct.to_bytes()) == Ciphertext.wire_size(c.params.msg_len)


def test_duplicate_rg1_rejected_and_connection_survives(server):
    with _client(server, "optimized") as c:
        with pytest.raises(ServerError):
            c.request(p.RG1, RG1Request(PID=c.vehicle.PID, X_v=c.vehicle.X_v).to_bytes())
        st = c.status()
        assert st["ledger_height"] >= 3 and "env" in st


def test_registration_timings(server):
    with _client(server, "optimized") as c:
        r = c.last_registration
        for k in ("RG1", "RG2_RTT", "RG2_RTA", "RG3", "Publish_RTT", "Publish_RTA"):
            assert r[k] > 0, k
        assert r["RG2_RTT"] > r["RG2_RTA"]
        assert r["Total_RG1-RG3"] == r["RG1"] + r["RG2_RTT"] + r["RG3"]
        assert r["Total_with_ledger"] >= r["Total_RG1-RG3"] + r["Publish_RTT"]
        assert len(r["root"]) == 32 and r["height"] >= 1
        assert r["rg1_bytes"] == 49 and r["rg2_bytes"] == 65


def test_revoke_then_rejected_and_trace(server):
    RID = secrets.token_bytes(16)
    with _vc(server, "optimized") as c:
        c.connect()
        v = c.register(RID)
        c.fill_pool(2)
        assert c.send(v.signcrypt(secrets.token_bytes(c.params.msg_len), c.ID_rsu).to_bytes())[0] == "accept"
        h0 = c.status()["ledger_height"]
        r = c.revoke(v.PID)
        assert r["height"] == h0 + 1 and len(r["root"]) == 32 and 0 < r["rta_ns"] < r["rtt_ns"]
        assert c.send(v.signcrypt(secrets.token_bytes(c.params.msg_len), c.ID_rsu).to_bytes())[0] == "revoked"
        with pytest.raises(ServerError):
            c.revoke(v.PID)                                   # already revoked
        got, t_rta, rtt = c.trace(v.PID)                      # tracing works for a revoked PID
        assert got == RID and 0 < t_rta < rtt
        with pytest.raises(ServerError):
            c.trace(secrets.token_bytes(16))                  # unknown PID
        with pytest.raises(ServerError):                      # a revoked RID cannot register again
            c.register(RID)


def test_time_and_wrong_port(server):
    with _client(server, "faithful") as c:
        for to in ("rsu", "rta"):
            a, srv_ns, b = c.server_time_ns(to)
            assert a - 50_000_000 <= srv_ns <= b + 50_000_000
        with pytest.raises(ServerError):                      # registration is not served by the RSU
            c.request(p.RG1, RG1Request(PID=c.vehicle.PID, X_v=c.vehicle.X_v).to_bytes(), to="rsu")
        with pytest.raises(ServerError):                      # ciphertexts are not served by the RTA
            c.request(p.GAMMA, b"x", to="rta")
        assert c.status()["errors"] >= 2


def _fail_once(monkeypatch, at_call: int):
    """Make the at_call-th p.recv_msg raise TimeoutError without reading the reply (a stalled link: the
    server still gets the request and answers into a connection the client then drops)."""
    real, calls = p.recv_msg, {"n": 0}

    def fake(sock):
        calls["n"] += 1
        if calls["n"] == at_call:
            raise TimeoutError("timed out")
        return real(sock)

    monkeypatch.setattr(p, "recv_msg", fake)


@pytest.mark.parametrize("mode", p.MODES)
def test_e2e_timeout_is_counted_and_run_continues(server, mode, monkeypatch):
    from bench.bench_e2e import run_scenario
    with _client(server, mode) as c:
        c.fill_pool(5)
        _fail_once(monkeypatch, 2)
        timed_out: list[int] = []
        samples, verdicts = run_scenario(c, [secrets.token_bytes(c.params.msg_len) for _ in range(5)], 0.0,
                                         timed_out=timed_out)
        assert dict(verdicts) == {"accept": 4, "timeout": 1}
        assert timed_out == [1] and c.reconnects == 1
        assert all(len(v) == 4 for v in samples.values())   # no latency sample for the lost message
        assert c.pool_size() == 0


def test_e2e_too_many_timeouts_aborts(server, monkeypatch):
    from bench.bench_e2e import TooManyTimeouts, run_scenario
    with _client(server, "optimized") as c:
        c.fill_pool(2)
        _fail_once(monkeypatch, 1)
        with pytest.raises(TooManyTimeouts):
            run_scenario(c, [secrets.token_bytes(c.params.msg_len)], 0.0, max_timeouts=0)


def test_testbed_retry_repeats_registration_after_timeout(server, monkeypatch):
    from bench.bench_testbed import Retry
    c = _vc(server, "optimized")
    with c:
        c.connect()
        retry = Retry(c, 5)
        _fail_once(monkeypatch, 1)                           # the first RG2 reply is "lost"
        v = retry("registration", c.register)
        assert retry.count["registration"] == 1 and c.reconnects == 1
        c.fill_pool(1)                                        # the repeated registration is a working one
        verdict, _ = c.send(v.signcrypt(secrets.token_bytes(c.params.msg_len), c.ID_rsu).to_bytes())
        assert verdict == "accept"
