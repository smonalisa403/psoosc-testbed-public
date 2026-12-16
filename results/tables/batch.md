**Un-SignCryption of n ciphertexts: batch (US3) vs individual verification (RSU faithful mode)**

| n | Batch median (ms) | Batch p95 (ms) | Batch per γ (ms) | Individual median (ms) | Individual p95 (ms) | Individual per γ (ms) | Speed-up | Runs×iters |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.6293 | 0.6611 | 0.6293 | 0.6281 | 0.6448 | 0.6281 | 1.00× | 5×1000 |
| 5 | 2.3178 | 2.3596 | 0.4636 | 3.1478 | 3.1883 | 0.6296 | 1.36× | 5×200 |
| 10 | 4.4055 | 4.4509 | 0.4406 | 6.2615 | 6.3050 | 0.6261 | 1.42× | 5×100 |
| 20 | 8.6383 | 8.7250 | 0.4319 | 12.5934 | 12.7152 | 0.6297 | 1.46× | 5×50 |
| 50 | 21.2627 | 21.4277 | 0.4253 | 31.4209 | 31.5388 | 0.6284 | 1.48× | 5×20 |
| 100 | 42.4895 | 46.3312 | 0.4249 | 62.9007 | 63.1524 | 0.6290 | 1.48× | 5×20 |
| 200 | 84.5153 | 85.1269 | 0.4226 | 125.7540 | 143.8541 | 0.6288 | 1.49× | 5×20 |
| 500 | 211.1420 | 212.3079 | 0.4223 | 318.2170 | 333.9041 | 0.6364 | 1.51× | 5×20 |

_Iterations per n: 5 runs × max(20, ceil(1000/n)) batches (see DEVIATIONS.md)._
_RSU read path: ledger (ledger = M4 SQLite ledger with proof-checked cache)._

<!-- generated from batch_darwin-arm64_20261208T100113Z.csv -->
