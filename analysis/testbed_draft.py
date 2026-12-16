"""Generate docs/testbed_section_draft.md: a draft "Testbed Experiment" section (B-FAIL Section VII style).

The prose is fixed text; EVERY number is filled in from the same computations that write the tables
(analysis.testbed_tables, analysis.comparison), which read only results/raw/ (README: Reproducibility). Re-run this
script after new measurements instead of editing numbers in the draft. Where a value has not been measured
yet (e.g. the pairing on the Pi), the draft says so instead of giving a number.

Usage: python -m analysis.testbed_draft
"""

from __future__ import annotations

from analysis import comparison, idle_effects, testbed_tables
from analysis.common import ms
from psoosc.units import ms_value
from bench.common import REPO

OUT = REPO / "docs" / "testbed_section_draft.md"
PI, MAC = testbed_tables.PI_HOST, testbed_tables.MAC_HOST


def and_list(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def m(ns: float | None) -> str:
    return "(not yet measured)" if ns is None else f"{ms(ns)} ms"


def idle_net_text(ie: dict) -> str:
    """The after-idle network delay: the likely cause only if analysis.idle_effects supports it."""
    if not ie["beacon_supported"]:
        return ("This delay appears only after idle periods; we report it as measured and have not "
                "identified its cause. ")
    ph = ie["phase"]
    bands = sorted({p["band"] for p in ph})
    net = ie["net"]
    within = min(v["within"] for v in net.values())
    return (
        f"This delay is most likely caused by the laptop's Wi-Fi power saving. The router sends a beacon every "
        f"{ie['beacon_ms']:.1f} ms (DTIM {ie['dtim']}); a station in power-save mode sleeps between beacons, and the "
        f"access point holds frames addressed to it until the next beacon. The vehicle ran with power saving "
        f"disabled, so only the request to the laptop can wait, by up to one beacon interval. Three observations "
        f"support this (Table testbed-idle-effects): after idle, {100 * within:.1f}% or more of the round trips "
        f"stay below the back-to-back value plus one beacon interval; the arrival times of these requests at the "
        f"laptop lie on a grid with exactly the beacon period (phase concentration R = "
        f"{min(p['R_beacon'] for p in ph):.2f}–{max(p['R_beacon'] for p in ph):.2f}, against at most "
        f"{max(max(p['R_minus'], p['R_plus']) for p in ph):.2f} for a period 0.1 ms longer or shorter and "
        f"{max(p['R_b2b'] for p in ph):.2f} for back-to-back traffic), although consecutive requests are mostly "
        f"five or six beacons apart; and the same holds on {' and '.join(bands)}. Back to back, the laptop's radio "
        f"stays awake: the arrivals show no beacon grid and the median round trip is "
        f"{min(v['base'] for v in net.values()):.4f}–{max(v['base'] for v in net.values()):.4f} ms. A deployed RSU would not be a power-saving Wi-Fi client (it would be "
        f"mains-powered with a wired backhaul), so the back-to-back figures are the representative ones for the "
        f"network path. ")


# Cited from the B-FAIL paper, Section VII-C (not measured here): RSU steps within the authentication vs its
# Table VIII micro-benchmark, and the RSU's idle time between requests. B-FAIL is under review; update
# BFAIL_REF once it is accepted.
BFAIL_VIIC = {"in_auth_ms": 2.54, "table_viii_ms": 0.46, "idle_ms": 35}
BFAIL_REF = ("[B-FAIL] B-FAIL testbed paper, IEEE Transactions on Mobile Computing, under review. "
             "Cited for its methodology (Section VII) and the after-idle slowdown (Section VII-C).")


def idle_rsu_text(ie: dict, idle_ms: int) -> str:
    """The RSU's in-server time: CPU idle between requests only if analysis.idle_effects supports it."""
    if not ie["rsu_idle_supported"]:
        return ("The laptop's frequency and core scheduling were not controlled; we report the server-side time "
                "as measured. ")
    f = ie["rsu"]["faithful"]
    lo, hi = f["bins"][0], f["bins"][-1]
    return (
        f"The RSU's time grows with the time the laptop was idle before the request: in the faithful back-to-back "
        f"run it is {lo[2]:.4f} ms after a gap of {lo[0]:g}–{lo[1]:g} ms and {hi[2]:.4f} ms after more than "
        f"{hi[0]:g} ms (Spearman's ρ = {f['spearman']:.2f}), and {f['idle']:.4f} ms after {idle_ms} ms of idle time. This is "
        f"consistent with the laptop's processor lowering its clock while idle between requests. B-FAIL reports "
        f"the same effect [B-FAIL, Sec. VII-C]: its RSU steps took {BFAIL_VIIC['in_auth_ms']:.2f} ms within the "
        f"authentication versus {BFAIL_VIIC['table_viii_ms']:.2f} ms in its Table VIII, because the RSU process "
        f"is idle about {BFAIL_VIIC['idle_ms']:g} ms between requests. The difference "
        f"that remains between back-to-back requests and the tight loop of the micro-benchmark was not broken "
        f"down further.")


def build() -> str:
    t = testbed_tables.make_all()
    c = comparison.make_all()
    ie = idle_effects.analyse(testbed_tables.latest_csv("e2e", PI, testbed_tables.RAW_DIR))
    pr, ph, e2e, rr = t["primitives"]["data"], t["phases"], t["e2e"], t["regrev"]
    env = e2e["env"]
    wifi, srv = env.get("wifi") or {}, env["server"]["env"]
    e = env["e2e"]
    pm = e["per_mode"]
    offsets = [abs(pm[k]["clock_offset_ms"]) for k in pm]

    def P(name, mode="faithful", host=PI):          # phase median
        return ph[(name, host, mode)][0]

    def E(name, mode, sc, i=0):                      # e2e median (i=0) or p95 (i=1)
        return e2e[(name, mode, sc)][i]

    tokens = e["n_b2b"] + e["n_idle"] + 100
    rate = {k: tokens / pm[k]["pool_fill_s"] for k in pm}
    deliv = {(mode, sc): e2e[("delivery", mode, sc)] for mode in ("faithful", "optimized") for sc in ("b2b", "idle")}
    total_sent = sum(v[0] for v in deliv.values())
    total_late = sum(v[2] + v[3] for v in deliv.values())
    ratio_mul = pr["mul"]["pi"] / pr["mul"]["mac"]
    sign, un = c["sign"], c["unsign"]
    n100 = comparison.N_POINTS.index(100)
    ours_tv = sign["PS-OOSC (Table V counts)"]
    meas_opt, meas_fai = sign["PS-OOSC measured (optimized)"], sign["PS-OOSC measured (faithful)"]
    others = [k for k in sign if "PS-OOSC" not in k]
    online_lower = [k for k in others if sign[k][1] is not None and sign[k][1] < ours_tv[1]]
    rev_sent, rev_ok, rev_to = rr["revocation_counts"]
    mism, npid = rr["trace_counts"]
    pending = c["missing_pi"]

    s = []
    s.append("# Testbed Experiment (draft)\n")
    s.append("> Generated by `python -m analysis.testbed_draft` from `results/raw/`; do not edit the numbers by hand. "
             "Tables: `results/tables/testbed_*.tex` and `comparison_*.tex`; figures: `results/figures/comparison_*.pdf`.\n")

    s.append("## A. Testbed Setup\n")
    s.append(
        f"We implemented PS-OOSC in Python and deployed it on a physical testbed with the roles of Section III. "
        f"A {env['cpu_model']} acts as the vehicle's on-board unit. It runs Raspbian bookworm with a "
        f"{env['platform_bits']['kernel_bits']}-bit kernel and a {env['platform_bits']['python_bits']}-bit "
        f"({env['platform_bits'].get('userland_arch', 'armhf')}) CPython {env['python']}, with the CPU fixed at "
        f"{int(env['cpufreq']['cur_khz']) // 1000} MHz under the performance governor. "
        f"A laptop ({srv['cpu_model']}, CPython {srv['python']}, on AC power) runs the RTA and the RSU as two TCP "
        f"services of one process, which share a local hash-chained ledger that stores the DSMT roots of Section IV-F. "
        f"The two devices are connected through a dedicated Wi-Fi router "
        f"({wifi.get('band', 'Wi-Fi').replace('GHz', ' GHz')}, channel {wifi.get('channel', '?')}"
        f"{', ' + wifi['channel_info'].split('width: ')[1].split(',')[0] if 'width: ' in wifi.get('channel_info', '') else ''}, "
        f"no Internet connection, Wi-Fi power saving disabled on the vehicle). "
        f"Elliptic-curve operations use NIST P-256 (pycryptodome), modular arithmetic uses GMP (gmpy2), and every "
        f"point is sent SEC1-compressed, so a ciphertext γ for |m| = {e['msg_len']} B takes {e['ciphertext_bytes']} B "
        f"on the wire plus {e['frame_overhead_bytes']} B of framing. "
        f"The PUF and the cancelable biometric of the RTA are software emulations (a keyed noisy PUF and a random-"
        f"projection BioHash with BCH fuzzy extractors), measured on the RTA host. "
        f"The vehicle's clock is set from the laptop before each network experiment; the remaining offset was at most "
        f"{ms_value(max(offsets))} ms, well inside the freshness window ΔT = 2000 ms.\n")

    s.append("## B. Measurement Methodology\n")
    s.append(
        "Following the methodology of [B-FAIL], every operation is executed 100 times untimed (warm-up) and then "
        "5 × 1000 times with `time.perf_counter_ns()`, with fresh random inputs generated before each timed loop "
        "and garbage collection disabled inside it. We report the median and the 95th percentile (p95) in "
        "milliseconds. Each run stores an environment record (CPU, clock and governor, OS, kernel, library versions, "
        "git commit) next to its raw samples, and all tables are generated from these files. On the Raspberry Pi the "
        "throttling state and temperature are logged every second; a run at the default clock throttled, so all Pi "
        "results come from a fixed 600 MHz clock, at which no throttling occurred. Each phase is measured in two modes "
        "(D6): paper-faithful, which recomputes every value as written in Section IV, and optimized, which caches "
        "values that do not change between messages, such as the RSU's key term Q_rsu and (μ_v + x_v). Both modes "
        "produce identical, interoperable ciphertexts.\n")

    s.append("## C. Results\n")
    s.append("### 1) Primitives and protocol phases\n")
    s.append(
        f"Table testbed-primitives lists the primitive operations on both devices. A P-256 scalar multiplication of "
        f"an arbitrary point takes {m(pr['mul']['pi'])} on the vehicle and {m(pr['mul']['mac'])} on the laptop "
        f"(a factor of {ratio_mul:.0f}), a fixed-base multiplication {m(pr['mul_G']['pi'])} and "
        f"{m(pr['mul_G']['mac'])}, and point decompression {m(pr['decompress']['pi'])} on the vehicle. The hashes on "
        f"byte strings and the arithmetic modulo q cost at most "
        f"{ms(max(pr[k]['pi'] for k in ('H1', 'H2', 'H4', 'H6', 'mul_mod', 'add_mod', 'inv')))} ms on the vehicle; "
        f"H3 and H5 take {m(max(pr['H3']['pi'], pr['H5']['pi']))} because they first compress their point input. "
        f"Recovering the master secret through the emulated biometric and PUF takes {m(pr['recover_msk']['mac'])} "
        f"on the RTA.\n")
    s.append(
        f"Table testbed-phases gives the protocol phases. On the vehicle, Off-SignCryption takes "
        f"{m(P('OffSign'))} in the paper-faithful mode and {m(P('OffSign', 'optimized'))} in the optimized mode; "
        f"On-SignCryption takes {m(P('OnSign'))} and {m(P('OnSign', 'optimized'))}, respectively. The online part, "
        f"which is the only cryptographic work once the message exists, is therefore {P('OnSign') / P('OffSign') * 100:.1f}% "
        f"(faithful) and {P('OnSign', 'optimized') / P('OffSign', 'optimized') * 100:.1f}% (optimized) of the offline part. "
        f"On the RSU, Un-SignCryption of a single ciphertext takes {m(P('UnSign_single', host=MAC))}. "
        f"Registration costs the vehicle {m(P('RG1'))} (RG1) and {m(P('RG3'))} (RG3), and the RTA "
        f"{m(P('RG2', host=MAC))} (RG2, including the recovery of msk).\n")
    s.append(
        f"Offline tokens can be prepared ahead of time: in the network experiment the vehicle generated "
        f"{rate['faithful']:.1f} tokens/s in the faithful and {rate['optimized']:.1f} tokens/s in the optimized mode, "
        f"which exceeds a basic safety message rate of 10 Hz by a factor of {rate['faithful'] / 10:.1f} and "
        f"{rate['optimized'] / 10:.1f}, respectively.\n")

    s.append("### 2) End-to-end signcryption over Wi-Fi\n")
    s.append(
        f"Table testbed-e2e breaks down the latency from the moment a message is ready on the vehicle until the "
        f"RSU's verdict arrives back. For each mode, {e['n_b2b']} messages were sent back to back and {e['n_idle']} "
        f"messages each after {e['idle_ms']} ms of idle time, using pooled offline tokens. Back to back, the median "
        f"end-to-end latency is {m(E('Total', 'faithful', 'b2b'))} (p95 {m(E('Total', 'faithful', 'b2b', 1))}) in the "
        f"faithful and {m(E('Total', 'optimized', 'b2b'))} (p95 {m(E('Total', 'optimized', 'b2b', 1))}) in the "
        f"optimized mode, of which On-SignCryption takes {m(E('OnSign', 'faithful', 'b2b'))} and "
        f"{m(E('OnSign', 'optimized', 'b2b'))}, the network round trip {m(E('Network', 'faithful', 'b2b'))} and "
        f"{m(E('Network', 'optimized', 'b2b'))}, and decoding plus Un-SignCryption on the RSU "
        f"{m(E('RSU', 'faithful', 'b2b'))} and {m(E('RSU', 'optimized', 'b2b'))}. "
        f"After an idle period, the median latency rises to {m(E('Total', 'faithful', 'idle'))} and "
        f"{m(E('Total', 'optimized', 'idle'))}, almost entirely in the network round trip "
        f"({m(E('Network', 'faithful', 'idle'))} and {m(E('Network', 'optimized', 'idle'))}), while the cryptographic "
        f"components stay in the same range. " + idle_net_text(ie) +
        f"Of the {total_sent} ciphertexts, {total_sent - total_late} were accepted and {total_late} "
        f"({100 * total_late / total_sent:.2f}%) arrived after the freshness window and "
        f"{'was' if total_late == 1 else 'were'} rejected as stale; "
        f"no message was lost and no valid ciphertext was rejected for any other reason.\n")
    s.append(
        f"The RSU's time in the network experiment covers the same call as the micro-benchmark, decoding γ and "
        f"Un-SignCryption including the ledger look-up, yet its median is {m(E('RSU', 'faithful', 'b2b'))} back to "
        f"back and {m(E('RSU', 'faithful', 'idle'))} after idle periods, compared with "
        f"{m(P('UnSign_single', host=MAC))} plus {m(pr['ct_decode']['mac'])} for decoding in the micro-benchmark, "
        f"where the call runs in a tight loop. " + idle_rsu_text(ie, e["idle_ms"]) + "\n")

    s.append("### 3) Registration, revocation and tracing\n")
    s.append(
        f"Table testbed-regrev shows the management operations over the same link (optimized mode, 5 × 1000 samples "
        f"each). A complete registration RG1–RG3 takes {m(rr[('registration', 'Total_RG1-RG3')][0])} on the vehicle "
        f"(p95 {m(rr[('registration', 'Total_RG1-RG3')][1])}), of which the RTA's RG2 processing is "
        f"{m(rr[('registration', 'RG2_RTA')][0])}; writing the pseudonym to the ledger (DSMT leaf, root and block) "
        f"brings the total to {m(rr[('registration', 'Total_with_ledger')][0])}. "
        f"From the moment the vehicle's revocation is requested, it takes {m(rr[('revocation', 'Total')][0])} "
        f"(p95 {m(rr[('revocation', 'Total')][1])}) until the RSU rejects the vehicle's next message; the RTA's "
        f"Revoke operation itself takes {m(rr[('revocation', 'RTA_revoke')][0])}. All {rev_ok} of {rev_sent} "
        f"messages sent after a revocation were rejected. Tracing a pseudonym to the real identity takes "
        f"{m(rr[('trace', 'Trace_RTA')][0])} on the RTA ({m(rr[('trace', 'Trace_RTT')][0])} round trip), with "
        f"{mism} wrong identities over {npid} pseudonyms. Because the RTA and the RSU share one local ledger, these "
        f"times do not include block dissemination in a distributed ledger.\n")

    s.append("### 4) Comparison with existing schemes\n")
    s.append(
        "To compare PS-OOSC with [14]–[16] and [24]–[27] on the same hardware, we take the operation counts of "
        "Table V and price each operation class with the median measured on our devices: Ehc with SHA-256, Eepac "
        "and Esmc with P-256 point addition and scalar multiplication, Emmc and Einvc with 256-bit modular "
        "multiplication and inversion, Ebpc with the optimal ate pairing on BLS12-381, and Eexc with a 3072-bit "
        "modular exponentiation with a 256-bit exponent (about 128-bit security for all). Vehicle-side phases are "
        "priced with the Raspberry Pi and Un-SignCryption with the laptop (Table comparison-prices).\n")
    if pending:
        s.append(f"_Pending: {', '.join(pending)} have not been measured on the Raspberry Pi yet, so the signcryption "
                 f"costs of the schemes that use them are left open in Table comparison-sign and Figs. "
                 f"comparison-offline/online/total are not drawn._\n")
    if not pending:
        tot = {k: sign[k][2] for k in others}
        lo, hi = min(tot, key=tot.get), max(tot, key=tot.get)
        cheaper = [k for k in others if tot[k] < ours_tv[2]]
        no_off = [k for k in others if sign[k][0] == 0]
        s.append(
            f"With Pi prices, the total signcryption cost on the vehicle (offline plus online) of the compared schemes "
            f"ranges from {m(tot[lo])} ({lo}) to {m(tot[hi])} ({hi}) (Table comparison-sign, Fig. comparison-total). "
            f"PS-OOSC by Table V counts gives {m(ours_tv[2])}"
            + (f", above {and_list(cheaper)}" if cheaper else ", the lowest of all schemes")
            + f"; measured on the Pi, PS-OOSC takes {m(meas_fai[2])} in the faithful and {m(meas_opt[2])} in the "
              f"optimized mode. "
            + (f"The schemes without an offline phase ({and_list(no_off)}) must do all of this work after the message "
               f"exists, whereas PS-OOSC leaves {m(ours_tv[1])} by counts ({m(meas_opt[1])} measured, optimized) for "
               f"the online phase (Fig. comparison-online). " if no_off else "")
            + "\n")
    s.append(
        f"Priced this way, the Table V counts of PS-OOSC give {m(ours_tv[0])} offline and {m(ours_tv[1])} online on "
        f"the vehicle, while the measured phases are {m(meas_fai[0])} and {m(meas_fai[1])} (faithful) and "
        f"{m(meas_opt[0])} and {m(meas_opt[1])} (optimized); the difference is the work that Table V does not count, "
        f"mainly point compression and encoding. "
        + (f"With measured prices, the online phase of {', '.join(online_lower)} is cheaper than that of PS-OOSC by "
           f"Table V counts, because modular multiplication and inversion cost far less than in Table IV. "
           if online_lower else "")
        + f"For Un-SignCryption of n = 100 ciphertexts on the RSU, the priced counts range from "
          f"{m(min(v[n100] for k, v in un.items() if 'measured' not in k and v[n100] is not None))} to "
          f"{m(max(v[n100] for k, v in un.items() if 'measured' not in k and v[n100] is not None))}; PS-OOSC's count "
          f"gives {m(un['PS-OOSC (Table V counts)'][n100])} and its measured batch verification "
          f"{m(un['PS-OOSC measured (batch, faithful)'][n100])} (Fig. comparison-unsign).\n")
    comm = c["comm"]
    s.append(
        f"The ciphertext γ = (PID, δ, β, M_v, Ts) has one group element and one scalar; under the size convention of "
        f"Section VI-B it is {comm['PS-OOSC (Table V counts)'][0]} B "
        f"(the same as [14]–[16]), and as serialized in the testbed {c['comm_measured']} B (Table comparison-comm).\n")

    s.append("## D. Limitations\n")
    s.append(
        "The PUF and the biometric sensor are emulated in software, so their timings are those of the emulation. "
        "The ledger is a local hash-chained store rather than a distributed blockchain, so the registration and "
        "revocation times exclude consensus and block dissemination. The comparison prices operation counts and "
        "does not include implementation overheads of the compared schemes, which, as our own measured phases "
        "show, can be substantial on a constrained device. The vehicle is a single Raspberry Pi on one Wi-Fi link, "
        "and the results do not cover multiple vehicles contending for the channel.\n")

    s.append("## References\n")
    s.append(BFAIL_REF + "\n")
    return "\n".join(s)


def main() -> None:
    OUT.write_text(build())
    print(f"wrote {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
