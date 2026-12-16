"""Communication cost: exact serialized sizes from the real encoder vs the paper's size convention.

Each message is produced by the library (a real registration and a real signcryption) and its
size is ``len(msg.to_bytes())``. The paper convention is |G| = 77 B, |Zq| = 32 B, |m| = 100 B,
|ID| = 16 B, |T| = 16 B.

Usage: python -m analysis.comm_cost [--host LABEL] [--msg-lens 100 50 200] [--quick]
Writes results/raw/comm_cost_<host>_<ts>.csv (+ _env.json) and results/tables/comm_cost.{md,tex}.
"""

from __future__ import annotations

import argparse
import csv
import json
import secrets
from datetime import datetime, timezone

from psoosc.pseudonym import LedgerDirectory
from psoosc.encoding import Ciphertext
from psoosc.rsu import RSU
from psoosc.rta import make_system
from psoosc.vehicle import Vehicle

from analysis.common import TABLE_DIR, write_table
from bench.common import QUICK_DIR, RAW_DIR, default_host
from scripts.env_report import collect_env

PAPER = {"G": 77, "Zq": 32, "ID": 16, "T": 16}


def paper_size(fields: list[str], msg_len: int) -> int:
    return sum(msg_len if f == "m" else PAPER[f] for f in fields)


def measure(msg_len: int) -> list[dict]:
    rta, registry, directory = make_system(msg_len=msg_len)
    rsu = RSU(secrets.token_bytes(16), rta.params, LedgerDirectory(registry, rta))
    rg4_req = rsu.make_request()
    rg4_resp = rta.register_rsu(rg4_req)
    rsu.finish_registration(rg4_resp)
    v = Vehicle(secrets.token_bytes(16), rta.params, directory)
    rg1_req = v.make_request()
    rg2_resp = rta.register_vehicle(rg1_req)
    v.finish_registration(rg2_resp)
    ct = v.signcrypt(secrets.token_bytes(msg_len), rsu.ID_rsu)
    wire = ct.to_bytes()
    assert rsu.unsigncrypt([wire])[0].accepted
    assert len(wire) == Ciphertext.wire_size(msg_len)

    msgs = [
        ("RG1 request (PID, X_v)", "vehicle → RTA", rg1_req.to_bytes(), ["ID", "G"]),
        ("RG2 response (R_v, μ_v)", "RTA → vehicle", rg2_resp.to_bytes(), ["G", "Zq"]),
        ("RG4 request (X_rsu, ID_rsu)", "RSU → RTA", rg4_req.to_bytes(), ["G", "ID"]),
        ("RG4 response (R_rsu, μ_rsu)", "RTA → RSU", rg4_resp.to_bytes(), ["G", "Zq"]),
        ("γ = (PID, δ, β, M_v, Ts)", "vehicle → RSU", wire, ["ID", "m", "Zq", "G", "T"]),
    ]
    rows = []
    for name, direction, data, fields in msgs:
        if not name.startswith("γ") and msg_len != 100:
            continue  # registration messages do not depend on |m|
        rows.append({"message": name, "direction": direction, "msg_len": msg_len,
                     "measured_bytes": len(data), "paper_fields": "+".join(fields),
                     "paper_bytes": paper_size(fields, msg_len)})
    return rows


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=default_host())
    ap.add_argument("--msg-lens", type=int, nargs="+", default=[100, 50, 200])
    ap.add_argument("--quick", action="store_true", help="write to results/quick/ (testing only)")
    ns = ap.parse_args(argv)
    raw_dir = QUICK_DIR if ns.quick else RAW_DIR
    out_dir = QUICK_DIR / "tables" if ns.quick else TABLE_DIR

    rows = [r for L in ns.msg_lens for r in measure(L)]
    raw_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    csv_path = raw_dir / f"comm_cost_{ns.host}_{ts}.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    env = collect_env(vars(ns))
    env.update({"bench": "comm_cost", "host_label": ns.host, "csv": csv_path.name,
                "paper_convention_bytes": {**PAPER, "m": "msg_len"}})
    (raw_dir / f"comm_cost_{ns.host}_{ts}_env.json").write_text(json.dumps(env, indent=2, default=str) + "\n")
    print(f"wrote {csv_path}")

    headers = ["Message", "Direction", "|m| (B)", "Measured (B)", "Paper convention", "Paper (B)"]
    table = [[r["message"], r["direction"], r["msg_len"] if r["message"].startswith("γ") else "–",
              r["measured_bytes"], " + ".join(f"|{f}|" for f in r["paper_fields"].split("+")),
              r["paper_bytes"]]
             for r in rows]
    print(write_table("comm_cost", headers, table, caption="Communication cost: serialized size vs paper convention",
                      sources=[csv_path], out_dir=out_dir,
                      notes=["Measured: SEC1-compressed points (33 B), 32 B scalars, 16 B IDs, 8 B Ts (D5).",
                             "Paper convention: |G| = 77 B, |Zq| = 32 B, |ID| = 16 B, |T| = 16 B."]))


if __name__ == "__main__":
    main()
