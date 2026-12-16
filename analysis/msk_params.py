"""Parameters of the msk protection: fuzzy-extractor stages and what the RTA stores after Setup.

Every size is measured from the library: a real Setup is run with the emulated source and the
byte lengths of the produced values are taken with len(). Code parameters come from the BCH
object itself (``bch.default_code``), the vote count from ``puf.ENROLL_VOTES``.

Usage: python -m analysis.msk_params [--host LABEL] [--quick]
Writes results/raw/msk_params_<host>_<ts>.csv (+ _env.json) and results/tables/msk_params.{md,tex}
(two tables: fuzzy-extractor stages, RTA storage after Setup).
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone

from psoosc import ec, scheme
from psoosc.bch import default_code
from psoosc.biometric import DEFAULT_D, DEFAULT_SIGMA, TEMPLATE_BITS
from psoosc.encoding import enc_point
from psoosc.fuzzy import puf_code
from psoosc.msk import EmulatedKeySource
from psoosc.puf import DEFAULT_P_NOISE, ENROLL_VOTES

from analysis.common import TABLE_DIR, read_rows, write_table
from bench.common import QUICK_DIR, RAW_DIR, default_host
from scripts.env_report import collect_env


def measure() -> list[dict]:
    code = default_code()
    src = EmulatedKeySource()
    e = src.enroll()                                  # sizes of T_TA, A_TA, tau_TA, B_TA
    s = ec.rand_scalar()
    record = scheme.protect_msk(s, ec.mul_G(s), src)  # what the RTA keeps
    del s
    pc = puf_code()
    o = pc.outer
    rows = [
        {"kind": "stage", "item": "bio", "input": f"template b ({TEMPLATE_BITS} bits)",
         "code": f"BCH({code.n_full}, {code.k_full}) over GF(2^{code.m}), shortened",
         "n": code.n, "k": code.k, "t": code.t,
         "guaranteed": f"any ≤ {code.t} bit errors ({100 * code.t / code.n:.1f} %)",
         "entropy_loss_bits": code.n - code.k, "remaining_key_bits": code.k,
         "helper": "tau_TA", "helper_bytes": len(e.tau_TA), "output": "T_TA", "output_bytes": len(e.T_TA),
         "votes_enrol": 1, "votes_recover": 1},
        {"kind": "stage", "item": "puf", "input": f"PUF response R_TA ({src.puf.response_bits} bits)",
         "code": f"Rep({pc.r}) ∘ BCH({o.n}, {o.k}) over GF(2^{o.m})",
         "n": pc.n, "k": pc.k, "t": f"{pc.t_outer} triples",
         "guaranteed": f"any ≤ {(pc.t_outer + 1) * (pc.r // 2 + 1) - 1} bit errors, or ≤ {pc.t_outer} wrong triples",
         "entropy_loss_bits": pc.n - pc.k, "remaining_key_bits": pc.k,
         "helper": "B_TA", "helper_bytes": len(e.B_TA), "output": "A_TA", "output_bytes": len(e.A_TA),
         "votes_enrol": ENROLL_VOTES, "votes_recover": 1},
    ]
    stored = {"P_pub": len(enc_point(record.P_pub)), "tau_TA": len(record.tau_TA), "B_TA": len(record.B_TA),
              "ch_TA": len(record.ch_TA), "D_TA": len(record.D_TA)}
    rows += [{"kind": "stored", "item": k, "bytes": v} for k, v in stored.items()]
    rows.append({"kind": "stored", "item": "total", "bytes": sum(stored.values())})
    return rows


def tables(path, out_dir) -> str:
    data = read_rows(path)
    st = [r for r in data if r["kind"] == "stage"]
    names = {"bio": "Biometric: (T_TA, τ_TA) = FGen(b)", "puf": "PUF: (A_TA, B_TA) = FGen(R_TA)"}
    t1 = [[names[r["item"]], r["input"], r["code"], f"({r['n']}, {r['k']}, {r['t']})", r["guaranteed"],
           f"{r['helper'].replace('tau_TA', 'τ_TA')} = {r['helper_bytes']}", f"{r['output']} = {r['output_bytes']}",
           f"{r['votes_enrol']} / {r['votes_recover']}", r["entropy_loss_bits"], f"≤ {r['remaining_key_bits']}"]
          for r in st]
    md = write_table("msk_params",
                     ["Stage", "Input", "Code", "(n, k, t)", "Always corrected", "Helper data (B)",
                      "Output (B)", "Readings enrol / recover", "Entropy loss n − k (bits)",
                      "Remaining key entropy (bits)"],
                     t1, caption="Fuzzy-extractor stages of the msk protection (code-offset construction)",
                     sources=[path], out_dir=out_dir, align="lllrrrrrrr",
                     notes=["Helper data = code-offset sketch (⌈n/8⌉ B) ‖ extractor seed (16 B). "
                            "Output = SHAKE-256(seed ‖ w), 32 B.",
                            "PUF stage: each outer BCH bit is repeated 3 times and decoded by majority; the outer code "
                            "corrects any 10 wrong triples. Typical tolerance: see the success-rate table.",
                            "Readings: the PUF enrolment reference is the bitwise majority of 11 evaluations; "
                            "the biometric is enrolled from the reference feature vector. RG2 uses one reading each.",
                            "Remaining key entropy: H∞(w) − (n − k) ≤ k bits for an n-bit input; the 32 B output "
                            "carries at most 256 bits.",
                            "Biometric templates have limited entropy (≤ 40 bits left after the sketch here). The key "
                            "strength of A_TA comes from the PUF stage (≤ 421 bits, capped at 256 by the 32 B output); "
                            "H1(A_TA ‖ B_TA ‖ T_TA ‖ P_pub) takes both A_TA and T_TA.",
                            f"Emulation defaults: d = {DEFAULT_D}, σ = {DEFAULT_SIGMA}, p_noise = {DEFAULT_P_NOISE}."])
    sto = [r for r in data if r["kind"] == "stored"]
    labels = {"P_pub": "P_pub (SEC1 compressed)", "tau_TA": "τ_TA", "B_TA": "B_TA", "ch_TA": "ch_TA = H2(s ‖ D_TA)",
              "D_TA": "D_TA = H1(…) ⊕ s", "total": "Total"}
    t2 = [[labels[r["item"]], r["bytes"]] for r in sto]
    md += "\n" + write_table("msk_params", ["Stored by the RTA after Setup", "Size (B)"], t2,
                             caption="RTA storage after Setup: (P_pub, τ_TA, B_TA, ch_TA, D_TA); s and T_TA deleted",
                             sources=[path], out_dir=out_dir, append=True, label="msk_stored")
    return md


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=default_host())
    ap.add_argument("--quick", action="store_true", help="write to results/quick/ (testing only)")
    ns = ap.parse_args(argv)
    raw_dir = QUICK_DIR if ns.quick else RAW_DIR
    out_dir = QUICK_DIR / "tables" if ns.quick else TABLE_DIR

    rows = measure()
    keys = list(dict.fromkeys(k for r in rows for k in r))
    raw_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    csv_path = raw_dir / f"msk_params_{ns.host}_{ts}.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    env = collect_env(vars(ns))
    env.update({"bench": "msk_params", "host_label": ns.host, "csv": csv_path.name})
    (raw_dir / f"msk_params_{ns.host}_{ts}_env.json").write_text(json.dumps(env, indent=2, default=str) + "\n")
    print(f"wrote {csv_path}")
    print(tables(csv_path, out_dir))


if __name__ == "__main__":
    main()
