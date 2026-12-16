"""Physical protection of the msk (M3): stage timings, reconstruction success vs noise, impostors.

Three parts (``--parts``, default all):

timing   Recorder rows (README: Measurement methodology: 100 warm-up, 5 x 1000, inputs generated before each
         timed loop) -> results/raw/msk_<host>_<ts>.csv (+ _env.json, _samples.csv.gz).
         Setup d) (protect):  W_gen (one-time per token), template_enrol, FGen_bio, PUF_enroll
                              (majority vote), FGen_puf, H1_H2_protect, protect_total
         RG2 msk part (recover): bio_read (emulated sensor), template_read, FRep_bio, PUF, FRep_puf,
                              H1_H2_recover, recover_total
         FRep_bio / FRep_puf at the default noise; FRep_bio_worst at exactly t = 26 bit errors,
         FRep_puf_worst at exactly 10 wrong repetition triples (the PUF code's limit).
         H1_H2_* time scheme.protect_msk / scheme.recover_msk with a source that returns
         precomputed values, i.e. the D_TA / ch_TA / s' equations alone.
rates    Reconstruction success vs biometric noise sigma (p_noise fixed at the default) and vs PUF
         noise p_noise (sigma fixed at the default); --trials per point, each trial with a fresh
         enrolment (person, token, PUF device, s). -> results/raw/msk_rates_<host>_<ts>.csv
impostor Acceptance of a different person (stolen token), a revoked token, and a different PUF
         device; --impostor-trials each, fresh enrolment per trial.
         -> results/raw/msk_impostor_<host>_<ts>.csv

Usage: python -m bench.bench_msk [--quick] [--parts timing rates impostor] [--sweeps sigma p_noise]
                                 [--impostors CLASS ...] [--trials 1000]
                                 [--impostor-trials 10000] [--seed N] [--only NAME ...]
"""

from __future__ import annotations

import csv
import json
import math
import secrets
import time
from datetime import datetime, timezone

import numpy as np

from psoosc import ec, scheme
from psoosc.bch import default_code
from psoosc.biometric import DEFAULT_D, DEFAULT_SIGMA, SyntheticFeatureSource, projection_matrix
from psoosc.fuzzy import FGen, FRep, puf_code
from psoosc.msk import (EmulatedKeySource, Enrollment, MskRecoveryError, MskTamperedError,
                        PhysicalKeySource)
from psoosc.puf import DEFAULT_P_NOISE, ENROLL_VOTES, EmulatedPUF

from bench.common import Recorder, banner, parse_args
from scripts.env_report import collect_env

SIGMAS = (0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5)
P_NOISES = (0.0, 0.01, 0.03, 0.05, 0.08, 0.10, 0.15)


class FixedSource(PhysicalKeySource):
    """Returns precomputed values, so protect_msk / recover_msk time only the H1/H2 equations."""

    def __init__(self, e: Enrollment) -> None:
        self.e = e

    def enroll(self) -> Enrollment:
        return self.e

    def reproduce(self, tau_TA, B_TA):
        return self.e.T_TA, self.e.A_TA


def hd(a: bytes, b: bytes) -> int:
    return (int.from_bytes(a, "big") ^ int.from_bytes(b, "big")).bit_count()


def bad_triples(w: bytes, k: int) -> bytes:
    """w with exactly k wrong repetition triples (2 of 3 bits flipped in each): the slowest input
    the PUF-stage code still decodes."""
    code, rnd = puf_code(), secrets.SystemRandom()
    e = 0
    for j in rnd.sample(range(code.outer.n), k):
        for b in rnd.sample(range(code.r), 2):
            e |= 1 << (code.r * j + b)
    return (int.from_bytes(w, "big") ^ e).to_bytes(len(w), "big")


def with_errors(w: bytes, k: int) -> bytes:
    """w with exactly k random bit errors."""
    e = 0
    for p in secrets.SystemRandom().sample(range(8 * len(w)), k):
        e |= 1 << p
    return (int.from_bytes(w, "big") ^ e).to_bytes(len(w), "big")


# ====================================================================== timing

def run_timing(rec: Recorder, rng: np.random.Generator) -> None:
    t = default_code().t

    def sources(k):
        return [EmulatedKeySource(rng=rng) for _ in range(k)]

    def enrolled(k):
        """(src, b, T, tau, R_ref, A, B) for k fresh sources (all untimed)."""
        out = []
        for src in sources(k):
            b = src.template(src.features.enrolment())
            T, tau = FGen(b)
            R = src.puf.enroll_response(T)
            A, B = FGen(R, puf_code())
            out.append((src, b, T, tau, R, A, B))
        return out

    # ----------------------------------------------- protect (Setup d)
    rec.measure("W_gen", lambda k: [secrets.token_bytes(32) for _ in range(k)],
                lambda seed: projection_matrix(seed, DEFAULT_D), meta={"part": "protect"})
    rec.measure("template_enrol", lambda k: [(s.template, s.features.enrolment()) for s in sources(k)],
                lambda x: x[0](x[1]), meta={"part": "protect"})
    rec.measure("FGen_bio", lambda k: [s.template(s.features.enrolment()) for s in sources(k)],
                FGen, meta={"part": "protect"})
    rec.measure("PUF_enroll", lambda k: [(s.puf, secrets.token_bytes(32)) for s in sources(k)],
                lambda x: x[0].enroll_response(x[1]), meta={"part": "protect", "votes": ENROLL_VOTES})
    rec.measure("FGen_puf", lambda k: [s.puf(secrets.token_bytes(32)) for s in sources(k)],
                lambda R: FGen(R, puf_code()), meta={"part": "protect"})

    def h_inputs(k):
        out = []
        for (_, _, T, tau, _, A, B) in enrolled(k):
            s = ec.rand_scalar()
            out.append((s, ec.mul_G(s), FixedSource(Enrollment(T_TA=T, tau_TA=tau, A_TA=A, B_TA=B))))
        return out

    rec.measure("H1_H2_protect", h_inputs, lambda x: scheme.protect_msk(x[0], x[1], x[2]),
                meta={"part": "protect"})
    rec.measure("protect_total", lambda k: [(s := ec.rand_scalar(), ec.mul_G(s), src) for src in sources(k)],
                lambda x: scheme.protect_msk(x[0], x[1], x[2]), meta={"part": "protect"})

    # ----------------------------------------------- recover (RG2, msk part)
    rec.measure("bio_read", sources, lambda s: s.features.reading(), meta={"part": "recover"})
    rec.measure("template_read", lambda k: [(s.template, s.features.reading()) for s in sources(k)],
                lambda x: x[0](x[1]), meta={"part": "recover"})
    rec.measure("FRep_bio", lambda k: [(src.template(src.features.reading()), tau)
                                       for (src, _, _, tau, _, _, _) in enrolled(k)],
                lambda x: FRep(x[0], x[1]), meta={"part": "recover", "errors": "default"})
    rec.measure("FRep_bio_worst", lambda k: [(with_errors(b, t), tau) for (_, b, _, tau, _, _, _) in enrolled(k)],
                lambda x: FRep(x[0], x[1]), meta={"part": "recover", "errors": t})
    rec.measure("PUF", lambda k: [(s.puf, secrets.token_bytes(32)) for s in sources(k)],
                lambda x: x[0](x[1]), meta={"part": "recover"})
    pc = puf_code()
    rec.measure("FRep_puf", lambda k: [(src.puf(T), B) for (src, _, T, _, _, _, B) in enrolled(k)],
                lambda x: FRep(x[0], x[1], pc), meta={"part": "recover", "errors": "default"})
    rec.measure("FRep_puf_worst", lambda k: [(bad_triples(R, pc.t_outer), B) for (_, _, _, _, R, _, B) in enrolled(k)],
                lambda x: FRep(x[0], x[1], pc), meta={"part": "recover", "errors": f"{pc.t_outer} triples x 2"})

    def protected(k, fixed=False):
        out = []
        for (src, _, T, tau, _, A, B) in enrolled(k):
            s = ec.rand_scalar()
            if fixed:
                src = FixedSource(Enrollment(T_TA=T, tau_TA=tau, A_TA=A, B_TA=B))
            out.append((scheme.protect_msk(s, ec.mul_G(s), src), src, s))
        return out

    def check_s(x, s):
        assert s == x[2], "msk recovery returned a wrong s"

    rec.measure("H1_H2_recover", lambda k: protected(k, fixed=True),
                lambda x: scheme.recover_msk(x[0], x[1]), after=check_s, meta={"part": "recover"})
    rec.measure("recover_total", protected, lambda x: scheme.recover_msk(x[0], x[1]),
                after=check_s, meta={"part": "recover"})


# ====================================================================== success rates

def binom_tail(n: int, p: float, t: int) -> float:
    """P[Bin(n, p) > t]."""
    if p <= 0:
        return 0.0
    return max(0.0, 1.0 - sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(t + 1)))


def predicted_success(sigma: float, p_noise: float) -> float:
    """Binomial approximation. Biometric: template bits flip w.p. arctan(sigma)/pi, BCH(256, 40)
    corrects t = 26. PUF: bits differ from the majority-vote reference w.p.
    p_puf = p(1-q) + q(1-p), q = P[majority of ENROLL_VOTES wrong]; a repetition triple is wrong
    w.p. P[>= 2 of 3 flips]; the outer BCH(511, 421) corrects t = 10 wrong triples."""
    code, pc = default_code(), puf_code()
    p_bio = math.atan(sigma) / math.pi
    v = ENROLL_VOTES
    q = sum(math.comb(v, i) * p_noise ** i * (1 - p_noise) ** (v - i) for i in range(v // 2 + 1, v + 1))
    p_puf = p_noise * (1 - q) + q * (1 - p_noise)
    p_triple = sum(math.comb(pc.r, i) * p_puf ** i * (1 - p_puf) ** (pc.r - i) for i in range(pc.r // 2 + 1, pc.r + 1))
    return (1 - binom_tail(code.n, p_bio, code.t)) * (1 - binom_tail(pc.outer.n, p_triple, pc.t_outer))


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def attempt(record, src, s) -> str:
    try:
        got = scheme.recover_msk(record, src)
    except MskRecoveryError as e:
        return f"fail_{e.stage}"
    except MskTamperedError:
        return "fail_ch"
    return "ok" if got == s else "wrong_s_accepted"


OUTCOMES = ("ok", "fail_bio", "fail_puf", "fail_ch", "wrong_s_accepted")


def rate_point(sweep: str, sigma: float, p_noise: float, trials: int, rng) -> dict:
    counts = dict.fromkeys(OUTCOMES, 0)
    ber_bio, ber_puf = [], []
    for _ in range(trials):
        src = EmulatedKeySource(sigma=sigma, p_noise=p_noise, rng=rng)
        s = ec.rand_scalar()
        record = scheme.protect_msk(s, ec.mul_G(s), src)
        counts[attempt(record, src, s)] += 1
        # BER on one independent extra reading of each component (same distribution).
        ber_bio.append(hd(src.template(src.features.enrolment()), src.template(src.features.reading())) / 256)
        c = secrets.token_bytes(32)
        ber_puf.append(hd(src.puf.enroll_response(c), src.puf(c)) / src.puf.response_bits)
    lo, hi = wilson(counts["ok"], trials)
    return {"sweep": sweep, "sigma": sigma, "p_noise": p_noise, "trials": trials,
            "successes": counts["ok"], "success_rate": counts["ok"] / trials, "ci95_lo": lo, "ci95_hi": hi,
            **{k: counts[k] for k in OUTCOMES[1:]},
            "ber_bio_mean": float(np.mean(ber_bio)), "ber_puf_mean": float(np.mean(ber_puf)),
            "predicted_success": predicted_success(sigma, p_noise)}


def run_rates(trials: int, rng, sweeps=("sigma", "p_noise")) -> list[dict]:
    rows = []
    if "sigma" in sweeps:
        for sigma in SIGMAS:
            rows.append(rate_point("sigma", sigma, DEFAULT_P_NOISE, trials, rng))
            print_rate(rows[-1])
    if "p_noise" in sweeps:
        for p in P_NOISES:
            rows.append(rate_point("p_noise", DEFAULT_SIGMA, p, trials, rng))
            print_rate(rows[-1])
    return rows


def print_rate(r: dict) -> None:
    print(f"  {r['sweep']:<8} sigma={r['sigma']:<5} p_noise={r['p_noise']:<5} success "
          f"{r['successes']}/{r['trials']} ({r['success_rate']:.4f}, predicted {r['predicted_success']:.4f}) "
          f"bio={r['fail_bio']} puf={r['fail_puf']} ch={r['fail_ch']} wrong={r['wrong_s_accepted']}", flush=True)


# ====================================================================== impostors

IMPOSTORS = {
    "other_person_same_token": lambda src, rng: EmulatedKeySource(SyntheticFeatureSource(rng=rng),
                                                                  src.template, src.puf),
    "revoked_token": lambda src, rng: EmulatedKeySource(src.features, src.template.revoked(), src.puf),
    "other_puf_device": lambda src, rng: EmulatedKeySource(src.features, src.template, EmulatedPUF(rng=rng)),
}


def run_impostors(trials: int, rng, which=tuple(IMPOSTORS)) -> list[dict]:
    rows = []
    for name, make in IMPOSTORS.items():
        if name not in which:
            continue
        counts = dict.fromkeys(OUTCOMES, 0)
        for _ in range(trials):
            src = EmulatedKeySource(rng=rng)
            s = ec.rand_scalar()
            record = scheme.protect_msk(s, ec.mul_G(s), src)
            counts[attempt(record, make(src, rng), s)] += 1
        accepted = counts["ok"] + counts["wrong_s_accepted"]
        lo, hi = wilson(accepted, trials)
        rows.append({"impostor": name, "trials": trials, "accepted": accepted,
                     "acceptance_rate": accepted / trials, "ci95_hi": hi,
                     **{k: counts[k] for k in OUTCOMES[1:4]}})
        print(f"  {name:<26} accepted {accepted}/{trials} (95% upper {hi:.2e}); "
              f"rejected bio={counts['fail_bio']} puf={counts['fail_puf']} ch={counts['fail_ch']}", flush=True)
    return rows


# ====================================================================== output

def write_csv(cfg, kind: str, rows: list[dict], extra: dict) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cfg.out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"msk_{kind}_{cfg.host}_{ts}"
    path = cfg.out_dir / f"{stem}.csv"
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    env = collect_env(cfg.args)
    env.update({"bench": f"msk_{kind}", "host_label": cfg.host, "quick": cfg.quick, "csv": path.name,
                "started_utc": ts, **extra})
    (cfg.out_dir / f"{stem}_env.json").write_text(json.dumps(env, indent=2, default=str) + "\n")
    print(f"wrote {path}")


def params_record() -> dict:
    code = default_code()
    return {"emulation": {"d": DEFAULT_D, "template_bits": 256, "sigma_default": DEFAULT_SIGMA,
                          "p_noise_default": DEFAULT_P_NOISE, "puf_enroll_votes": ENROLL_VOTES,
                          "bch": {"m": code.m, "n_full": code.n_full, "k_full": code.k_full,
                                  "n": code.n, "k": code.k, "t": code.t}}}


def main(argv=None) -> None:
    def add(p):
        p.add_argument("--parts", nargs="+", default=["timing", "rates", "impostor"],
                       choices=["timing", "rates", "impostor"])
        p.add_argument("--sweeps", nargs="+", default=["sigma", "p_noise"], choices=["sigma", "p_noise"],
                       help="success-rate sweeps to run (rates part)")
        p.add_argument("--impostors", nargs="+", default=list(IMPOSTORS), choices=list(IMPOSTORS),
                       help="impostor classes to run (impostor part)")
        p.add_argument("--trials", type=int, default=None, help="trials per rate point (default 1000)")
        p.add_argument("--impostor-trials", type=int, default=None, help="trials per impostor class (default 10000)")
        p.add_argument("--seed", type=int, default=None, help="numpy seed for all noise (default random, recorded)")

    cfg, ns = parse_args("msk", __doc__.splitlines()[0], add, argv)
    seed = ns.seed if ns.seed is not None else secrets.randbits(63)
    trials = ns.trials or (100 if cfg.quick else 1000)
    imp_trials = ns.impostor_trials or (500 if cfg.quick else 10000)
    cfg.args.update({"seed": seed, "trials": trials, "impostor_trials": imp_trials})
    rng = np.random.default_rng(seed)
    banner(cfg)
    print(f" seed {seed}")

    if "timing" in ns.parts:
        rec = Recorder(cfg)
        rec.env_extra.update({"seed": seed, **params_record()})
        run_timing(rec, rng)
        rec.write()
    if "rates" in ns.parts:
        t0 = time.time()
        rows = run_rates(trials, rng, ns.sweeps)
        write_csv(cfg, "rates", rows, {"seed": seed, "wall_s": time.time() - t0, **params_record()})
    if "impostor" in ns.parts:
        t0 = time.time()
        rows = run_impostors(imp_trials, rng, ns.impostors)
        write_csv(cfg, "impostor", rows, {"seed": seed, "wall_s": time.time() - t0, **params_record()})


if __name__ == "__main__":
    main()
