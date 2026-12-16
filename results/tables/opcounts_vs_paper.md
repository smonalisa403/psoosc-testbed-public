**Operation counts: paper Table V vs this implementation**

| Phase | Mode | Paper (Table V) | Measured counts | Differences | Extra ops (not in Table V) |
|---|---:|---:|---:|---:|---:|
| OffSign | faithful | 3Esmc + 2Eepac + 1Ehc | 3Esmc + 2Eepac + 1Ehc | none | 1 point_add_inf, 2 compress |
| OffSign | optimized | 3Esmc + 2Eepac + 1Ehc | 2Esmc + 1Ehc | Esmc: 2 vs 3; Eepac: 0 vs 2 | 1 compress |
| OnSign | faithful | 2Ehc + 1Einvc | 2Ehc + 1Einvc | none | 3 compress, 1 mul_mod, 1 add_mod, 1 xor |
| OnSign | optimized | 2Ehc + 1Einvc | 1Ehc + 1Einvc | Ehc: 1 vs 2 | 1 mul_mod, 1 add_mod, 1 xor |
| UnSign n=1 | faithful | 3Esmc + 1Eepac + 2Ehc + 2Einvc | 4Esmc + 3Eepac + 2Ehc + 2Einvc | Esmc: 4 vs 3; Eepac: 3 vs 1 | 2 point_add_inf, 1 point_eq, 3 compress, 1 mul_mod, 3 add_mod, 1 xor |
| UnSign n=5 | faithful | 11Esmc + 9Eepac + 10Ehc + 10Einvc | 12Esmc + 15Eepac + 10Ehc + 6Einvc | Esmc: 12 vs 11; Eepac: 15 vs 9; Einvc: 6 vs 10 | 6 point_add_inf, 1 point_eq, 15 compress, 5 mul_mod, 11 add_mod, 5 xor |
| UnSign n=10 | faithful | 21Esmc + 19Eepac + 20Ehc + 20Einvc | 22Esmc + 30Eepac + 20Ehc + 11Einvc | Esmc: 22 vs 21; Eepac: 30 vs 19; Einvc: 11 vs 20 | 11 point_add_inf, 1 point_eq, 30 compress, 10 mul_mod, 21 add_mod, 10 xor |
| UnSign n=20 | faithful | 41Esmc + 39Eepac + 40Ehc + 40Einvc | 42Esmc + 60Eepac + 40Ehc + 21Einvc | Esmc: 42 vs 41; Eepac: 60 vs 39; Einvc: 21 vs 40 | 21 point_add_inf, 1 point_eq, 60 compress, 20 mul_mod, 41 add_mod, 20 xor |
| UnSign n=50 | faithful | 101Esmc + 99Eepac + 100Ehc + 100Einvc | 102Esmc + 150Eepac + 100Ehc + 51Einvc | Esmc: 102 vs 101; Eepac: 150 vs 99; Einvc: 51 vs 100 | 51 point_add_inf, 1 point_eq, 150 compress, 50 mul_mod, 101 add_mod, 50 xor |
| UnSign n=100 | faithful | 201Esmc + 199Eepac + 200Ehc + 200Einvc | 202Esmc + 300Eepac + 200Ehc + 101Einvc | Esmc: 202 vs 201; Eepac: 300 vs 199; Einvc: 101 vs 200 | 101 point_add_inf, 1 point_eq, 300 compress, 100 mul_mod, 201 add_mod, 100 xor |
| UnSign n=200 | faithful | 401Esmc + 399Eepac + 400Ehc + 400Einvc | 402Esmc + 600Eepac + 400Ehc + 201Einvc | Esmc: 402 vs 401; Eepac: 600 vs 399; Einvc: 201 vs 400 | 201 point_add_inf, 1 point_eq, 600 compress, 200 mul_mod, 401 add_mod, 200 xor |
| UnSign n=500 | faithful | 1001Esmc + 999Eepac + 1000Ehc + 1000Einvc | 1002Esmc + 1500Eepac + 1000Ehc + 501Einvc | Esmc: 1002 vs 1001; Eepac: 1500 vs 999; Einvc: 501 vs 1000 | 501 point_add_inf, 1 point_eq, 1500 compress, 500 mul_mod, 1001 add_mod, 500 xor |

_Esmc = k·P (fixed or variable base), Eepac = point addition of two finite points, Ehc = H1..H6, Einvc = inversion mod q._
_Un-SignCryption counts are for one call on a valid batch of n ciphertexts._

<!-- generated from batch_darwin-arm64_20261207T181839Z.csv, batch_darwin-arm64_20261208T100113Z.csv -->
