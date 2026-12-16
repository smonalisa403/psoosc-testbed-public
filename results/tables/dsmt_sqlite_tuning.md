**SQLite tuning: untuned defaults (2000 KiB page cache) vs 64 MB page cache**

| Operation | N | Default median (ms) | Default p95 (ms) | Default run spread (ms) | Tuned median (ms) | Tuned p95 (ms) | Tuned run spread (ms) | Δ median |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Register (IV-F: leaf + root + block + index) | 10^3 | 0.1229 | 0.1488 | 0.0033 | 0.1260 | 0.1489 | 0.0030 | +2.5% |
| Register (IV-F: leaf + root + block + index) | 10^6 | 0.8974 | 1.1937 | 0.1790 | 0.5549 | 1.3797 | 0.6235 | −38.2% |
| Revoke, 1 pseudonym | 10^3 | 0.0761 | 0.0881 | 0.00083 | 0.0780 | 0.0921 | 0.00075 | +2.6% |
| Revoke, 1 pseudonym | 10^6 | 0.1730 | 1.1758 | 0.7505 | 0.5393 | 1.1462 | 0.5188 | +211.7% |
| Revoke, 3 pseudonyms (one block) | 10^3 | 0.1491 | 0.1747 | 0.0025 | 0.1536 | 0.1756 | 0.0022 | +3.0% |
| Revoke, 3 pseudonyms (one block) | 10^6 | 0.2289 | 0.2792 | 0.00083 | 0.2303 | 0.9530 | 0.0021 | +0.6% |

_Both runs: WAL journal, synchronous=NORMAL, same code path and methodology (100 warm-up + 5 × 1000, rollback after every sample); only PRAGMA cache_size differs._
_The cache applies to each connection (ledger and RTA index)._
_Run spread: max − min of the 5 per-run medians. A spread comparable to the median means the samples are bimodal and the median depends on which mode holds just over half of them; Δ median is then not a cache effect._

<!-- generated from dsmt_darwin-arm64_20261208T091822Z.csv, dsmt_darwin-arm64_20261209T091533Z_N1000.csv, dsmt_darwin-arm64_20261209T092358Z_N1000000.csv -->
