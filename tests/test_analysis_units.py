"""Reported times: ms with 4 decimals and at least 2 significant digits (README: Measurement methodology)."""

from analysis.common import ms


def test_ms_four_decimals():
    assert ms(417_000) == "0.4170"
    assert ms("211810000") == "211.8100"
    assert ms(5_000) == "0.0050"
    assert ms(1_000) == "0.0010"
    assert ms(1_380) == "0.0014"


def test_ms_two_significant_digits_below_0_001():
    assert ms(110) == "0.00011"
    assert ms(470) == "0.00047"
    assert ms(710) == "0.00071"
    assert ms(30) == "0.000030"
    assert ms(4) == "0.0000040"
    assert ms(0) == "0.0000"


def test_phases_table_pools_mode_independent_samples(tmp_path):
    """Mode-independent phases get one row from the pooled samples of both modes; mode-dependent
    phases keep one row per mode."""
    import csv
    import gzip
    import statistics

    from analysis.make_tables import phases_table

    rows = [{"name": "Setup", "mode": "faithful", "mode_dependent": "0", "median_ns": "1", "p95_ns": "1", "n_samples": "3"},
            {"name": "Setup", "mode": "optimized", "mode_dependent": "0", "median_ns": "1", "p95_ns": "1", "n_samples": "3"},
            {"name": "OnSign", "mode": "faithful", "mode_dependent": "1", "median_ns": "5000", "p95_ns": "6000", "n_samples": "3"},
            {"name": "OnSign", "mode": "optimized", "mode_dependent": "1", "median_ns": "7000", "p95_ns": "8000", "n_samples": "3"}]
    p = tmp_path / "phases_x_1.csv"
    with p.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    setup_samples = {0: [1e6, 2e6, 3e6], 1: [4e6, 5e6, 6e6]}
    with gzip.open(tmp_path / "phases_x_1_samples.csv.gz", "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(["row_id", "name", "run", "ns"])
        for rid, xs in setup_samples.items():
            for x in xs:
                w.writerow([rid, "Setup", 0, x])
        for rid in (2, 3):
            w.writerow([rid, "OnSign", 0, 1.0])
    for r in rows:
        r["source_csv"] = p.name
    md = phases_table((rows, [p]), tmp_path / "out", tmp_path)
    lines = [l for l in md.splitlines() if l.startswith("| Setup") or l.startswith("| On")]
    assert len([l for l in lines if l.startswith("| Setup")]) == 1
    pooled_median = statistics.median(setup_samples[0] + setup_samples[1]) / 1e6
    assert f"| both‡ | {pooled_median:.4f} |" in lines[0] and lines[0].endswith("| 6 |")
    assert len([l for l in lines if l.startswith("| On")]) == 2


def test_current_rows_prefers_ledger_measurement():
    """M4 ledger rows replace the M2 in-memory rows of the same phase; M2 rows (no directory
    column) are kept where no ledger row exists."""
    from analysis.common import current_rows, directory_of
    m2 = [{"name": "UnSign_single", "mode": "faithful", "median_ns": "1"},
          {"name": "OffSign", "mode": "faithful", "median_ns": "2"}]
    m4 = [{"name": "UnSign_single", "mode": "faithful", "directory": "ledger", "median_ns": "3"}]
    for rows in (m2 + m4, m4 + m2):
        got = {r["name"]: r for r in current_rows(rows, "phases")}
        assert got["UnSign_single"]["median_ns"] == "3" and directory_of(got["UnSign_single"]) == "ledger"
        assert got["OffSign"]["median_ns"] == "2" and directory_of(got["OffSign"]) == "memory"
