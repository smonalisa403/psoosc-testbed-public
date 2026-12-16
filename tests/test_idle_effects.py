"""analysis.idle_effects helpers: phase concentration and the beacon interval read from `iw` output."""

from __future__ import annotations

import numpy as np

from analysis.idle_effects import R, beacon_ms


def test_R_detects_a_grid_and_rejects_a_wrong_period():
    rng = np.random.default_rng(1)
    T = 0.1024
    k = np.cumsum(rng.choice([5, 6], size=1000))                  # 5 or 6 beacons between arrivals
    x = k * T + 0.004 + rng.normal(0, 0.002, size=1000)            # delivered just after a beacon
    assert R(x, T) > 0.8
    assert R(x, T + 1e-4) < 0.2 and R(x, T - 1e-4) < 0.2
    assert R(rng.uniform(0, 600, size=1000), T) < 0.1               # no grid


def test_beacon_ms_from_iw_link(tmp_path):
    (tmp_path / "system").mkdir()
    (tmp_path / "system" / "wifi_link.txt").write_text(
        "Connected to <redacted> (on wlan0)\n\tfreq: 5180\n\tbss flags:\n\tdtim period:\t1\n\tbeacon int:\t100\n")
    assert beacon_ms(tmp_path) == (102.4, 1, "5 GHz")
