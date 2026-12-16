# PS-OOSC testbed

PS-OOSC is a signcryption scheme for vehicle-to-infrastructure messages in the Internet of Vehicles. A
vehicle does the expensive elliptic-curve work *offline*, before a message exists, so that when a safety
message is ready only a few hashes and one modular operation remain *online*. A roadside unit (RSU) can
decrypt and verify many ciphertexts at once (batch verification), and locates the invalid ones in a
failed batch by recursive halving. Vehicles use pseudonyms that the trusted authority (RTA) can trace
to a real identity when needed. The pseudonyms are registered, validated and revoked through a sparse
Merkle tree whose roots are kept on a hash-chained ledger. The RTA's master secret key is never stored:
it is re-derived on demand from a biometric template and a physical unclonable function (PUF) through
fuzzy extractors.

This repository holds a pure-Python implementation on NIST P-256, the unit and negative tests, every
benchmark, the raw results of the physical testbed, and the scripts that turn those results into the
tables and figures of the paper. Implementation choices and corrections are documented in
[docs/DEVIATIONS.md](docs/DEVIATIONS.md).

> The console figures in the paper were produced at development commits e9f1d65 (laptop) and 091b999 (Pi);
> this repository is a cleaned snapshot of the same code.

## Hardware

| Role | Device |
|---|---|
| Vehicle on-board unit (OBU) | Raspberry Pi 4 Model B (Raspbian 12 bookworm, 32-bit armhf userland on the 64-bit `rpi-v8` kernel) |
| RTA + RSU | MacBook Air M2 (macOS 15.6.1) |
| Network | TP-Link Archer C50 router, isolated (no internet); the Pi on Wi-Fi, the laptop on Wi-Fi |

The PUF and the biometric sensor are **software emulations** (see below); no dedicated hardware is used.
The Pi's band, channel and bit rates are recorded in each run's `run_info.json` and `system/` folder.

## Software versions

| | Laptop | Raspberry Pi |
|---|---|---|
| Python | 3.13.3 (64-bit) | 3.11.2 (32-bit armhf) |
| pycryptodome | 4.7.0 | 4.7.0 (piwheels) |
| gmpy2 | 2.3.2 | 2.1.2 (Debian `python3-gmpy2`; no armv7l wheel exists) |
| numpy | 2.4.6 | 2.4.6 (piwheels) |
| py_arkworks_bls12381 | 0.5.0 | 0.5.0 (piwheels) |
| pytest | 9.2.0 | 9.2.0 |
| matplotlib / PyYAML | 3.11.2 / 6.0.4 | not needed |

Full pins: [requirements.txt](requirements.txt) (laptop) and [requirements-pi.txt](requirements-pi.txt) (Pi).
The exact versions used for every result are also recorded in the `*_env.json` file next to each CSV.

## Installation (laptop)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`pip install -e ".[test,analysis,baselines]"` (from [pyproject.toml](pyproject.toml)) works as well.

## Tests

```bash
python -m pytest            # must pass before any benchmark
```

The suite covers the full protocol round trip (registration, Off/On-SignCryption, Un-SignCryption, batch
verification for n ∈ {1, 2, 10, 100}), master-key recovery, tracing, and the pseudonym tree and ledger. It
also has negative tests, each of which must be rejected: tampered `delta`, `beta`, `M`, `PID` or `Ts`, a replay
within ΔT, a stale `Ts`, a revoked or unknown PID, a wrong RSU key, a batch with one invalid ciphertext (which
must be located), a wrong biometric, a wrong PUF device, and an altered `D_TA`. It also checks that the
paper-faithful and optimized modes produce interoperable ciphertexts.

## Measurement methodology

- Timer `time.perf_counter_ns()`, garbage collection disabled inside timed loops.
- Each operation: 100 untimed warm-up iterations, then 5 runs × 1000 timed iterations, with fresh random inputs
  generated before each timed loop. Exceptions (e.g. batch verification) are listed in DEVIATIONS.md.
- Recorded: mean, std, median, p95, min, max. The paper reports the median, and the tables show p95 too.
- Raw CSVs are in ns. All reported times are in ms with 4 decimals and at least 2 significant digits.
- Fixed-base `k·P` and arbitrary-point `k·Q` scalar multiplications are timed separately. The primitive timings
  feed a cost model that `analysis/model_vs_measured.py` compares with the measured phase times.
- On the Pi: CPU frequency and governor are recorded, and `vcgencmd get_throttled` is checked before and after
  every run. A run that throttled is discarded and repeated at a fixed 600 MHz (performance governor).

## Reproducibility

Every benchmark writes `results/raw/<bench>_<host>_<timestamp>.csv` and an `_env.json` file next to it with the
CPU, cores, clock and governor, RAM, OS, kernel, Python and library versions and the git commit. Every number
in a table or figure is generated from these CSVs by a script in `analysis/`; no table is typed by hand.
`<host>` is a non-identifying label (`darwin-arm64` for the laptop, `linux-armv7l-armhf32` for the Pi); hostnames
are never recorded.

## Emulated physical-security components

- **Cancelable biometric**: a synthetic feature vector (d = 128), random-projection BioHash with a user token
  seed (256-bit template). Revocation means a new token seed. Fresh readings add Gaussian noise σ.
- **Stage 1 fuzzy extractor**: stabilizes the template (code-offset, BCH).
- **Emulated PUF**: SHAKE-256(device secret ‖ challenge), 256 bits, with independent bit flips of probability
  `p_noise` on each evaluation.
- **Stage 2 fuzzy extractor** (code-offset, BCH) over the PUF response.

`bench/bench_msk.py` measures protect/recover times, reconstruction success against σ and `p_noise`, and the
impostor acceptance rate.

## Benchmarks (single machine)

```bash
python -m bench.bench_primitives      # EC, mod-q and hash primitives
python -m bench.bench_phases          # Setup, RG1-RG4, Off/On-Sign, Un-Sign; paper-faithful and optimized modes
python -m bench.bench_msk             # msk protection/recovery, noise sweeps, impostor rates
python -m bench.bench_dsmt            # pseudonym tree + ledger, 10^3 ... 10^6 leaves
python -m bench.bench_batch           # batch vs individual verification, batches with invalid ciphertexts
python -m bench.bench_baseline_prims  # pairing (BLS12-381), modexp, ... for the compared schemes
```

Add `--quick` for a short smoke run. Its results go to `results/quick/`, never to `results/raw/`.

## Pi–laptop testbed

Step-by-step instructions: [MAC_RUN_README.txt](MAC_RUN_README.txt) (laptop) and [PI_README.txt](PI_README.txt) (Pi).
Both devices join the isolated router. The laptop runs the RTA (TCP 5556) and the RSU (TCP 5555) in one
process (`net/mac_servers.py`), and the Pi runs the vehicle client.

| Where | Command | What it does |
|---|---|---|
| laptop, with internet | `bash scripts/make_pi_bundle.sh` | `dist/ps-oosc-pi.tar.gz`: code, tests, piwheels armv7l wheels |
| Pi, once, with internet | `bash scripts/pi_setup.sh`, then `.venv/bin/python -m pytest -q` | apt packages, `.venv`, wheels, tests |
| laptop | `bash scripts/mac_start_servers.sh` | runs pytest, prints the laptop's IP, starts the RTA and RSU servers; log in `results/testbed_mac/` |
| Pi | `bash scripts/pi_run_all.sh <LAPTOP_IP>` | clock sync, pytest, bench_primitives, bench_phases, bench_e2e, bench_testbed, scenario; throttling monitor; `results/pi_run_<time>.tar.gz` |
| laptop, afterwards | `bash scripts/mac_import_pi_run.sh <tarball>` | unpacks into `results/pi_runs/`, copies the CSVs into `results/raw/` |

The router has no NTP, so `scripts/clock_sync.py` sets the Pi's clock from the laptop before every network step.
To check everything on one machine (results go to `results/quick/`):

```bash
bash scripts/mac_start_servers.sh --local          # terminal A
bash scripts/pi_run_all.sh 127.0.0.1 --quick       # terminal B
```

## Demo (console figures)

```bash
bash scripts/mac_start_servers.sh --demo           # laptop
bash scripts/pi_demo.sh <LAPTOP_IP>                # Pi
```

One vehicle session prints one timestamped line per protocol step: registration, Off/On-SignCryption, RSU accept,
a tampered ciphertext and a replay rejected, revocation, and trace. Secrets are never printed. Console values are
for the figure only, and paper numbers come from the benchmark CSVs. The text output of the session in the paper is in
`results/screenshots/demo_20261213T172656Z/demo_console.txt` (laptop log:
`results/testbed_mac/demo_20261213T172549Z.log`). The screenshot images are not included in this repository.
`bash scripts/pi_scenario.sh <LAPTOP_IP>` runs the longer scenario (10 messages, attacks, revocation, trace).

## Regenerating the paper's tables

All scripts read `results/raw/` (and `results/pi_runs/`, `results/testbed_mac/` where noted) and write Markdown +
LaTeX (booktabs) to `results/tables/` and PDFs to `results/figures/`. Run them from the repository root.

| Output in `results/tables/` | Command |
|---|---|
| `primitives`, `phases`, `batch`, `batch_invalid`, `msk_timing`, `msk_success`, `msk_impostor`, `dsmt_ops`, `dsmt_sizes`, `dsmt_sqlite_tuning`, `ledger_vs_m2` | `python -m analysis.make_tables --host darwin-arm64` |
| `msk_params` | `python -m analysis.msk_params --host darwin-arm64` |
| `comm_cost` (from actual serialized bytes) | `python -m analysis.comm_cost --host darwin-arm64` |
| `model_vs_measured`, `opcounts_vs_paper` | `python -m analysis.model_vs_measured --host linux-armv7l-armhf32` (and `--host darwin-arm64`) |
| `testbed_primitives`, `testbed_phases`, `testbed_e2e`, `testbed_regrev` | `python -m analysis.testbed_tables` |
| `testbed_idle_effects` (reads `results/pi_runs/`, `results/testbed_mac/`) | `python -m analysis.idle_effects` |
| `comparison_prices`, `comparison_sign`, `comparison_unsign`, `comparison_comm`, `comparison_paper_check` + `results/figures/comparison_*.pdf` | `python -m analysis.comparison` (operation counts from `baselines/opcounts.yaml`) |
| `results/figures/dsmt_register_cdf.pdf` | `python -m analysis.make_figures --host darwin-arm64` |

`msk_params` and `comm_cost` compute their values and also write a new CSV to `results/raw/`. Every other
script only reads existing CSVs.

## Repository layout

```
psoosc/      the scheme: curve, hashes, encodings, entities, PUF/biometric/fuzzy extractor, sparse Merkle tree, ledger
net/         TCP framing, RTA/RSU servers, vehicle client, scenario, demo
bench/       benchmarks (timing harness in bench/common.py)
analysis/    CSV -> tables and figures
baselines/   operation counts of the compared schemes (opcounts.yaml)
scripts/     environment record, Pi setup/run/bundle scripts, clock sync, laptop server launcher
tests/       unit, protocol and negative tests
results/     raw/ CSVs + env.json, tables/, figures/, pi_runs/ (Pi run records), testbed_mac/ (laptop logs)
docs/        DEVIATIONS.md
```

## License

MIT, see [LICENSE](LICENSE).
