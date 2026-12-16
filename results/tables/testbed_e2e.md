**End-to-end signcryption over Wi-Fi, vehicle (Pi) to RSU (Mac), ms**

| Component | Back-to-back median | Back-to-back p95 | After 500 ms idle median | After 500 ms idle p95 |
|---|---:|---:|---:|---:|
| Faithful: On-SignCryption (Pi) | 2.7659 | 3.1222 | 3.1665 | 3.2691 |
| Faithful: Encode γ + frame (Pi) | 0.6358 | 0.7195 | 0.6569 | 0.7450 |
| Faithful: Network round trip (Wi-Fi) | 3.0568 | 48.7862 | 104.6613 | 108.3898 |
| Faithful: RSU decode + Un-Sign (Mac) | 2.5877 | 4.8426 | 5.3236 | 5.6867 |
| Faithful: Total | 9.3319 | 56.5258 | 113.5070 | 116.9749 |
| Optimized: On-SignCryption (Pi) | 0.2265 | 0.3602 | 0.4468 | 0.5003 |
| Optimized: Encode γ + frame (Pi) | 0.6690 | 0.7767 | 0.8053 | 0.8791 |
| Optimized: Network round trip (Wi-Fi) | 3.8144 | 7.0448 | 107.2244 | 110.0079 |
| Optimized: RSU decode + Un-Sign (Mac) | 2.5486 | 3.6026 | 5.2485 | 5.6651 |
| Optimized: Total | 7.4113 | 10.8147 | 113.3914 | 116.2152 |

_5000 messages back to back and 1000 messages each after 500 ms of idle time, per mode, after 100 warm-up messages; |m| = 100 B, γ = 189 B + 5 B framing over TCP._
_Total = On-SignCryption + Encode + Network + RSU for every message; the medians of the components do not add up to the median of the total._
_Offline tokens were precomputed (pool), so Off-SignCryption is not on the message path._

<!-- generated from e2e_linux-armv7l-armhf32_20261212T123251Z.csv -->

**Delivery over Wi-Fi with the freshness window ΔT = 2000 ms**

| Mode | Scenario | Sent | Accepted | Late (stale, > ΔT) | Lost (timeout) | Late-or-lost rate |
|---|---:|---:|---:|---:|---:|---:|
| faithful | back-to-back | 5000 | 5000 | 0 | 0 | 0.00 % |
| faithful | after 500 ms idle | 1000 | 1000 | 0 | 0 | 0.00 % |
| optimized | back-to-back | 5000 | 5000 | 0 | 0 | 0.00 % |
| optimized | after 500 ms idle | 1000 | 999 | 1 | 0 | 0.10 % |

_Late: answered by the RSU but rejected because |now − Ts| > ΔT; lost: no reply within 10 s (the client reconnects and continues). No other verdict occurred._

<!-- generated from e2e_linux-armv7l-armhf32_20261212T123251Z.csv -->
