**Pseudonym management (DSMT depth 32 + SQLite ledger): median (p95) in ms vs registered pseudonyms N**

| Operation | N = 10^3 | N = 10^4 | N = 10^5 | N = 10^6 |
|---|---:|---:|---:|---:|
| Register (IV-F: leaf + root + block + index) | 0.1260 (0.1489) | 0.1355 (0.1597) | 0.1537 (0.1968) | 0.5549 (1.3797) |
| DSMT insert (first free leaf + root) | 0.0262 (0.0270) | 0.0262 (0.0271) | 0.0264 (0.0270) | 0.0265 (0.0274) |
| Block append (SQLite commit) | 0.0223 (0.0250) | 0.0288 (0.0332) | 0.0368 (0.0459) | 0.0589 (0.8542) |
| Proof generation | 0.0043 (0.0045) | 0.0048 (0.0057) | 0.0053 (0.0059) | 0.0061 (0.0182) |
| Proof verification | 0.0157 (0.0189) | 0.0155 (0.0223) | 0.0155 (0.0165) | 0.0156 (0.0166) |
| Revoke, 1 pseudonym | 0.0780 (0.0921) | 0.0866 (0.0973) | 0.1028 (0.1349) | 0.5393 (1.1462) |
| Revoke, 3 pseudonyms (one block) | 0.1536 (0.1756) | 0.1633 (0.1899) | 0.1782 (0.2141) | 0.2303 (0.9530) |
| RSU lookup, uncached (proof checked) | 0.2932 (0.3141) | 0.2975 (0.3225) | 0.3029 (0.3227) | 0.3087 (0.4785) |
| RSU lookup, cached | 0.00021 (0.00025) | 0.00021 (0.00025) | 0.00021 (0.00025) | 0.00021 (0.00025) |
| Full-chain verification, links | 4.7242 (4.9093) | 48.2347 (49.3960) | 497.2843 (501.0867) | 5081.9962 (5207.2806) |
| Full-chain verification, DSMT replay | 33.8010 (34.2510) | 352.9230 (356.1705) | 3616.2850 (3638.5591) | 37086.7311 (37234.7132) |

_SQLite page cache 64 MB per connection (tuned, D10); WAL journal, synchronous=NORMAL. The run with untuned SQLite defaults is compared in the SQLite-tuning table._
_Iterations: 100 warm-up + 5 × 1000 per cell; full-chain verification 1 warm-up + 5 × 1 (one replay of 10^6 blocks takes tens of seconds)._
_Write operations are rolled back after every sample (untimed), so every cell is measured at exactly N._
_One block per operation; the ledger at N holds N register blocks._

<!-- generated from dsmt_darwin-arm64_20261209T091533Z_N1000.csv, dsmt_darwin-arm64_20261209T091629Z_N10000.csv, dsmt_darwin-arm64_20261209T091751Z_N100000.csv, dsmt_darwin-arm64_20261209T092358Z_N1000000.csv -->
