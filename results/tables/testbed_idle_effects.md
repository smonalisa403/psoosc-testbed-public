**Effects of idle periods: Wi-Fi beacon timing and RSU CPU idle**

| Data | Test | Value | Details |
|---|---:|---:|---:|
| 2.4 GHz, faithful, after idle | arrival phase R at T = beacon | 0.731 | T ± 0.1 ms: 0.041 / 0.032; back-to-back: 0.083; gaps of 5 or 6 beacons: 75.0 % |
| 5 GHz, faithful, after idle | arrival phase R at T = beacon | 0.895 | T ± 0.1 ms: 0.058 / 0.046; back-to-back: 0.024; gaps of 5 or 6 beacons: 97.7 % |
| 5 GHz, optimized, after idle | arrival phase R at T = beacon | 0.907 | T ± 0.1 ms: 0.034 / 0.038; back-to-back: 0.005; gaps of 5 or 6 beacons: 99.6 % |
| 5 GHz, faithful, after idle | network ≤ base + one beacon + 5 ms | 96.3 % | base 3.0568 ms, median 104.6613 ms, p99 328.0683 ms |
| 5 GHz, optimized, after idle | network ≤ base + one beacon + 5 ms | 98.2 % | base 3.8144 ms, median 107.2244 ms, p99 113.1210 ms |
| RSU, faithful | Spearman(idle gap, RSU time) | 0.40 | gap 4–6 ms: 2.5549 ms (n = 3374); gap 6–10 ms: 3.0804 ms (n = 732); gap 10–20 ms: 4.0407 ms (n = 513); gap 20–50 ms: 4.4455 ms (n = 259); gap 50–inf ms: 4.7126 ms (n = 121); after idle: 5.3236 ms |
| RSU, optimized | Spearman(idle gap, RSU time) | 0.05 | gap 0–4 ms: 2.5478 ms (n = 4575); gap 4–6 ms: 2.5519 ms (n = 350); gap 6–10 ms: 2.6202 ms (n = 60); after idle: 5.2485 ms |

_Beacon interval 102.4 ms (100 TU) and DTIM 1, from the vehicle's recorded `iw dev wlan0 link`. R = mean resultant length of the arrival times at the laptop modulo T (1 = one phase, near 0 = spread evenly)._
_Idle gap before a back-to-back message, estimated on the vehicle: half the previous network round trip + On-SignCryption + encoding; bins with fewer than 50 messages are left out._

<!-- generated from e2e_linux-armv7l-armhf32_20261212T123251Z.csv, servers_20261212T075405Z.log, servers_20261212T122958Z.log -->
