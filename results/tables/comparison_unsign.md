**Un-SignCryption of n ciphertexts on the RSU: Table V counts priced with Mac primitives**

| Scheme | Table V (n ciphertexts) | n = 1 (ms) | n = 10 (ms) | n = 50 (ms) | n = 100 (ms) | n = 200 (ms) | n = 500 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Shao et al. [14] | 2nEhc + (n − 1)Eepac + (2n − 2)Emmc + (n + 1)Ebpc | 1.8002 | 9.9329 | 46.0784 | 91.2603 | 181.6239 | 452.7150 |
| Wang et al. [15] | 2nEhc + 2nEepac + 2nEsmc | 0.3453 | 3.4525 | 17.2626 | 34.5252 | 69.0504 | 172.6260 |
| Chen et al. [16] | 3nEhc + 3nEepac + (3n + 2)Esmc + 2nEmmc | 0.8589 | 5.5283 | 26.2814 | 52.2227 | 104.1053 | 259.7532 |
| Hou et al. [24] | 3nEhc + 4nEsmc + nEexc + 5nEbpc | 5.6486 | 56.4856 | 282.4282 | 564.8564 | 1129.7129 | 2824.2823 |
| Yang et al. [25] | 4nEhc + (n − 1)Eepac + 7nEsmc + nEinvc | 1.1935 | 11.9542 | 59.7794 | 119.5609 | 239.1239 | 597.8129 |
| Wang et al. [26] | 2nEhc + 3nEsmc + (n + 1)Ebpc | 2.3103 | 15.0065 | 71.4341 | 141.9686 | 283.0375 | 706.2444 |
| Yang et al. [27] | 3nEhc + 2nEepac + (4n + 1)Esmc + 2nEinvc + nEmmc | 0.8591 | 7.0602 | 34.6210 | 69.0720 | 137.9739 | 344.6796 |
| PS-OOSC (Table V counts) | 2nEhc + (2n − 1)Eepac + (2n + 1)Esmc + 2nEinvc | 0.5159 | 3.6479 | 17.5680 | 34.9681 | 69.7683 | 174.1689 |
| PS-OOSC measured, batch US1–US3 | measured on the Mac | 0.6293 | 4.4055 | 21.2627 | 42.4895 | 84.5153 | 211.1420 |

_Measured row: median of one batch Un-SignCryption call (US1–US3, ledger look-ups, faithful mode) from the batch benchmark; — where that n was not measured._

<!-- generated from primitives_darwin-arm64_20261207T181722Z.csv, primitives_darwin-arm64_20261208T064046Z.csv, primitives_darwin-arm64_20261208T084237Z.csv, baseline_prims_darwin-arm64_20261212T172333Z.csv, batch_darwin-arm64_20261208T100113Z.csv -->
