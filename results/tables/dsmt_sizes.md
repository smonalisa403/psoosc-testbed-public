**Pseudonym-management sizes vs registered pseudonyms N**

| N | Proof, full (B) | Proof, compressed (B): mean (min–max) | Ledger on disk (MB) | Ledger per pseudonym (B) | RTA index on disk (MB) | DSMT nodes in memory (MB) |
|---|---:|---:|---:|---:|---:|---:|
| 10^3 | 1029 | 329 (265–329) | 0.43 | 434 | 0.51 | 0.06 |
| 10^4 | 1029 | 446 (393–457) | 3.99 | 399 | 2.69 | 0.64 |
| 10^5 | 1029 | 551 (425–553) | 39.94 | 399 | 24.72 | 6.40 |
| 10^6 | 1029 | 648 (489–649) | 400.83 | 401 | 243.47 | 64.00 |

_Compressed proof: 1 B depth + 4 B index + 4 B bitmap + non-empty siblings; mean over 1000 random leaves._
_Disk sizes after a WAL checkpoint; 1 MB = 10^6 B. The RTA index (RID, pseudonyms, leaves, revoked flag) is private and kept in a separate file. N pseudonyms belong to N − 200 vehicles (100 have 3 pseudonyms)._

<!-- generated from dsmt_sizes_darwin-arm64_20261209T091627Z_N1000.csv, dsmt_sizes_darwin-arm64_20261209T091735Z_N10000.csv, dsmt_sizes_darwin-arm64_20261209T092049Z_N100000.csv, dsmt_sizes_darwin-arm64_20261209T101008Z_N1000000.csv -->

**Block sizes (header 112 B + hash 32 B + transactions)**

| Block | Size (B) |
|---|---:|
| Register (1 pseudonym) | 241 |
| Revoke (1 leaf) | 171 |
| Revoke (3 leaves) | 219 |
| RSU registration (RG4) | 235 |

<!-- generated from dsmt_sizes_darwin-arm64_20261209T091627Z_N1000.csv, dsmt_sizes_darwin-arm64_20261209T091735Z_N10000.csv, dsmt_sizes_darwin-arm64_20261209T092049Z_N100000.csv, dsmt_sizes_darwin-arm64_20261209T101008Z_N1000000.csv -->
