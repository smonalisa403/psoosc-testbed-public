**Protocol phases on both devices, median / p95 (ms), D6 paper-faithful and optimized modes**

| Phase | Runs on | Pi faithful | Pi optimized | Mac faithful | Mac optimized |
|---|---:|---:|---:|---:|---:|
| Setup (incl. msk protection) | RTA | 8.2837 / 10.2122 | 8.2921 / 10.2955 | 0.2462 / 0.2717 | 0.2438 / 0.2551 |
| RG1 | Vehicle | 10.9190 / 11.2433 | 10.9265 / 11.2636 | 0.2251 / 0.2441 | 0.2256 / 0.2586 |
| RG2 (incl. msk recovery) | RTA | 21.1854 / 25.6106 | 21.3763 / 25.4094 | 0.5882 / 0.6508 | 0.5828 / 0.6348 |
| RG3 | Vehicle | 11.6796 / 12.0603 | 12.9169 / 13.3683 | 0.2469 / 0.2621 | 0.2806 / 0.2964 |
| RG4 request | RSU | 1.6290 / 1.6804 | 1.6265 / 1.6845 | 0.0376 / 0.0461 | 0.0387 / 0.0503 |
| RG4 issue (incl. msk recovery) | RTA | 10.1043 / 12.4515 | 10.2641 / 12.6001 | 0.3366 / 0.3868 | 0.3157 / 0.3623 |
| RG4 check | RSU | 11.6747 / 12.1118 | 11.7285 / 12.0859 | 0.2450 / 0.2652 | 0.2505 / 0.2648 |
| Off-SignCryption | Vehicle | 20.3883 / 20.8543 | 10.9667 / 11.3542 | 0.4155 / 0.4299 | 0.2241 / 0.2345 |
| On-SignCryption | Vehicle | 2.6135 / 2.7441 | 0.1443 / 0.1552 | 0.0722 / 0.0882 | 0.0051 / 0.0053 |
| Un-SignCryption, n = 1 | RSU | 30.7053 / 31.3582 | 30.6895 / 31.3869 | 0.6313 / 0.6498 | 0.6310 / 0.6496 |
| Individual verification | RSU | 30.6914 / 31.3248 | 30.6546 / 31.2814 | 0.6318 / 0.6505 | 0.6300 / 0.6494 |
| Trace (incl. msk recovery) | RTA | 19.9492 / 23.5469 | 20.0101 / 23.8010 | 0.5980 / 0.6549 | 0.5939 / 0.6514 |

_Every phase was measured on both devices; in the deployment the vehicle phases run on the Pi and the RSU/RTA phases on the Mac. 100 warm-up + 5 × 1000 timed calls each._
_Optimized mode (D6): cached Q_rsu, (μ_v + x_v) and (μ_rsu + x_rsu)^−1; mode-independent phases were measured in both runs. Un-SignCryption reads the PID from the ledger (warm cache)._

<!-- generated from phases_darwin-arm64_20261207T181734Z.csv, phases_darwin-arm64_20261208T064025Z.csv, phases_darwin-arm64_20261208T084205Z.csv, phases_darwin-arm64_20261208T100012Z.csv, phases_linux-armv7l-armhf32_20261212T094336Z.csv -->
