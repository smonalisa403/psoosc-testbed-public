"""bench/common.py: statistics and output files of the timing harness."""

import csv
import gzip
import json

import pytest

from bench.common import Recorder, _throttle_ok, parse_args, summarize


def test_summarize_known_values():
    s = summarize(list(range(1, 101)))
    assert s["median_ns"] == 50.5
    assert s["min_ns"] == 1 and s["max_ns"] == 100
    assert s["mean_ns"] == 50.5
    assert s["p95_ns"] == pytest.approx(95.05)
    assert s["std_ns"] == pytest.approx(29.0115, rel=1e-4)


def test_throttle_check():
    assert _throttle_ok(None, None)
    assert _throttle_ok("throttled=0x0", "throttled=0x0")
    assert not _throttle_ok("throttled=0x0", "throttled=0x50005")
    assert not _throttle_ok("throttled=0x0", "throttled=0x20000")  # changed during the run


def test_measure_and_write(tmp_path):
    cfg, _ = parse_args("unit", "test", argv=["--quick", "--out", str(tmp_path), "--host", "testhost"])
    rec = Recorder(cfg)
    seen_inputs, hooks = [], []
    row = rec.measure("square", lambda k: list(range(k)), lambda x: x * x,
                      before=lambda x: hooks.append(("b", rec.in_warmup)),
                      after=lambda x, r: seen_inputs.append((x, r)))
    assert row["n_samples"] == cfg.runs * cfg.iters
    assert all(x * x == r for x, r in seen_inputs)
    assert sum(1 for _, w in hooks if w) == cfg.warmup
    rec.measure("inner", lambda k: [1] * k, lambda x: x + 1, inner=10, verbose=False)
    path = rec.write()
    assert path.name.startswith("unit_testhost_") and path.suffix == ".csv"
    rows = list(csv.DictReader(path.open()))
    assert [r["name"] for r in rows] == ["square", "inner"]
    assert rows[1]["inner"] == "10"
    env = json.loads(path.with_name(path.stem + "_env.json").read_text())
    for key in ("cpu_model", "python", "libraries", "git", "timer_overhead_ns", "power"):
        assert key in env
    assert "hostname" not in json.dumps(env).lower()
    with gzip.open(path.with_name(path.stem + "_samples.csv.gz"), "rt") as f:
        assert sum(1 for _ in f) == 1 + 2 * cfg.runs * cfg.iters


def test_env_records_per_row_iterations_and_only_filter(tmp_path):
    cfg, _ = parse_args("unit", "test", argv=["--quick", "--out", str(tmp_path), "--host", "h",
                                               "--only", "a", "b"])
    rec = Recorder(cfg)
    rec.measure("a", lambda k: [0] * k, lambda x: x, meta={"n": 1}, verbose=False)
    rec.measure("b", lambda k: [0] * k, lambda x: x, meta={"n": 5}, warmup=2, runs=1, iters=7, verbose=False)
    assert rec.measure("skipped", lambda k: [0] * k, lambda x: x, verbose=False) is None
    path = rec.write()
    m = json.loads(path.with_name(path.stem + "_env.json").read_text())["methodology"]
    assert m["iters"] == "varies"
    assert [(r["name"], r["n"], r["iters"]) for r in m["iterations_per_row"]] == [("a", 1, cfg.iters), ("b", 5, 7)]


def test_require_ac_remeasures_row_after_power_event(monkeypatch, tmp_path):
    """--require-ac: a row with a battery/sleep event in its window is discarded and re-measured;
    only the clean attempt's samples are kept."""
    import bench.common as bc
    cfg, _ = bc.parse_args("t", "t", argv=["--quick", "--require-ac", "--out", str(tmp_path)])
    rec = bc.Recorder(cfg)
    calls = iter([["2026-12-09 10:00:00 +0530 ... Using Batt(Charge: 96)"], []])
    monkeypatch.setattr(bc, "on_ac_power", lambda: True)
    monkeypatch.setattr(bc, "power_events_since", lambda since: next(calls, []))
    monkeypatch.setattr(bc.Recorder, "_wait_for_stable_ac", lambda self, name: None)
    row = rec.measure("noop", lambda k: [0] * k, lambda x: x, meta={"N": 1})
    assert row["n_samples"] == cfg.runs * cfg.iters
    assert len(rec.samples) == cfg.runs * cfg.iters
    assert [r["attempt"] for r in rec.power_remeasured] == [1]


def test_require_ac_gives_up_after_max_attempts(monkeypatch, tmp_path):
    import pytest
    import bench.common as bc
    cfg, _ = bc.parse_args("t", "t", argv=["--quick", "--require-ac", "--out", str(tmp_path)])
    rec = bc.Recorder(cfg)
    monkeypatch.setattr(bc, "on_ac_power", lambda: False)
    monkeypatch.setattr(bc, "power_events_since", lambda since: [])
    monkeypatch.setattr(bc.Recorder, "_wait_for_stable_ac", lambda self, name: None)
    with pytest.raises(bc.PowerError):
        rec.measure("noop", lambda k: [0] * k, lambda x: x)
    assert len(rec.power_remeasured) == bc.POWER_MAX_ATTEMPTS and rec.rows == []


def test_page_counter_counts_cache_misses(tmp_path):
    """bench/sqlite_stats.PageCounter: misses appear once the table outgrows a tiny page cache."""
    import os
    import sqlite3

    from bench.sqlite_stats import PageCounter, io_counters

    path = tmp_path / "t.sqlite"
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("PRAGMA cache_size=-64")          # 64 KiB
    db.execute("CREATE TABLE t(k BLOB PRIMARY KEY, v BLOB)")
    db.execute("BEGIN")
    db.executemany("INSERT INTO t VALUES (?, ?)", [(os.urandom(16), os.urandom(100)) for _ in range(20000)])
    db.execute("COMMIT")
    pc = PageCounter(db, path)
    if not pc.available:
        pytest.skip("sqlite3_db_status not reachable on this Python build")
    pc.read()
    for _ in range(200):
        db.execute("SELECT v FROM t WHERE k=?", (os.urandom(16),)).fetchone()
    c = pc.read()
    assert c["hit"] > 0 and c["miss"] > 0
    assert pc.read() == {"hit": 0, "miss": 0, "write": 0}     # reset by reading
    assert not PageCounter(db, tmp_path / "other.sqlite").available   # handle check
    assert set(io_counters()) == {"inblock", "oublock", "majflt", "minflt"}
    db.close()


def test_git_falls_back_to_bundle_info(tmp_path, monkeypatch):
    """The Pi bundle has no .git: env.json takes the commit from BUNDLE_INFO.json."""
    from scripts import env_report
    (tmp_path / "BUNDLE_INFO.json").write_text(json.dumps(
        {"created_utc": "2026-12-12T00:00:00+00:00", "git": {"commit": "abc123", "dirty": False}}))
    monkeypatch.setattr(env_report, "REPO", tmp_path)
    monkeypatch.setattr(env_report, "_run", lambda *cmd: None)
    g = env_report._git()
    assert g["commit"] == "abc123" and g["dirty"] is False and g["source"] == "BUNDLE_INFO.json"
    (tmp_path / "BUNDLE_INFO.json").unlink()
    assert env_report._git() == {"commit": None, "dirty": None}


def test_library_details_recorded():
    """env.json records gmpy2 / pycryptodome / numpy versions, source and the pin comparison."""
    from scripts import env_report
    pins = env_report._pins()
    assert {"gmpy2", "pycryptodome", "numpy"} <= set(pins)
    d = env_report.library_details()
    for dist in ("gmpy2", "pycryptodome", "numpy"):
        assert d[dist]["version"] and d[dist]["pinned"] == pins[dist]
        assert d[dist]["source"] in ("pip", "debian-apt")
        assert d[dist]["differs_from_pin"] == (d[dist]["version"] != d[dist]["pinned"])
    assert d["gmpy2"]["mp_version"].startswith(("GMP", "MPIR"))
    assert "library_details" in env_report.collect_env()
