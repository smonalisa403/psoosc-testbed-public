"""Summary tables (Markdown + LaTeX/booktabs) from the latest full-run CSVs of a host.

Reads results/raw/{primitives,phases,batch,msk}_<host>_<ts>.csv (all runs merged; the most recent
measurement of each row wins, see analysis.common.merged_rows) and the latest
msk_rates / msk_impostor CSVs, and writes
results/tables/{primitives,phases,batch,batch_invalid,msk_timing,msk_success,msk_impostor}.{md,tex}.
Rows named *_placeholder (M1 noiseless msk source, superseded in M3) stay in the old raw CSVs but
are left out of the tables. All times in ms, 4 decimals (README: Measurement methodology). Median is the headline value
(README: Measurement methodology), with p95 next to it.

Usage: python -m analysis.make_tables [--host LABEL] [--quick]
"""

from __future__ import annotations

import argparse
import csv
import gzip

from analysis.common import TABLE_DIR, current_rows, directory_of, sqlite_cache_of, merged_rows, ms, read_rows, write_table
from bench.common import QUICK_DIR, RAW_DIR, default_host, summarize

PRIM_LABELS = {
    "mul_G": "k·P, fixed base P (Esmc)",
    "mul": "k·Q, arbitrary point (Esmc)",
    "point_add": "Point addition (Eepac)",
    "point_add_inf": "Point addition with ∞ (accumulator start)",
    "point_eq": "Point comparison",
    "compress": "Point compression (SEC1)",
    "decompress": "Point decompression + curve check",
    "mul_mod": "Multiplication mod q",
    "add_mod": "Addition mod q",
    "inv": "Inversion mod q (Einvc)",
    "H1": "H1 SHA-256",
    "H2": "H2 SHA-256",
    "H3": "H3 SHAKE-256 on a point",
    "H4": "H4 SHA-512 mod q",
    "H5": "H5 SHAKE-256 on a point",
    "H5_enc": "H5 on a compressed point (D6b)",
    "H6": "H6 SHA-512 mod q",
    "xor": "XOR of |m| bytes",
    "cat_6fields": "6-field concatenation ‖ (H6 input)",
    "ct_new": "Create γ object",
    "ct_encode": "Encode γ",
    "ct_decode": "Decode γ",
    "msk_enroll": "msk source enroll (template, FGen, PUF, FGen)",
    "msk_reproduce": "msk source reproduce (template, FRep, PUF, FRep)",
    "protect_msk": "Protect msk, Setup d) (incl. enroll)",
    "recover_msk": "Recover msk, RG2 (incl. reproduce)",
}

PHASE_LABELS = {
    "Setup": "Setup (RTA)†", "RG1": "RG1 (vehicle)", "RG2": "RG2 (RTA)†", "RG3": "RG3 (vehicle)",
    "RG4_req": "RG4 request (RSU)", "RG4_RTA": "RG4 issue (RTA)†", "RG4_check": "RG4 check (RSU)",
    "OffSign": "Off-SignCryption (vehicle)", "OnSign": "On-SignCryption (vehicle)",
    "UnSign_single": "Un-SignCryption, n = 1 (RSU)",
    "UnSign_single_cold": "Un-SignCryption, n = 1, cold ledger cache (RSU)",
    "Verify_indiv": "Individual verification (RSU)",
    "Trace": "Trace (RTA)†",
}


def _drop_placeholders(src):
    data, _ = src
    data = [r for r in data if not r["name"].endswith("_placeholder")]
    used = {r["source_csv"] for r in data}
    return data, [p for p in src[1] if p.name in used]


def primitives_table(src, out_dir) -> str:
    data, paths = _drop_placeholders(src)
    rows = []
    for r in data:
        extra = ""
        if r.get("input_bytes"):
            extra = f" [{r['input_bytes']} B in]"
        rows.append([PRIM_LABELS.get(r["name"], r["name"]) + extra, ms(r["median_ns"]), ms(r["p95_ns"]),
                     ms(r["mean_ns"]), ms(r["std_ns"]), r["n_samples"]])
    return write_table("primitives", ["Operation", "Median (ms)", "p95 (ms)", "Mean (ms)", "Std (ms)", "Samples"],
                       rows, caption="Primitive operations (P-256, |m| = 100 B)", sources=paths, out_dir=out_dir,
                       notes=["msk rows use the emulated cancelable biometric, BCH fuzzy extractors and "
                              "noisy PUF (M3); stage breakdown in the msk timing table."])


def pooled_samples(rows, raw_dir) -> list[float]:
    """All raw samples (ns) of the given CSV rows, read from each row's _samples.csv.gz.
    Samples are keyed by row position in their CSV (column row_id)."""
    out: list[float] = []
    for r in rows:
        csv_path = raw_dir / r["source_csv"]
        names = [(x["name"], x.get("mode", "")) for x in read_rows(csv_path)]
        row_id = names.index((r["name"], r.get("mode", "")))
        with gzip.open(csv_path.with_name(csv_path.stem + "_samples.csv.gz"), "rt", newline="") as f:
            out += [float(x["ns"]) for x in csv.DictReader(f) if int(x["row_id"]) == row_id]
        if len(out) == 0:
            raise ValueError(f"no samples for {r['name']} in {csv_path.name}")
    return out


def phases_table(src, out_dir, raw_dir=RAW_DIR) -> str:
    """One row per mode for mode-dependent phases; ONE row for mode-independent phases
    (mode_dependent = 0), with median / p95 over the pooled samples of both mode runs."""
    data_rows, _ = src
    data_rows = current_rows(data_rows, "phases")
    paths = sorted({raw_dir / r["source_csv"] for r in data_rows})
    data = {(r["name"], r["mode"]): r for r in data_rows}
    names = list(dict.fromkeys(n for n, _ in data))
    rows = []
    for n in names:
        per_mode = [data[(n, m)] for m in ("faithful", "optimized") if (n, m) in data]
        label = PHASE_LABELS.get(n, n)
        if per_mode[0]["mode_dependent"] == "0":
            st = summarize(pooled_samples(per_mode, raw_dir))
            rows.append([label, "both‡", ms(st["median_ns"]), ms(st["p95_ns"]),
                         sum(int(r["n_samples"]) for r in per_mode)])
        else:
            for r in per_mode:
                rows.append([label, r["mode"], ms(r["median_ns"]), ms(r["p95_ns"]), r["n_samples"]])
    return write_table("phases", ["Phase", "Mode", "Median (ms)", "p95 (ms)", "Samples"],
                       rows, caption="Phase times (D6 faithful and optimized modes)", sources=paths, out_dir=out_dir,
                       align="llrrr",
                       notes=["† includes msk protection (Setup) or recovery (RG2, RG4, Trace) through the emulated biometric, "
                              "BCH fuzzy extractors and noisy PUF (M3).",
                              "‡ Mode-independent phase: the same code runs in both D6 modes, so the row gives the median "
                              "and p95 of the pooled samples of the faithful and the optimized run (per-mode rows are in the raw CSV).",
                              "RG3 and RG4 check exclude the ledger write (measured in the DSMT table).",
                              "Un-SignCryption rows look PIDs up on the ledger (M4: SQLite ledger, DSMT proof checked "
                              "on a cache miss, warm cache in steady state); comparison with M2 in the ledger table.",
                              "Optimized: Off-SignCryption includes D6b (compress(L_v), H5(L_v)); RG3 includes D6c (encodings of PID, X_v, R_v cached)."]
                       + _rerun_note(data_rows))


def _rerun_note(rows) -> list[str]:
    files = sorted({r["source_csv"] for r in rows})
    if len(files) < 2:
        return []
    newest = {}
    for r in rows:
        newest.setdefault(r["source_csv"], []).append(r["name"] + (f" ({r['mode']})" if r.get("mode") else ""))
    return ["Rows come from several runs: " + "; ".join(f"{f}: {', '.join(v)}" for f, v in sorted(newest.items())
                                                       if f != files[0]) + "; all other rows from " + files[0] + "."]


def batch_tables(src, out_dir, raw_dir=RAW_DIR) -> tuple[str, str]:
    rows = current_rows(src[0], "batch")
    path = sorted({raw_dir / r["source_csv"] for r in rows})
    mode = rows[0]["mode"]
    valid = {(r["name"], int(r["n"])): r for r in rows if r["name"] in ("batch", "individual")}
    ns = sorted({n for _, n in valid})
    t1 = []
    for n in ns:
        b, i = valid[("batch", n)], valid[("individual", n)]
        bm, im = float(b["median_ns"]), float(i["median_ns"])
        t1.append([n, ms(bm), ms(b["p95_ns"]), ms(bm / n), ms(im), ms(i["p95_ns"]), ms(im / n),
                   f"{im / bm:.2f}×", f"{b['runs']}×{b['iters']}"])
    md1 = write_table("batch", ["n", "Batch median (ms)", "Batch p95 (ms)", "Batch per γ (ms)",
                                "Individual median (ms)", "Individual p95 (ms)", "Individual per γ (ms)",
                                "Speed-up", "Runs×iters"],
                      t1, caption=f"Un-SignCryption of n ciphertexts: batch (US3) vs individual verification "
                                  f"(RSU {mode} mode)", sources=path, out_dir=out_dir,
                      notes=["Iterations per n: 5 runs × max(20, ⌈1000/n⌉) batches (see DEVIATIONS.md)."
                             .replace("⌈", "ceil(").replace("⌉", ")"),
                             f"RSU read path: {', '.join(sorted({directory_of(r) for r in rows}))} "
                             "(ledger = M4 SQLite ledger with proof-checked cache)."])

    inv = {}
    for r in rows:
        if r["name"] == "us4":
            inv[(int(r["n"]), int(r["k"]), r["variant"])] = r
    t2 = []
    for (n, k) in sorted({(n, k) for n, k, _ in inv}):
        lit, sc = inv.get((n, k, "literal")), inv.get((n, k, "shortcut"))
        ref = valid.get(("batch", n))
        t2.append([n, k, ms(ref["median_ns"]) if ref else "–",
                   ms(lit["median_ns"]), f"{float(lit['us3_checks_mean']):.1f}", f"{float(lit['indiv_checks_mean']):.1f}",
                   ms(sc["median_ns"]), f"{float(sc['us3_checks_mean']):.1f}", f"{float(sc['indiv_checks_mean']):.1f}"])
    md2 = write_table("batch_invalid", ["n", "k invalid", "All-valid batch (ms)",
                                       "Literal median (ms)", "Literal US3 checks", "Literal indiv. checks",
                                       "Shortcut median (ms)", "Shortcut US3 checks", "Shortcut indiv. checks"],
                      t2, caption="Batches with k invalid ciphertexts: US4 literal vs shortcut search",
                      sources=path, out_dir=out_dir,
                      notes=["US3 checks include the initial check of the whole batch; counts are means over "
                             "the timed batches (invalid positions drawn at random)."])
    return md1, md2


MSK_LABELS = {
    ("W_gen", "protect"): ("Setup d)", "Projection matrix W from token seed (one-time)"),
    ("template_enrol", "protect"): ("Setup d)", "Template b = sign(W·f)"),
    ("FGen_bio", "protect"): ("Setup d)", "(T_TA, τ_TA) = FGen(b)"),
    ("PUF_enroll", "protect"): ("Setup d)", "R_TA = PUF(T_TA), majority of 11"),
    ("FGen_puf", "protect"): ("Setup d)", "(A_TA, B_TA) = FGen(R_TA)"),
    ("H1_H2_protect", "protect"): ("Setup d)", "D_TA = H1(…) ⊕ s, ch_TA = H2(s ‖ D_TA)"),
    ("protect_total", "protect"): ("Setup d)", "Total (protect_msk)"),
    ("bio_read", "recover"): ("RG2", "Emulated sensor reading f′ = f + noise"),
    ("template_read", "recover"): ("RG2", "Template b′ = sign(W·f′)"),
    ("FRep_bio", "recover"): ("RG2", "T_TA = FRep(b′, τ_TA), default noise"),
    ("FRep_bio_worst", "recover"): ("RG2", "T_TA = FRep(b′, τ_TA), t = 26 errors"),
    ("PUF", "recover"): ("RG2", "R′_TA = PUF(T_TA)"),
    ("FRep_puf", "recover"): ("RG2", "A_TA = FRep(R′_TA, B_TA), default noise"),
    ("FRep_puf_worst", "recover"): ("RG2", "A_TA = FRep(R′_TA, B_TA), 10 wrong triples"),
    ("H1_H2_recover", "recover"): ("RG2", "s′ = H1(…) ⊕ D_TA, check ch_TA"),
    ("recover_total", "recover"): ("RG2", "Total (recover_msk)"),
}


def msk_timing_table(src, out_dir) -> str:
    data, paths = src
    rows = []
    for r in data:
        step, label = MSK_LABELS.get((r["name"], r["part"]), (r["part"], r["name"]))
        rows.append([step, label, ms(r["median_ns"]), ms(r["p95_ns"]), r["n_samples"]])
    return write_table("msk_timing", ["Step", "Stage", "Median (ms)", "p95 (ms)", "Samples"], rows,
                       caption="Physical protection of the msk: stage timings (emulated biometric, PUF, BCH fuzzy extractor)",
                       sources=paths, out_dir=out_dir, align="llrrr",
                       notes=["Emulated components (README: Emulated physical-security components): PUF and sensor times are software-emulation "
                              "times, not hardware times.",
                              "The protect total excludes the one-time W generation (done when the token is issued); the recover "
                              "total includes the emulated sensor reading.",
                              "Fuzzy extractors (code-offset): biometric stage BCH(511, 295) shortened to (256, 40), t = 26; "
                              "PUF stage Rep(3) ∘ BCH(511, 421), 1533-bit response, t = 10 wrong triples."]
                       + _rerun_note(data))


def _pct(x: str) -> str:
    return f"{100 * float(x):.2f}"


def _source_note(data, key) -> list[str]:
    files = sorted({r["source_csv"] for r in data})
    if len(files) < 2:
        return []
    by = {}
    for r in data:
        v = by.setdefault(r["source_csv"], [])
        if key(r) not in v:
            v.append(key(r))
    return ["Rows come from several runs: " + "; ".join(f"{f}: {', '.join(v)}" for f, v in sorted(by.items())) + "."]


def msk_success_table(src, out_dir) -> str:
    data, paths = src
    rows = []
    for r in data:
        rows.append([("σ sweep" if r["sweep"] == "sigma" else "p_noise sweep"), r["sigma"], r["p_noise"],
                     f"{r['successes']}/{r['trials']}", _pct(r["success_rate"]),
                     f"[{_pct(r['ci95_lo'])}, {_pct(r['ci95_hi'])}]", _pct(r["predicted_success"]),
                     r["fail_bio"], r["fail_puf"], r["fail_ch"], r["wrong_s_accepted"],
                     _pct(r["ber_bio_mean"]), _pct(r["ber_puf_mean"])])
    return write_table("msk_success",
                       ["Sweep", "σ", "p_noise", "Recovered", "Rate (%)", "95% CI (%)", "Predicted (%)",
                        "Fail bio", "Fail PUF", "Fail ch_TA", "Wrong s", "BER bio (%)", "BER PUF (%)"],
                       rows, caption="msk reconstruction success vs biometric noise σ and PUF noise p_noise",
                       sources=paths, out_dir=out_dir, align="lrrrrrrrrrrrr",
                       notes=["Each trial: fresh enrolment (person, token, PUF device, s), then one recovery (RG2 path).",
                              "Predicted: binomial approximation, template bit flips with probability arctan(σ)/π and "
                              "PUF bits against the majority-vote reference; template errors are over-dispersed, so the "
                              "biometric stage fails more often than predicted at large σ.",
                              "95% CI: Wilson score interval. BER: mean bit-error rate of one extra reading per trial."]
                       + _source_note(data, lambda r: f"{r['sweep']} sweep"))


def msk_impostor_table(src, out_dir) -> str:
    data, paths = src
    labels = {"other_person_same_token": "Different person, stolen token",
              "revoked_token": "Revoked token (new seed), same person",
              "other_puf_device": "Different PUF device, right biometric"}
    rows = [[labels.get(r["impostor"], r["impostor"]), r["trials"], r["accepted"],
             f"{float(r['ci95_hi']):.1e}", r["fail_bio"], r["fail_puf"], r["fail_ch"]] for r in data]
    return write_table("msk_impostor", ["Impostor", "Trials", "Accepted", "95% upper bound",
                                        "Rejected: bio FRep", "Rejected: PUF FRep", "Rejected: ch_TA"],
                       rows, caption="Impostor acceptance of the msk recovery path", sources=paths,
                       out_dir=out_dir,
                       notes=["Fresh enrolment per trial. 95% upper bound: Wilson score interval on the acceptance rate."]
                       + _source_note(data, lambda r: r["impostor"]))


# ====================================================================== M4

def _fmt_N(N: int | str) -> str:
    N = int(N)
    e = len(str(N)) - 1
    return f"10^{e}" if N == 10 ** e else f"{N:,}"


def ledger_vs_m2_table(phases_src, batch_src, out_dir, raw_dir=RAW_DIR) -> str:
    """Un-SignCryption with the real ledger lookup (M4) vs the in-memory directory (M2)."""
    def split(rows, keys):
        mem, led = {}, {}
        for r in rows:
            (led if directory_of(r) == "ledger" else mem)[tuple(r.get(k, "") for k in keys)] = r
        return mem, led

    pm, pl = split(phases_src[0], ("name", "mode"))
    bm, bl = split(batch_src[0], ("name", "n", "k", "variant", "mode"))
    rows, used = [], set()

    def add(label, mode, m2, m4, m2_ref=None):
        if m4 is None or (m2 is None and m2_ref is None):
            return
        ref = m2 if m2 is not None else m2_ref
        a, b = float(ref["median_ns"]), float(m4["median_ns"])
        rows.append([label, mode, ms(a), ms(b), ms(b - a) if b >= a else "−" + ms(a - b), f"{100 * (b - a) / a:+.1f}%".replace("-", "−")])
        used.update({ref["source_csv"], m4["source_csv"]})

    for name in ("UnSign_single", "UnSign_single_cold", "Verify_indiv"):
        for mode in ("faithful", "optimized"):
            ref = pm.get(("UnSign_single", mode)) if name == "UnSign_single_cold" else None
            add(PHASE_LABELS[name], mode, pm.get((name, mode)), pl.get((name, mode)), ref)
    for name, label in (("batch", "Batch (US3), n = {}"), ("individual", "Individual, n = {}")):
        ns = sorted({int(k[1]) for k in bl if k[0] == name})
        for n in ns:
            key = (name, str(n), "0", "", "faithful")
            add(label.format(n), "faithful", bm.get(key), bl.get(key))
    if not rows:
        raise FileNotFoundError("no ledger (M4) Un-SignCryption rows")
    return write_table("ledger_vs_m2", ["Operation", "RSU mode", "M2 in-memory (ms)", "M4 ledger (ms)", "Δ (ms)", "Δ"],
                       rows, caption="Un-SignCryption with the ledger lookup (M4) vs the in-memory directory (M2), medians",
                       sources=[raw_dir / f for f in sorted(used)], out_dir=out_dir, align="llrrrr",
                       notes=["M4: each PID is resolved through the RSU's ledger view (sync with new blocks, cache; on a "
                              "miss SQL read, DSMT proof verified against the latest root, 2 point decompressions, H4). "
                              "The cache is warm in steady state.",
                              "Cold-cache row: the cache is cleared before every sample; compared with the M2 Un-SignCryption row.",
                              "M2 and M4 were measured in separate runs; differences of a few percent are within run-to-run variation."])


DSMT_LABELS = {
    "register": "Register (IV-F: leaf + root + block + index)",
    "dsmt_insert": "DSMT insert (first free leaf + root)",
    "block_append": "Block append (SQLite commit)",
    "proof_gen": "Proof generation",
    "proof_verify": "Proof verification",
    "revoke_1": "Revoke, 1 pseudonym",
    "revoke_3": "Revoke, 3 pseudonyms (one block)",
    "lookup_uncached": "RSU lookup, uncached (proof checked)",
    "lookup_cached": "RSU lookup, cached",
    "chain_verify_links": "Full-chain verification, links",
    "chain_verify_replay": "Full-chain verification, DSMT replay",
}


def _main_dsmt(src):
    """Rows of the tuned SQLite configuration (largest cache measured); untuned defaults only if
    nothing else exists. Returns (rows, source paths, cache label)."""
    data, paths = src
    labels = {sqlite_cache_of(r) for r in data}
    tuned = sorted((l for l in labels if l != "default"), key=lambda l: int(l.split()[0]))
    label = tuned[-1] if tuned else "default"
    rows = [r for r in data if sqlite_cache_of(r) == label]
    used = {r["source_csv"] for r in rows}
    return rows, [p for p in paths if p.name in used], label


def _cache_text(label: str) -> str:
    return ("SQLite default page cache (2000 KiB, untuned)" if label == "default"
            else f"SQLite page cache {label} per connection (tuned, D10)")


def dsmt_ops_table(src, out_dir) -> str:
    data, paths, cache = _main_dsmt(src)
    Ns = sorted({int(r["N"]) for r in data})
    by = {(r["name"], int(r["N"])): r for r in data}
    names = list(dict.fromkeys(r["name"] for r in data))
    rows = []
    for n in names:
        cells = []
        for N in Ns:
            r = by.get((n, N))
            cells.append(f"{ms(r['median_ns'])} ({ms(r['p95_ns'])})" if r else "–")
        rows.append([DSMT_LABELS.get(n, n)] + cells)
    chain = next((r for r in data if r["name"].startswith("chain_verify")), None)
    other = next((r for r in data if not r["name"].startswith("chain_verify")), None)
    it = lambda r: f"{r['warmup']} warm-up + {r['runs']} × {r['iters']}" if r else "–"
    return write_table("dsmt_ops", ["Operation"] + [f"N = {_fmt_N(N)}" for N in Ns], rows,
                       caption="Pseudonym management (DSMT depth 32 + SQLite ledger): median (p95) in ms vs registered pseudonyms N",
                       sources=paths, out_dir=out_dir,
                       notes=[f"{_cache_text(cache)}; WAL journal, synchronous=NORMAL. The run with untuned SQLite defaults is "
                              "compared in the SQLite-tuning table.",
                              f"Iterations: {it(other)} per cell; full-chain verification {it(chain)} (one replay of 10^6 blocks takes tens of seconds).",
                              "Write operations are rolled back after every sample (untimed), so every cell is measured at exactly N.",
                              "One block per operation; the ledger at N holds N register blocks."])


def dsmt_sizes_table(src, out_dir) -> str:
    data, paths, _ = _main_dsmt(src)
    by = {(r["kind"], int(r["N"])): r for r in data}
    Ns = sorted({int(r["N"]) for r in data})
    rows = []
    for N in Ns:
        g = lambda k: by[(k, N)]
        pc = g("proof_compressed")
        disk = g("ledger_disk")
        rows.append([_fmt_N(N), g("proof_full")["bytes"],
                     f"{float(pc['bytes']):.0f} ({pc['min']}–{pc['max']})",
                     f"{int(disk['bytes']) / 1e6:.2f}", f"{float(disk['per_pseudonym']):.0f}",
                     f"{int(g('rta_index_disk')['bytes']) / 1e6:.2f}", f"{int(g('dsmt_nodes')['bytes']) / 1e6:.2f}"])
    md = write_table("dsmt_sizes", ["N", "Proof, full (B)", "Proof, compressed (B): mean (min–max)",
                                    "Ledger on disk (MB)", "Ledger per pseudonym (B)", "RTA index on disk (MB)",
                                    "DSMT nodes in memory (MB)"],
                     rows, caption="Pseudonym-management sizes vs registered pseudonyms N", sources=paths,
                     out_dir=out_dir,
                     notes=["Compressed proof: 1 B depth + 4 B index + 4 B bitmap + non-empty siblings; mean over 1000 random leaves.",
                            "Disk sizes after a WAL checkpoint; 1 MB = 10^6 B. The RTA index (RID, pseudonyms, leaves, revoked flag) "
                            "is private and kept in a separate file. N pseudonyms belong to N − 200 vehicles (100 have 3 pseudonyms)."])
    last = Ns[-1]
    blk = [[label, by[(k, last)]["bytes"]] for k, label in
           (("block_register", "Register (1 pseudonym)"), ("block_revoke_1", "Revoke (1 leaf)"),
            ("block_revoke_3", "Revoke (3 leaves)"), ("block_rsu", "RSU registration (RG4)"))]
    md += "\n" + write_table("dsmt_sizes", ["Block", "Size (B)"], blk, caption="Block sizes (header 112 B + hash 32 B + transactions)",
                             sources=paths, out_dir=out_dir, append=True, label="dsmt-block-sizes")
    return md


def dsmt_tuning_table(src, out_dir, ops=("register", "revoke_1", "revoke_3")) -> str:
    """Register / Revoke at the smallest and largest N: untuned SQLite defaults vs the tuned cache."""
    data, paths = src
    main, _, tuned = _main_dsmt(src)
    default = {(r["name"], int(r["N"])): r for r in data if sqlite_cache_of(r) == "default"}
    tun = {(r["name"], int(r["N"])): r for r in main}
    if tuned == "default" or not default:
        raise FileNotFoundError("need both an untuned and a tuned dsmt run")
    Ns = sorted({N for _, N in default} & {N for _, N in tun})
    Ns = [Ns[0], Ns[-1]] if len(Ns) > 1 else Ns
    rows, used = [], set()
    for op in ops:
        for N in Ns:
            d, t = default.get((op, N)), tun.get((op, N))
            if not (d and t):
                continue
            used |= {d["source_csv"], t["source_csv"]}
            dm, tm = float(d["median_ns"]), float(t["median_ns"])
            rows.append([DSMT_LABELS.get(op, op), _fmt_N(N), ms(dm), ms(d["p95_ns"]), ms(d["run_median_spread_ns"]),
                         ms(tm), ms(t["p95_ns"]), ms(t["run_median_spread_ns"]),
                         f"{100 * (tm - dm) / dm:+.1f}%".replace("-", "−")])
    return write_table("dsmt_sqlite_tuning", ["Operation", "N", "Default median (ms)", "Default p95 (ms)",
                                              "Default run spread (ms)", "Tuned median (ms)", "Tuned p95 (ms)",
                                              "Tuned run spread (ms)", "Δ median"],
                       rows, caption=f"SQLite tuning: untuned defaults (2000 KiB page cache) vs {tuned} page cache",
                       sources=[p for p in paths if p.name in used], out_dir=out_dir, align="llrrrrrrr",
                       notes=["Both runs: WAL journal, synchronous=NORMAL, same code path and methodology "
                              "(100 warm-up + 5 × 1000, rollback after every sample); only PRAGMA cache_size differs.",
                              "The cache applies to each connection (ledger and RTA index).",
                              "Run spread: max − min of the 5 per-run medians. A spread comparable to the median means the "
                              "samples are bimodal and the median depends on which mode holds just over half of them; "
                              "Δ median is then not a cache effect."])


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=default_host())
    ap.add_argument("--quick", action="store_true", help="use results/quick/ (testing only)")
    ns = ap.parse_args(argv)
    raw_dir = QUICK_DIR if ns.quick else RAW_DIR
    out_dir = QUICK_DIR / "tables" if ns.quick else TABLE_DIR

    print(primitives_table(merged_rows("primitives", ns.host, raw_dir), out_dir))
    print(phases_table(merged_rows("phases", ns.host, raw_dir), out_dir, raw_dir))
    for md in batch_tables(merged_rows("batch", ns.host, raw_dir), out_dir, raw_dir):
        print(md)
    try:
        print(ledger_vs_m2_table(merged_rows("phases", ns.host, raw_dir),
                                 merged_rows("batch", ns.host, raw_dir), out_dir, raw_dir))
        print(dsmt_ops_table(merged_rows("dsmt", ns.host, raw_dir), out_dir))
        print(dsmt_sizes_table(merged_rows("dsmt_sizes", ns.host, raw_dir), out_dir))
        print(dsmt_tuning_table(merged_rows("dsmt", ns.host, raw_dir), out_dir))
    except FileNotFoundError as exc:
        print(f"skipped M4 tables: {exc}")
    print(msk_timing_table(merged_rows("msk", ns.host, raw_dir), out_dir))
    print(msk_success_table(merged_rows("msk_rates", ns.host, raw_dir), out_dir))
    print(msk_impostor_table(merged_rows("msk_impostor", ns.host, raw_dir), out_dir))
    print(f"tables written to {out_dir}")


if __name__ == "__main__":
    main()
