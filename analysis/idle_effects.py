"""Why end-to-end times grow after idle periods (M5/M8): two checks, from recorded data only.

1. Network round trip after idle (~one beacon interval). Hypothesis: the laptop's Wi-Fi power saving.
   A station in power-save mode sleeps between beacons; the access point buffers frames addressed to it
   and delivers them after the next beacon (DTIM 1 on our router), so a request that reaches the router
   while the laptop sleeps waits up to one beacon interval (100 TU = 102.4 ms). The vehicle (Pi) ran with
   power save off, so only frames TO the laptop can wait. Evidence used:
     a) Pi samples: after idle, the network time lies between the back-to-back base and base + one beacon
        interval (a ceiling), and not beyond;
     b) laptop log: arrival times of the idle-scenario requests lie on a grid with exactly the beacon
        period (mean resultant length R of arrival time mod T, at T = beacon interval vs T ± 0.1 ms).
        Consecutive arrivals are 5 or 6 beacons apart, so only delivery at beacons keeps them on one grid.
   The beacon interval is read from the vehicle's recorded `iw dev wlan0 link` (system/wifi_link.txt).
2. RSU time inside the server vs the micro-benchmark. Hypothesis: the laptop's CPU slows down while idle
   between requests (B-FAIL reports the same effect, Section VII-C). Evidence: the RSU time of each
   back-to-back message against the idle gap before it (estimated on the vehicle as half the previous
   network round trip + On-SignCryption + encoding of the message), and the after-idle scenario.

Outputs results/tables/testbed_idle_effects.{md,tex}; ``analyse()`` returns the numbers for the draft.
Usage: python -m analysis.idle_effects
"""

from __future__ import annotations

import argparse
import csv
import gzip
import re
from pathlib import Path

import numpy as np

from analysis.common import TABLE_DIR, write_table
from bench.common import RAW_DIR, REPO

PI_RUNS = REPO / "results" / "pi_runs"
MAC_LOGS = REPO / "results" / "testbed_mac"
PER_SCENARIO = (100, 5000, 1000)            # warm-up, back-to-back, idle messages per mode (full run)
_LINE = re.compile(r"^\[(\d\d):(\d\d):(\d\d\.\d{3})\] RSU \| Un-Sign .*PID=(\w+)\.\.")
_PID = re.compile(r"^\[(faithful|optimized)\] PID=([0-9a-f]+) registered")
GAP_BINS = (0, 4, 6, 10, 20, 50, float("inf"))


def beacon_ms(run_dir: Path) -> tuple[float, int | None, str]:
    txt = (run_dir / "system" / "wifi_link.txt").read_text()
    tu = int(re.search(r"beacon int:\s*(\d+)", txt).group(1))
    dtim = re.search(r"dtim period:\s*(\d+)", txt)
    freq = int(re.search(r"freq:\s*(\d+)", txt).group(1))
    band = "5 GHz" if freq >= 5000 else "2.4 GHz"
    return tu * 1.024, int(dtim.group(1)) if dtim else None, band


def pids(run_dir: Path) -> dict[str, str]:
    out = {}
    for log in sorted(run_dir.glob("attempt_*/logs/bench_e2e.log")):
        for line in log.read_text().splitlines():
            mm = _PID.match(line)
            if mm:
                out[mm.group(1)] = mm.group(2)[:16]
    return out


def arrivals(pid16: str) -> tuple[np.ndarray, Path]:
    for log in sorted(MAC_LOGS.glob("servers_*.log")):
        t = []
        with log.open(encoding="utf-8") as f:
            for line in f:
                mm = _LINE.match(line)
                if mm and mm.group(4) == pid16:
                    t.append(int(mm.group(1)) * 3600 + int(mm.group(2)) * 60 + float(mm.group(3)))
        if t:
            return np.array(t), log
    raise FileNotFoundError(pid16)


def R(x: np.ndarray, T: float) -> float:
    """Mean resultant length of x mod T (1 = all on one phase, ~0 = spread evenly)."""
    return float(abs(np.mean(np.exp(2j * np.pi * (x % T) / T))))


def samples(csv_path: Path) -> tuple[dict, dict]:
    rows = list(csv.DictReader(csv_path.open()))
    ids = {(r["name"], r["mode"], r["scenario"]): i for i, r in enumerate(rows)}
    S: dict[int, list[float]] = {}
    with gzip.open(csv_path.with_name(csv_path.stem + "_samples.csv.gz"), "rt") as f:
        for r in csv.DictReader(f):
            S.setdefault(int(r["row_id"]), []).append(float(r["ns"]) / 1e6)
    return ids, {k: np.array(v) for k, v in S.items()}


def analyse(e2e_csv: Path, out_dir: Path = TABLE_DIR) -> dict:
    run = next(p.parent.parent.parent for p in PI_RUNS.glob(f"*/attempt_*/raw/{e2e_csv.name}"))
    beacon, dtim, band = beacon_ms(run)
    ids, S = samples(e2e_csv)
    res: dict = {"beacon_ms": beacon, "dtim": dtim, "band": band, "net": {}, "phase": [], "rsu": {}}

    # 1a. ceiling of the idle network time
    for mode in ("faithful", "optimized"):
        base = float(np.median(S[ids[("Network", mode, "b2b")]]))
        idle = S[ids[("Network", mode, "idle")]]
        ceiling = base + beacon + 5.0                       # 5 ms margin for the RSU reply's own jitter
        res["net"][mode] = {"base": base, "median_idle": float(np.median(idle)), "ceiling": ceiling,
                            "within": float(np.mean(idle <= ceiling)), "p99": float(np.percentile(idle, 99))}

    # 1b. phase of arrival times at the laptop: this run and every other complete idle scenario in pi_runs/
    for rdir in sorted(PI_RUNS.glob("pi_run_*")):
        try:
            b, _, bnd = beacon_ms(rdir)
        except (FileNotFoundError, AttributeError):
            continue
        for mode, pid in pids(rdir).items():
            try:
                x, log = arrivals(pid)
            except FileNotFoundError:
                continue
            if len(x) < sum(PER_SCENARIO):
                continue                                      # scenario not completed (aborted run)
            idle = x[PER_SCENARIO[0] + PER_SCENARIO[1]: sum(PER_SCENARIO)]
            b2b = x[PER_SCENARIO[0]: PER_SCENARIO[0] + PER_SCENARIO[1]][-1000:]
            T = b / 1000
            k = np.round(np.diff(idle) * 1000 / b).astype(int)
            res["phase"].append({"run": rdir.name, "band": bnd, "mode": mode, "log": log.name,
                                 "R_beacon": R(idle, T), "R_minus": R(idle, T - 1e-4), "R_plus": R(idle, T + 1e-4),
                                 "R_b2b": R(b2b, T), "five_or_six": float(np.mean((k == 5) | (k == 6)))})

    # 2. RSU time against the idle gap before each back-to-back message
    for mode in ("faithful", "optimized"):
        rsu = S[ids[("RSU", mode, "b2b")]]
        net, on, enc = (S[ids[(n, mode, "b2b")]] for n in ("Network", "OnSign", "Encode"))
        gap = net[:-1] / 2 + on[1:] + enc[1:]
        r = rsu[1:]
        rho = float(np.corrcoef(np.argsort(np.argsort(gap)), np.argsort(np.argsort(r)))[0, 1])
        idx = np.digitize(gap, GAP_BINS)
        bins = [(GAP_BINS[i - 1], GAP_BINS[i], float(np.median(r[idx == i])), int((idx == i).sum()))
                for i in range(1, len(GAP_BINS)) if (idx == i).sum() >= 50]
        res["rsu"][mode] = {"spearman": rho, "bins": bins, "b2b": float(np.median(rsu)),
                            "idle": float(np.median(S[ids[("RSU", mode, "idle")]]))}

    ph = res["phase"]
    res["beacon_supported"] = bool(ph) and all(p["R_beacon"] >= 0.5 and max(p["R_minus"], p["R_plus"]) < 0.2
                                               and p["R_b2b"] < 0.2 for p in ph) \
        and all(v["within"] >= 0.95 for v in res["net"].values())
    f = res["rsu"]["faithful"]
    res["rsu_idle_supported"] = f["spearman"] > 0.2 and all(a[2] <= b[2] for a, b in zip(f["bins"], f["bins"][1:])) \
        and all(v["idle"] > v["b2b"] for v in res["rsu"].values())

    rows = []
    for p in ph:
        rows.append([f"{p['band']}, {p['mode']}, after idle", "arrival phase R at T = beacon",
                     f"{p['R_beacon']:.3f}", f"T ± 0.1 ms: {p['R_minus']:.3f} / {p['R_plus']:.3f}; "
                     f"back-to-back: {p['R_b2b']:.3f}; gaps of 5 or 6 beacons: {100 * p['five_or_six']:.1f} %"])
    for mode, v in res["net"].items():
        rows.append([f"{band}, {mode}, after idle", "network ≤ base + one beacon + 5 ms",
                     f"{100 * v['within']:.1f} %", f"base {v['base']:.4f} ms, median {v['median_idle']:.4f} ms, "
                     f"p99 {v['p99']:.4f} ms"])
    for mode, v in res["rsu"].items():
        rows.append([f"RSU, {mode}", "Spearman(idle gap, RSU time)", f"{v['spearman']:.2f}",
                     "; ".join(f"gap {lo:g}–{hi:g} ms: {med:.4f} ms (n = {n})" for lo, hi, med, n in v["bins"])
                     + f"; after idle: {v['idle']:.4f} ms"])
    write_table("testbed_idle_effects", ["Data", "Test", "Value", "Details"], rows,
                caption="Effects of idle periods: Wi-Fi beacon timing and RSU CPU idle", align="lllp{7cm}",
                sources=[e2e_csv] + sorted({MAC_LOGS / p["log"] for p in ph}), out_dir=out_dir,
                notes=[f"Beacon interval {beacon:.1f} ms (100 TU) and DTIM {dtim}, from the vehicle's recorded "
                       f"`iw dev wlan0 link`. R = mean resultant length of the arrival times at the laptop modulo T "
                       f"(1 = one phase, near 0 = spread evenly).",
                       "Idle gap before a back-to-back message, estimated on the vehicle: half the previous network "
                       "round trip + On-SignCryption + encoding; bins with fewer than 50 messages are left out."])
    return res


def main(argv=None) -> None:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    from analysis.common import latest_csv
    res = analyse(latest_csv("e2e", "linux-armv7l-armhf32", RAW_DIR))
    print((TABLE_DIR / "testbed_idle_effects.md").read_text())
    print("beacon hypothesis supported:", res["beacon_supported"], "| RSU idle hypothesis supported:",
          res["rsu_idle_supported"])


if __name__ == "__main__":
    main()
