**Un-SignCryption with the ledger lookup (M4) vs the in-memory directory (M2), medians**

| Operation | RSU mode | M2 in-memory (ms) | M4 ledger (ms) | Δ (ms) | Δ |
|---|---:|---:|---:|---:|---:|
| Un-SignCryption, n = 1 (RSU) | faithful | 0.6353 | 0.6313 | −0.0040 | −0.6% |
| Un-SignCryption, n = 1 (RSU) | optimized | 0.6328 | 0.6310 | −0.0018 | −0.3% |
| Un-SignCryption, n = 1, cold ledger cache (RSU) | faithful | 0.6353 | 0.9332 | 0.2979 | +46.9% |
| Un-SignCryption, n = 1, cold ledger cache (RSU) | optimized | 0.6328 | 0.9316 | 0.2988 | +47.2% |
| Individual verification (RSU) | faithful | 0.6355 | 0.6318 | −0.0037 | −0.6% |
| Individual verification (RSU) | optimized | 0.6333 | 0.6300 | −0.0033 | −0.5% |
| Batch (US3), n = 1 | faithful | 0.6304 | 0.6293 | −0.0011 | −0.2% |
| Batch (US3), n = 5 | faithful | 2.3206 | 2.3178 | −0.0028 | −0.1% |
| Batch (US3), n = 10 | faithful | 4.4469 | 4.4055 | −0.0413 | −0.9% |
| Batch (US3), n = 20 | faithful | 8.6724 | 8.6383 | −0.0341 | −0.4% |
| Batch (US3), n = 50 | faithful | 21.3387 | 21.2627 | −0.0760 | −0.4% |
| Batch (US3), n = 100 | faithful | 42.6134 | 42.4895 | −0.1239 | −0.3% |
| Batch (US3), n = 200 | faithful | 85.0414 | 84.5153 | −0.5261 | −0.6% |
| Batch (US3), n = 500 | faithful | 211.8139 | 211.1420 | −0.6719 | −0.3% |
| Individual, n = 1 | faithful | 0.6302 | 0.6281 | −0.0021 | −0.3% |
| Individual, n = 5 | faithful | 3.1686 | 3.1478 | −0.0208 | −0.7% |
| Individual, n = 10 | faithful | 6.2933 | 6.2615 | −0.0318 | −0.5% |
| Individual, n = 20 | faithful | 12.6058 | 12.5934 | −0.0124 | −0.1% |
| Individual, n = 50 | faithful | 31.5774 | 31.4209 | −0.1566 | −0.5% |
| Individual, n = 100 | faithful | 63.2782 | 62.9007 | −0.3775 | −0.6% |
| Individual, n = 200 | faithful | 126.6272 | 125.7540 | −0.8733 | −0.7% |
| Individual, n = 500 | faithful | 315.9797 | 318.2170 | 2.2373 | +0.7% |

_M4: each PID is resolved through the RSU's ledger view (sync with new blocks, cache; on a miss SQL read, DSMT proof verified against the latest root, 2 point decompressions, H4). The cache is warm in steady state._
_Cold-cache row: the cache is cleared before every sample; compared with the M2 Un-SignCryption row._
_M2 and M4 were measured in separate runs; differences of a few percent are within run-to-run variation._

<!-- generated from batch_darwin-arm64_20261207T181839Z.csv, batch_darwin-arm64_20261208T100113Z.csv, phases_darwin-arm64_20261207T181734Z.csv, phases_darwin-arm64_20261208T100012Z.csv -->
