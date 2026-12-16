"""Comparison with the schemes [14]-[16], [24]-[27] (M6): Table V counts priced with measured primitives.

Inputs (never typed by hand):
    baselines/opcounts.yaml                      Table V counts, Table VI lengths (transcribed from the paper)
    results/raw/primitives_<host>_*.csv          Esmc, Eepac, Ehc, Emmc, Einvc (merged, latest row wins)
    results/raw/baseline_prims_<host>_*.csv      Ebpc (pairing), Eexc (modexp)
    results/raw/phases_<pi>_*.csv                PS-OOSC measured on the vehicle (Off/On-SignCryption)
    results/raw/batch_<mac>_*.csv                PS-OOSC measured batch Un-SignCryption on the RSU
Vehicle-side phases (offline, online, total) are priced with the Pi's primitives; Un-SignCryption with
the Mac's (the RSU). A cost that needs a primitive not yet measured on that device is shown as "—" and is
never estimated; figures that would need such a cost are not drawn (the script says which).

Outputs: results/tables/comparison_{prices,sign,unsign,comm,paper_check}.{md,tex},
         results/figures/comparison_{offline,online,total,unsign,comm}.pdf

Usage: python -m analysis.comparison [--pi-host LABEL] [--mac-host LABEL]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from analysis.common import TABLE_DIR, current_rows, latest_csv, merged_rows, ms, read_rows, write_table
from bench.common import RAW_DIR, REPO

OPCOUNTS = REPO / "baselines" / "opcounts.yaml"
FIG_DIR = REPO / "results" / "figures"
CLASSES = ("Ehc", "Eepac", "Esmc", "Eexc", "Einvc", "Emmc", "Ebpc")
PI_HOST, MAC_HOST = "linux-armv7l-armhf32", "darwin-arm64"
N_POINTS = (1, 10, 50, 100, 200, 500)
CLASS_LABELS = {"Ehc": "Ehc hash", "Eepac": "Eepac point addition", "Esmc": "Esmc scalar multiplication",
                "Eexc": "Eexc modular exponentiation", "Einvc": "Einvc inversion mod q",
                "Emmc": "Emmc multiplication mod q", "Ebpc": "Ebpc bilinear pairing"}


def load_opcounts(path: Path = OPCOUNTS) -> dict:
    return yaml.safe_load(path.read_text())


# ------------------------------------------------------------------ prices
def prices(host: str, spec: dict, raw_dir: Path = RAW_DIR) -> tuple[dict[str, float | None], list[Path]]:
    """{class: median ns or None} for one device, from its primitives and baseline_prims CSVs."""
    rows: dict[str, dict] = {}
    used: list[Path] = []
    try:
        prim, files = merged_rows("primitives", host, raw_dir)
        rows.update({r["name"]: r for r in prim})
        used += files
    except FileNotFoundError:
        pass
    try:
        f = latest_csv("baseline_prims", host, raw_dir)
        rows.update({r["name"]: {**r, "source_csv": f.name} for r in read_rows(f)})
        used.append(f)
    except FileNotFoundError:
        pass
    out = {}
    for cls, name in spec["pricing"].items():
        out[cls] = float(rows[name]["median_ns"]) if name in rows else None
    return out, used


def cost(counts, price: dict[str, float | None], n: int | None = None) -> float | None:
    """Σ count × price (ns). counts: {op: c} or, with n, {op: [a, b]} meaning a·n + b. None if a needed
    price is missing; 'NA' (no such phase) gives 0."""
    if counts == "NA":
        return 0.0
    total = 0.0
    for op, c in counts.items():
        k = (c[0] * n + c[1]) if n is not None else c
        if k == 0:
            continue
        if price.get(op) is None:
            return None
        total += k * price[op]
    return total


def fmt_counts(counts, unsign: bool = False) -> str:
    if counts == "NA":
        return "NA"
    parts = []
    for op in CLASSES:
        if op not in counts:
            continue
        c = counts[op]
        if unsign:
            a, b = c
            coef = (f"{a}n" if a != 1 else "n") if a else ""
            if b:
                coef = f"({coef} {'+' if b > 0 else '−'} {abs(b)})" if coef else str(b)
            parts.append(f"{coef}{op}")
        else:
            parts.append(f"{c}{op}")
    return " + ".join(parts)


def _plain_ms_ticks(axis) -> None:
    """Log-scale time axis: tick labels as plain ms values (0.1, 1, 10, ...), not 10^k."""
    import matplotlib.ticker as mt
    axis.set_major_formatter(mt.FuncFormatter(lambda v, _: f"{v:g}"))
    axis.set_minor_formatter(mt.NullFormatter())


def cell(ns: float | None) -> str:
    return "—" if ns is None else ms(ns)


def size(ct: dict, sizes: dict) -> int:
    return sum(k * sizes[u] for u, k in ct.items())


# ------------------------------------------------------------------ measured PS-OOSC
def ours_measured_sign(pi_host: str, raw_dir: Path = RAW_DIR) -> tuple[dict, list[Path]]:
    rows, files = merged_rows("phases", pi_host, raw_dir)
    rows = current_rows(rows, "phases")
    d = {(r["name"], r["mode"]): float(r["median_ns"]) for r in rows}
    used = sorted({raw_dir / r["source_csv"] for r in rows if r["name"] in ("OffSign", "OnSign")})
    return {m: (d[("OffSign", m)], d[("OnSign", m)]) for m in ("faithful", "optimized")}, used


def ours_measured_unsign(mac_host: str, raw_dir: Path = RAW_DIR) -> tuple[dict[int, float], list[Path]]:
    rows, files = merged_rows("batch", mac_host, raw_dir)
    rows = [r for r in current_rows(rows, "batch")
            if r["name"] == "batch" and r.get("mode", "faithful") == "faithful" and r.get("k", "0") in ("0", "")]
    used = sorted({raw_dir / r["source_csv"] for r in rows})
    return {int(r["n"]): float(r["median_ns"]) for r in rows}, used


# ------------------------------------------------------------------ tables
def make_all(pi_host: str = PI_HOST, mac_host: str = MAC_HOST, raw_dir: Path = RAW_DIR,
             out_dir: Path = TABLE_DIR, fig_dir: Path = FIG_DIR) -> dict:
    spec = load_opcounts()
    pi, pi_files = prices(pi_host, spec, raw_dir)
    mac, mac_files = prices(mac_host, spec, raw_dir)
    schemes = spec["schemes"]
    out: dict = {"pi_prices": pi, "mac_prices": mac, "missing_pi": [c for c in CLASSES if pi[c] is None],
                 "missing_mac": [c for c in CLASSES if mac[c] is None]}

    # prices
    t4 = spec["table_iv_ms"]
    rows = [[CLASS_LABELS[c], spec["pricing"][c], cell(pi[c]), cell(mac[c]), f"{t4[c]:.4f}"] for c in CLASSES]
    write_table("comparison_prices", ["Operation class", "Measured as", "Pi (ms)", "Mac (ms)", "Paper Table IV (ms)"],
                rows, caption="Unit prices of the Table V operation classes (median of 5 × 1000 calls)",
                sources=pi_files + mac_files, out_dir=out_dir, align="llrrr",
                notes=["Pi: vehicle (Raspberry Pi 4, 32-bit armhf Python, fixed 600 MHz); Mac: RSU (Apple M2).",
                       "mul = P-256 k·Q for an arbitrary point; pairing = optimal ate on BLS12-381 (arkworks); "
                       "modexp_3072_e256 = GMP powmod, 3072-bit modulus, 256-bit exponent (DEVIATIONS.md, M6).",
                       "Paper Table IV: Intel Core i7-10700, as printed; not used for any result here."]
                + (["— = not yet measured on that device."] if out["missing_pi"] or out["missing_mac"] else []))

    # signcryption (vehicle, Pi prices)
    meas, meas_files = ours_measured_sign(pi_host, raw_dir)
    sign_rows, sign_vals = [], {}
    for s in schemes:
        off, on = cost(s["offline"], pi), cost(s["online"], pi)
        tot = None if off is None or on is None else off + on
        sign_vals[s["label"]] = (off, on, tot)
        sign_rows.append([s["label"], fmt_counts(s["offline"]), fmt_counts(s["online"]),
                          "NA" if s["offline"] == "NA" else cell(off), cell(on), cell(tot)])
    for m in ("faithful", "optimized"):
        off, on = meas[m]
        sign_vals[f"PS-OOSC measured ({m})"] = (off, on, off + on)
        sign_rows.append([f"PS-OOSC measured, {m}", "measured on the Pi", "", ms(off), ms(on), ms(off + on)])
    out["sign"] = sign_vals
    write_table("comparison_sign", ["Scheme", "Offline (Table V)", "Online (Table V)", "Offline (ms)",
                                    "Online (ms)", "Total (ms)"], sign_rows,
                caption="Signcryption cost on the vehicle: Table V counts priced with Pi primitives, and PS-OOSC measured",
                sources=pi_files + meas_files, out_dir=out_dir, align="lllrrr",
                notes=["Priced rows: Σ count × median Pi price (comparison prices table). Measured rows: median of the "
                       "whole Off-/On-SignCryption call on the Pi (phases table), which also contains work Table V does not "
                       "count (point compression, encoding, mod-q additions, XOR)."]
                + (["— = needs a primitive not yet measured on the Pi (Ebpc and/or Eexc); not estimated."]
                   if out["missing_pi"] else []))

    # un-signcryption (RSU, Mac prices)
    batch, batch_files = ours_measured_unsign(mac_host, raw_dir)
    un_rows, un_vals = [], {}
    for s in schemes:
        vals = [cost(s["unsign"], mac, n) for n in N_POINTS]
        un_vals[s["label"]] = vals
        un_rows.append([s["label"], fmt_counts(s["unsign"], unsign=True)] + [cell(v) for v in vals])
    meas_un = [batch.get(n) for n in N_POINTS]
    un_vals["PS-OOSC measured (batch, faithful)"] = meas_un
    un_rows.append(["PS-OOSC measured, batch US1–US3", "measured on the Mac"] + [cell(v) for v in meas_un])
    out["unsign"] = un_vals
    write_table("comparison_unsign", ["Scheme", "Table V (n ciphertexts)"] + [f"n = {n} (ms)" for n in N_POINTS],
                un_rows, caption="Un-SignCryption of n ciphertexts on the RSU: Table V counts priced with Mac primitives",
                sources=mac_files + batch_files, out_dir=out_dir, align="ll" + "r" * len(N_POINTS),
                notes=["Measured row: median of one batch Un-SignCryption call (US1–US3, ledger look-ups, faithful mode) "
                       "from the batch benchmark; — where that n was not measured."])

    # communication
    ps, ts = spec["paper_sizes_bytes"], spec["testbed_sizes_bytes"]
    comm_rows, comm_vals = [], {}
    for s in schemes:
        ct = s["ciphertext"]
        expr = " + ".join(f"{'' if k == 1 else k}|{u}|" for u, k in ct.items())
        a, b = size(ct, ps), size(ct, ts)
        comm_vals[s["label"]] = (a, b, s["paper_stated"]["ciphertext"])
        comm_rows.append([s["label"], expr, s["paper_stated"]["ciphertext"], a, b])
    ours = next(s for s in schemes if s["key"] == "ours")
    comm_csv = latest_csv("comm_cost", mac_host, raw_dir)
    measured_ct = next((int(r["measured_bytes"]) for r in read_rows(comm_csv)
                        if r["message"].startswith("γ") and r["msg_len"] == str(ps["m"])), None)
    comm_rows.append(["PS-OOSC serialized γ (measured)", "PID ‖ δ ‖ β ‖ M_v ‖ Ts", "", "", measured_ct if measured_ct else "—"])
    out["comm"] = comm_vals
    out["comm_measured"] = measured_ct
    write_table("comparison_comm", ["Scheme", "Ciphertext", "Paper Table VI (B)", "Paper convention (B)",
                                    "Testbed encoding (B)"], comm_rows,
                caption="Ciphertext length", sources=[comm_csv], out_dir=out_dir, align="llrrr",
                notes=[f"Paper convention: |G| = {ps['G']}, |Zq| = {ps['Zq']}, |m| = {ps['m']}, |ID| = {ps['ID']}, "
                       f"|T| = {ps['T']} B. Testbed encoding: |G| = {ts['G']} (SEC1-compressed P-256), |Zq| = {ts['Zq']}, "
                       f"|m| = {ts['m']}, |ID| = {ts['ID']}, |T| = {ts['T']} B.",
                       "PS-OOSC: γ = (PID, δ, β, M_v, Ts) has one group element and one scalar, so it is computed as "
                       "|G| + |Zq| + |m| + |ID| + |T|; Table VI prints 3|Zq| + |m| + |ID| + |T| = 228 B (DEVIATIONS.md, notes)."])

    # check of the transcription against the paper's own stated totals (Table IV prices)
    t4ns = {k: v * 1e6 for k, v in t4.items()}
    chk = []
    for s in schemes:
        st = s["paper_stated"]
        for ph in ("offline", "online", "total"):
            if ph not in st:
                continue
            v = (cost(s["offline"], t4ns) + cost(s["online"], t4ns)) if ph == "total" else cost(s[ph], t4ns)
            chk.append([s["label"], ph, f"{st[ph]:.4f}", f"{v / 1e6:.4f}", "yes" if abs(v / 1e6 - st[ph]) < 0.002 else "NO"])
        a, b = st["unsign"]
        ra = cost(s["unsign"], t4ns, 1) - cost(s["unsign"], t4ns, 0)
        rb = cost(s["unsign"], t4ns, 0)
        ok = abs(ra / 1e6 - a) < 0.002 and abs(rb / 1e6 - b) < 0.002
        chk.append([s["label"], "unsign", f"{a:.4f}n {'+' if b >= 0 else '−'} {abs(b):.4f}",
                    f"{ra / 1e6:.4f}n {'+' if rb >= 0 else '−'} {abs(rb) / 1e6:.4f}", "yes" if ok else "NO"])
        ct_calc = size(s.get("ciphertext_table_vi", s["ciphertext"]), ps)
        chk.append([s["label"], "ciphertext (B)", st["ciphertext"], ct_calc, "yes" if ct_calc == st["ciphertext"] else "NO"])
    out["paper_check"] = chk
    write_table("comparison_paper_check", ["Scheme", "Quantity", "Stated in Section VI", "Recomputed from Tables IV–VI", "Match"],
                chk, caption="Check: the paper's stated costs recomputed from its own Table IV prices and Table V/VI counts",
                sources=[OPCOUNTS], out_dir=out_dir, align="llrrl",
                notes=["A mismatch is either a transcription error here or an inconsistency in the paper; each one is "
                       "explained in DEVIATIONS.md (notes for the authors)."])

    out["figures"] = figures(out, fig_dir, pi_files + meas_files, mac_files + batch_files, [comm_csv])
    return out


# ------------------------------------------------------------------ figures
def figures(out: dict, fig_dir: Path, pi_src: list[Path], mac_src: list[Path], comm_src: list[Path]) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig_dir.mkdir(parents=True, exist_ok=True)
    made, skipped = [], []

    def save(fig, name, sources):
        path = fig_dir / f"{name}.pdf"
        fig.savefig(path, bbox_inches="tight", metadata={"Subject": "generated from " + ", ".join(p.name for p in sources),
                                                         "CreationDate": None})   # reproducible bytes
        plt.close(fig)
        made.append(path.name)

    for i, ph in enumerate(("offline", "online", "total")):
        vals = {k: v[i] for k, v in out["sign"].items()}
        if any(v is None for v in vals.values()):
            skipped.append(f"comparison_{ph}.pdf (needs Pi prices for {', '.join(out['missing_pi'])})")
            continue
        labels = [k for k, v in vals.items() if not (ph == "offline" and v == 0)]
        fig, ax = plt.subplots(figsize=(6.4, 3.2))
        y = [vals[k] / 1e6 for k in labels]
        colors = ["#4c72b0" if "PS-OOSC" not in k else "#dd8452" for k in labels]
        ax.bar(range(len(labels)), y, color=colors)
        ax.set_xticks(range(len(labels)), [k.replace(" et al.", "").replace("PS-OOSC ", "PS-OOSC\n") for k in labels],
                      rotation=45, ha="right", fontsize=7)
        ax.set_yscale("log")
        _plain_ms_ticks(ax.yaxis)
        ax.set_ylabel(f"{ph.capitalize()} signcryption (ms, Pi)")
        ax.grid(axis="y", alpha=0.3, which="both")
        save(fig, f"comparison_{ph}", pi_src)

    if any(v is None for k, vs in out["unsign"].items() if "measured" not in k for v in vs):
        skipped.append(f"comparison_unsign.pdf (needs Mac prices for {', '.join(out['missing_mac'])})")
    else:
        spec = load_opcounts()
        ns = list(range(1, 501))
        fig, ax = plt.subplots(figsize=(6.4, 3.6))
        for s in spec["schemes"]:
            ax.plot(ns, [cost(s["unsign"], out["mac_prices"], n) / 1e6 for n in ns], label=s["label"],
                    lw=2 if s["key"] == "ours" else 1)
        meas = [(n, v) for n, v in zip(N_POINTS, out["unsign"]["PS-OOSC measured (batch, faithful)"]) if v]
        ax.plot([n for n, _ in meas], [v / 1e6 for _, v in meas], "ko", ms=4, label="PS-OOSC measured (batch)")
        ax.set_xlabel("Number of ciphertexts n")
        ax.set_ylabel("Un-SignCryption (ms, Mac RSU)")
        ax.set_yscale("log")
        _plain_ms_ticks(ax.yaxis)
        ax.grid(alpha=0.3, which="both")
        ax.legend(fontsize=6.5, ncol=2)
        save(fig, "comparison_unsign", mac_src)

    labels = list(out["comm"])
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    x = range(len(labels))
    ax.bar([i - 0.2 for i in x], [out["comm"][k][0] for k in labels], 0.4, label="paper convention")
    ax.bar([i + 0.2 for i in x], [out["comm"][k][1] for k in labels], 0.4, label="testbed encoding")
    if out["comm_measured"]:
        ax.axhline(out["comm_measured"], color="k", ls="--", lw=0.8, label="PS-OOSC γ measured")
    ax.set_xticks(list(x), [k.replace(" et al.", "").replace(" (Table V counts)", "") for k in labels],
                  rotation=45, ha="right", fontsize=7)
    ax.set_ylabel("Ciphertext length (bytes)")
    ax.legend(fontsize=7)
    ax.grid(axis="y", alpha=0.3)
    save(fig, "comparison_comm", comm_src)
    return {"made": made, "skipped": skipped}


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pi-host", default=PI_HOST)
    ap.add_argument("--mac-host", default=MAC_HOST)
    a = ap.parse_args(argv)
    out = make_all(a.pi_host, a.mac_host)
    for name in ("comparison_prices", "comparison_sign", "comparison_unsign", "comparison_comm", "comparison_paper_check"):
        print((TABLE_DIR / f"{name}.md").read_text())
    print("figures:", ", ".join(out["figures"]["made"]) or "none")
    for s in out["figures"]["skipped"]:
        print("NOT drawn:", s)
    if out["missing_pi"]:
        print(f"Pi prices missing: {', '.join(out['missing_pi'])} -> run bench_baseline_prims on the Pi")


if __name__ == "__main__":
    main()
