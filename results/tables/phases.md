**Phase times (D6 faithful and optimized modes)**

| Phase | Mode | Median (ms) | p95 (ms) | Samples |
|---|---:|---:|---:|---:|
| Setup (RTA)† | both‡ | 0.2447 | 0.2628 | 10000 |
| RG1 (vehicle) | both‡ | 0.2253 | 0.2513 | 10000 |
| RG2 (RTA)† | both‡ | 0.5853 | 0.6420 | 10000 |
| RG3 (vehicle) | faithful | 0.2469 | 0.2621 | 5000 |
| RG3 (vehicle) | optimized | 0.2806 | 0.2964 | 5000 |
| RG4 request (RSU) | both‡ | 0.0380 | 0.0478 | 10000 |
| RG4 issue (RTA)† | both‡ | 0.3254 | 0.3780 | 10000 |
| RG4 check (RSU) | faithful | 0.2450 | 0.2652 | 5000 |
| RG4 check (RSU) | optimized | 0.2505 | 0.2648 | 5000 |
| Off-SignCryption (vehicle) | faithful | 0.4155 | 0.4299 | 5000 |
| Off-SignCryption (vehicle) | optimized | 0.2241 | 0.2345 | 5000 |
| On-SignCryption (vehicle) | faithful | 0.0722 | 0.0882 | 5000 |
| On-SignCryption (vehicle) | optimized | 0.0051 | 0.0053 | 5000 |
| Un-SignCryption, n = 1 (RSU) | faithful | 0.6313 | 0.6498 | 5000 |
| Un-SignCryption, n = 1 (RSU) | optimized | 0.6310 | 0.6496 | 5000 |
| Individual verification (RSU) | faithful | 0.6318 | 0.6505 | 5000 |
| Individual verification (RSU) | optimized | 0.6300 | 0.6494 | 5000 |
| Trace (RTA)† | both‡ | 0.5958 | 0.6533 | 10000 |
| Un-SignCryption, n = 1, cold ledger cache (RSU) | faithful | 0.9332 | 0.9682 | 5000 |
| Un-SignCryption, n = 1, cold ledger cache (RSU) | optimized | 0.9316 | 0.9535 | 5000 |

_† includes msk protection (Setup) or recovery (RG2, RG4, Trace) through the emulated biometric, BCH fuzzy extractors and noisy PUF (M3)._
_‡ Mode-independent phase: the same code runs in both D6 modes, so the row gives the median and p95 of the pooled samples of the faithful and the optimized run (per-mode rows are in the raw CSV)._
_RG3 and RG4 check exclude the ledger write (measured in the DSMT table)._
_Un-SignCryption rows look PIDs up on the ledger (M4: SQLite ledger, DSMT proof checked on a cache miss, warm cache in steady state); comparison with M2 in the ledger table._
_Optimized: Off-SignCryption includes D6b (compress(L_v), H5(L_v)); RG3 includes D6c (encodings of PID, X_v, R_v cached)._
_Rows come from several runs: phases_darwin-arm64_20261208T064025Z.csv: RG3 (faithful), RG4_check (faithful), OffSign (faithful), OnSign (faithful), RG3 (optimized), RG4_check (optimized), OffSign (optimized), OnSign (optimized); phases_darwin-arm64_20261208T084205Z.csv: Setup (faithful), RG4_RTA (faithful), Setup (optimized), RG4_RTA (optimized); phases_darwin-arm64_20261208T100012Z.csv: RG2 (faithful), UnSign_single (faithful), Verify_indiv (faithful), Trace (faithful), RG2 (optimized), UnSign_single (optimized), Verify_indiv (optimized), Trace (optimized), UnSign_single_cold (faithful), UnSign_single_cold (optimized); all other rows from phases_darwin-arm64_20261207T181734Z.csv._

<!-- generated from phases_darwin-arm64_20261207T181734Z.csv, phases_darwin-arm64_20261208T064025Z.csv, phases_darwin-arm64_20261208T084205Z.csv, phases_darwin-arm64_20261208T100012Z.csv -->
