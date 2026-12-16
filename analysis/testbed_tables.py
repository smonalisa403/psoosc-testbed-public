"""Paper tables of the testbed section (M8), from the CSVs in results/raw/ only.

    testbed_primitives  primitives on the Pi (vehicle) and the Mac (RSU/RTA), median and p95
                        (B-FAIL Table VIII style, part 1), incl. the pairing / modexp rows of M6
    testbed_phases      protocol phases on both devices, faithful and optimized D6 modes (Table VIII, part 2)
    testbed_e2e         end-to-end signcryption over Wi-Fi: back-to-back and after idle, per-component
                        median and p95, plus delivery counts and the late/lost rate (B-FAIL Table IX style)
    testbed_regrev      registration RG1-RG3 over Wi-Fi, revocation-to-rejection, Trace

All times in ms, 4 decimals (analysis.common.ms). Usage: python -m analysis.testbed_tables
"""

from __future__ import annotations

import argparse
from pathlib import Path

from analysis.common import TABLE_DIR, current_rows, latest_csv, merged_rows, ms, read_rows, write_table
from bench.common import RAW_DIR

PI_HOST, MAC_HOST = "linux-armv7l-armhf32", "darwin-arm64"

PRIMS = [  # (row name, label, Table V class or "")
    ("mul_G", "k·P, fixed base", "Esmc"), ("mul", "k·Q, arbitrary point", "Esmc"),
    ("point_add", "Point addition", "Eepac"), ("compress", "Point compression", ""),
    ("decompress", "Point decompression + check", ""), ("mul_mod", "Multiplication mod q", "Emmc"),
    ("add_mod", "Addition mod q", ""), ("inv", "Inversion mod q", "Einvc"),
    ("H1", "H1 (SHA-256)", "Ehc"), ("H2", "H2 (SHA-256)", "Ehc"), ("H3", "H3 (SHAKE-256 on a point)", "Ehc"),
    ("H4", "H4 (SHA-512 mod q)", "Ehc"), ("H5", "H5 (SHAKE-256 on a point)", "Ehc"),
    ("H6", "H6 (SHA-512 mod q)", "Ehc"), ("ct_encode", "Encode γ", ""), ("ct_decode", "Decode γ", ""),
    ("protect_msk", "Protect msk (bio + PUF, Setup)", ""), ("recover_msk", "Recover msk (bio + PUF, RG2)", ""),
    ("pairing", "Bilinear pairing, BLS12-381", "Ebpc"),
    ("modexp_3072_e256", "Mod. exponentiation, 3072-bit, 256-bit exp.", "Eexc"),
    ("modexp_1024_e256", "Mod. exponentiation, 1024-bit, 256-bit exp.*", ""),
    ("modexp_2048_e256", "Mod. exponentiation, 2048-bit, 256-bit exp.*", ""),
    ("modexp_1024_full", "Mod. exponentiation, 1024-bit, full exp.*", ""),
    ("bls_g1_mul", "k·P in G1 of BLS12-381*", ""),
]

PHASES = [  # (name, label, runs on)
    ("Setup", "Setup (incl. msk protection)", "RTA"), ("RG1", "RG1", "Vehicle"),
    ("RG2", "RG2 (incl. msk recovery)", "RTA"), ("RG3", "RG3", "Vehicle"),
    ("RG4_req", "RG4 request", "RSU"), ("RG4_RTA", "RG4 issue (incl. msk recovery)", "RTA"),
    ("RG4_check", "RG4 check", "RSU"), ("OffSign", "Off-SignCryption", "Vehicle"),
    ("OnSign", "On-SignCryption", "Vehicle"), ("UnSign_single", "Un-SignCryption, n = 1", "RSU"),
    ("Verify_indiv", "Individual verification", "RSU"), ("Trace", "Trace (incl. msk recovery)", "RTA"),
]

E2E = [("OnSign", "On-SignCryption (Pi)"), ("Encode", "Encode γ + frame (Pi)"),
       ("Network", "Network round trip (Wi-Fi)"), ("RSU", "RSU decode + Un-Sign (Mac)"), ("Total", "Total")]

REGREV = [
    ("registration", "RG1", "RG1 on the vehicle"), ("registration", "RG2_RTT", "RG2 round trip"),
    ("registration", "RG2_RTA", "  of which RTA processing (RG2)"), ("registration", "RG2_net", "  of which network"),
    ("registration", "RG3", "RG3 on the vehicle"), ("registration", "Total_RG1-RG3", "Registration RG1–RG3"),
    ("registration", "Publish_RTT", "IV-F Register round trip"), ("registration", "Publish_RTA", "  of which RTA (DSMT + block)"),
    ("registration", "Total_with_ledger", "Registration incl. ledger write"),
    ("revocation", "RTA_revoke", "RTA IV-F Revoke (leaves, root, block)"), ("revocation", "Revoke_net", "Revoke request network"),
    ("revocation", "OnSign", "On-SignCryption of the next message"), ("revocation", "RSU_reject", "RSU rejects (PID revoked)"),
    ("revocation", "Msg_net", "Message network"), ("revocation", "Total", "Revocation-to-rejection"),
    ("trace", "Trace_RTA", "RTA Trace (msk recovery + RID)"), ("trace", "Trace_RTT", "Trace round trip"),
]


def _prim_rows(host: str, raw_dir: Path) -> tuple[dict, list[Path]]:
    rows, files = {}, []
    try:
        data, files = merged_rows("primitives", host, raw_dir)
        rows.update({r["name"]: r for r in data})
    except FileNotFoundError:
        pass
    try:
        f = latest_csv("baseline_prims", host, raw_dir)
        rows.update({r["name"]: r for r in read_rows(f)})
        files = files + [f]
    except FileNotFoundError:
        pass
    return rows, files


def primitives(raw_dir: Path = RAW_DIR, out_dir: Path = TABLE_DIR) -> dict:
    pi, pf = _prim_rows(PI_HOST, raw_dir)
    mac, mf = _prim_rows(MAC_HOST, raw_dir)
    rows, data = [], {}
    for name, label, cls in PRIMS:
        if name not in pi and name not in mac:
            continue
        cells = []
        for d in (pi, mac):
            cells += [ms(d[name]["median_ns"]), ms(d[name]["p95_ns"])] if name in d else ["—", "—"]
        data[name] = {h: float(d[name]["median_ns"]) if name in d else None for h, d in (("pi", pi), ("mac", mac))}
        rows.append([label, cls] + cells)
    missing_pi = [n for n, _, _ in PRIMS if n in mac and n not in pi]
    write_table("testbed_primitives", ["Operation", "Class", "Pi median", "Pi p95", "Mac median", "Mac p95"], rows,
                caption="Primitive operations on the vehicle (Raspberry Pi 4) and the RSU/RTA (MacBook Air M2), ms",
                sources=pf + mf, out_dir=out_dir, align="llrrrr",
                notes=["100 warm-up + 5 × 1000 timed calls each, fresh random inputs; P-256 for the scheme, |m| = 100 B. "
                       "Pi: 32-bit armhf CPython 3.11 at a fixed 600 MHz; Mac: CPython 3.13.",
                       "Class: the Table V operation class the row prices (comparison tables). * reference only."]
                + (["— = not yet measured on the Pi."] if missing_pi else []))
    return {"data": data, "missing_pi": missing_pi}


def phases(raw_dir: Path = RAW_DIR, out_dir: Path = TABLE_DIR) -> dict:
    per_host, files = {}, []
    for host in (PI_HOST, MAC_HOST):
        rows, _ = merged_rows("phases", host, raw_dir)
        rows = current_rows(rows, "phases")
        per_host[host] = {(r["name"], r["mode"]): r for r in rows}
        files += sorted({raw_dir / r["source_csv"] for r in rows})
    out_rows, data = [], {}
    for name, label, where in PHASES:
        cells = []
        for host in (PI_HOST, MAC_HOST):
            for mode in ("faithful", "optimized"):
                r = per_host[host].get((name, mode))
                cells.append(ms(r["median_ns"]) + " / " + ms(r["p95_ns"]) if r else "—")
                data[(name, host, mode)] = (float(r["median_ns"]), float(r["p95_ns"])) if r else None
        out_rows.append([label, where] + cells)
    write_table("testbed_phases", ["Phase", "Runs on", "Pi faithful", "Pi optimized", "Mac faithful", "Mac optimized"],
                out_rows, caption="Protocol phases on both devices, median / p95 (ms), D6 paper-faithful and optimized modes",
                sources=sorted(set(files)), out_dir=out_dir, align="llrrrr",
                notes=["Every phase was measured on both devices; in the deployment the vehicle phases run on the Pi and "
                       "the RSU/RTA phases on the Mac. 100 warm-up + 5 × 1000 timed calls each.",
                       "Optimized mode (D6): cached Q_rsu, (μ_v + x_v) and (μ_rsu + x_rsu)^−1; mode-independent phases "
                       "were measured in both runs. Un-SignCryption reads the PID from the ledger (warm cache)."])
    return data


def e2e(raw_dir: Path = RAW_DIR, out_dir: Path = TABLE_DIR) -> dict:
    f = latest_csv("e2e", PI_HOST, raw_dir)
    rows = read_rows(f)
    env = (f.with_name(f.stem + "_env.json")).read_text()
    import json
    env = json.loads(env)
    d = {(r["name"], r["mode"], r["scenario"]): r for r in rows}
    out_rows, data = [], {}
    for mode in ("faithful", "optimized"):
        for name, label in E2E:
            cells = []
            for sc in ("b2b", "idle"):
                r = d[(name, mode, sc)]
                cells += [ms(r["median_ns"]), ms(r["p95_ns"])]
                data[(name, mode, sc)] = (float(r["median_ns"]), float(r["p95_ns"]))
            out_rows.append([f"{mode.capitalize()}: {label}"] + cells)
    e = env["e2e"]
    n_b2b, n_idle, idle_ms = e["n_b2b"], e["n_idle"], e["idle_ms"]
    write_table("testbed_e2e", ["Component", "Back-to-back median", "Back-to-back p95",
                                f"After {idle_ms} ms idle median", f"After {idle_ms} ms idle p95"], out_rows,
                caption="End-to-end signcryption over Wi-Fi, vehicle (Pi) to RSU (Mac), ms",
                sources=[f], out_dir=out_dir, align="lrrrr",
                notes=[f"{n_b2b} messages back to back and {n_idle} messages each after {idle_ms} ms of idle time, per mode, "
                       f"after 100 warm-up messages; |m| = {e['msg_len']} B, γ = {e['ciphertext_bytes']} B "
                       f"+ {e['frame_overhead_bytes']} B framing over TCP.",
                       "Total = On-SignCryption + Encode + Network + RSU for every message; the medians of the "
                       "components do not add up to the median of the total.",
                       "Offline tokens were precomputed (pool), so Off-SignCryption is not on the message path."])
    deliv = []
    for mode in ("faithful", "optimized"):
        for sc, label in (("b2b", "back-to-back"), ("idle", f"after {idle_ms} ms idle")):
            r = d[("Total", mode, sc)]
            sent, acc, stale, to = (int(r[k]) for k in ("sent", "accepted", "stale", "timeouts"))
            rate = 100 * (stale + to) / sent
            data[("delivery", mode, sc)] = (sent, acc, stale, to, rate)
            deliv.append([mode, label, sent, acc, stale, to, f"{rate:.2f} %"])
    write_table("testbed_e2e", ["Mode", "Scenario", "Sent", "Accepted", "Late (stale, > ΔT)", "Lost (timeout)",
                                "Late-or-lost rate"], deliv,
                caption="Delivery over Wi-Fi with the freshness window ΔT = 2000 ms", sources=[f], out_dir=out_dir,
                align="llrrrrr", append=True, label="testbed-e2e-delivery",
                notes=["Late: answered by the RSU but rejected because |now − Ts| > ΔT; lost: no reply within 10 s "
                       "(the client reconnects and continues). No other verdict occurred."])
    data["env"] = env
    data["csv"] = f.name
    return data


def regrev(raw_dir: Path = RAW_DIR, out_dir: Path = TABLE_DIR) -> dict:
    f = latest_csv("testbed", PI_HOST, raw_dir)
    rows = read_rows(f)
    d = {(r["part"], r["name"]): r for r in rows}
    out_rows, data = [], {}
    for part, name, label in REGREV:
        r = d[(part, name)]
        data[(part, name)] = (float(r["median_ns"]), float(r["p95_ns"]))
        out_rows.append([part.capitalize(), label, ms(r["median_ns"]), ms(r["p95_ns"]), r["n_samples"]])
    rev = d[("revocation", "Total")]
    tr = d[("trace", "Trace_RTA")]
    data["revocation_counts"] = (int(rev["sent"]), int(rev["rejected_revoked"]), int(rev["timeouts"]))
    data["trace_counts"] = (int(tr["rid_mismatch"]), int(tr["distinct_pids"]))
    data["timeouts"] = {p: int(d[(p, n)]["timeouts"]) for p, n in (("registration", "RG1"), ("revocation", "Total"),
                                                                     ("trace", "Trace_RTA"))}
    write_table("testbed_regrev", ["Part", "Step", "Median (ms)", "p95 (ms)", "Samples"], out_rows,
                caption="Registration, revocation-to-rejection and Trace over Wi-Fi (vehicle on the Pi, RTA/RSU on the Mac)",
                sources=[f], out_dir=out_dir, align="llrrr",
                notes=["Optimized mode; 100 warm-up + 5 × 1000 timed samples per part, measured on the vehicle; RTA/RSU "
                       "rows are the servers' own processing times returned in their replies.",
                       f"Revocation: {data['revocation_counts'][1]} of {data['revocation_counts'][0]} next messages "
                       f"rejected as revoked; Trace: {data['trace_counts'][0]} wrong RIDs over "
                       f"{data['trace_counts'][1]} pseudonyms; timeouts: {sum(data['timeouts'].values())}.",
                       "The RTA and RSU share one local ledger, so the Revoke block reaches the RSU without network "
                       "delay (block dissemination is not included)."])
    data["csv"] = f.name
    return data


def make_all(raw_dir: Path = RAW_DIR, out_dir: Path = TABLE_DIR) -> dict:
    return {"primitives": primitives(raw_dir, out_dir), "phases": phases(raw_dir, out_dir),
            "e2e": e2e(raw_dir, out_dir), "regrev": regrev(raw_dir, out_dir)}


def main(argv=None) -> None:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    make_all()
    for name in ("testbed_primitives", "testbed_phases", "testbed_e2e", "testbed_regrev"):
        print((TABLE_DIR / f"{name}.md").read_text())


if __name__ == "__main__":
    main()
