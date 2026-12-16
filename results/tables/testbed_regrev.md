**Registration, revocation-to-rejection and Trace over Wi-Fi (vehicle on the Pi, RTA/RSU on the Mac)**

| Part | Step | Median (ms) | p95 (ms) | Samples |
|---|---:|---:|---:|---:|
| Registration | RG1 on the vehicle | 11.0352 | 11.4241 | 5000 |
| Registration | RG2 round trip | 12.2644 | 14.4274 | 5000 |
| Registration |   of which RTA processing (RG2) | 4.8170 | 5.7125 | 5000 |
| Registration |   of which network | 7.4658 | 9.4043 | 5000 |
| Registration | RG3 on the vehicle | 13.0851 | 13.5983 | 5000 |
| Registration | Registration RG1–RG3 | 36.4572 | 38.8805 | 5000 |
| Registration | IV-F Register round trip | 6.8452 | 9.1160 | 5000 |
| Registration |   of which RTA (DSMT + block) | 2.0154 | 2.7446 | 5000 |
| Registration | Registration incl. ledger write | 43.1958 | 47.0318 | 5000 |
| Revocation | RTA IV-F Revoke (leaves, root, block) | 0.3154 | 0.4553 | 5000 |
| Revocation | Revoke request network | 3.6193 | 4.5899 | 5000 |
| Revocation | On-SignCryption of the next message | 0.2669 | 0.3843 | 5000 |
| Revocation | RSU rejects (PID revoked) | 0.6840 | 0.9363 | 5000 |
| Revocation | Message network | 3.6581 | 4.8247 | 5000 |
| Revocation | Revocation-to-rejection | 8.5793 | 10.4130 | 5000 |
| Trace | RTA Trace (msk recovery + RID) | 2.2072 | 2.7271 | 5000 |
| Trace | Trace round trip | 5.1166 | 6.1626 | 5000 |

_Optimized mode; 100 warm-up + 5 × 1000 timed samples per part, measured on the vehicle; RTA/RSU rows are the servers' own processing times returned in their replies._
_Revocation: 5100 of 5100 next messages rejected as revoked; Trace: 0 wrong RIDs over 5100 pseudonyms; timeouts: 0._
_The RTA and RSU share one local ledger, so the Revoke block reaches the RSU without network delay (block dissemination is not included)._

<!-- generated from testbed_linux-armv7l-armhf32_20261212T125830Z.csv -->
