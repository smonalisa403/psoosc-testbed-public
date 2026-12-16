**Cost model (Σ count × median primitive time) vs measured phase time**

| Phase | Mode | Operation counts | Model (ms) | Measured median (ms) | Gap |
|---|---:|---:|---:|---:|---:|
| Setup | faithful | 1 mul_G, 1 compress, 1 H1, 1 H2, 1 xor, 6 cat_field, 1 msk_enroll | 0.2401 | 0.2462 | 2.5% |
| RG1 | faithful | 1 mul_G, 1 mul, 1 H3, 1 xor | 0.2235 | 0.2251 | 0.7% |
| RG2 | faithful | 1 mul_G, 1 mul, 5 compress, 1 mul_mod, 1 add_mod, 1 H1, 1 H2, 1 H3, 1 H4, 2 xor, 9 cat_field, 1 msk_reproduce | 0.5552 | 0.5882 | 5.6% |
| RG3 | faithful | 1 mul_G, 1 mul, 1 point_add, 1 point_add_inf, 1 point_eq, 2 compress, 1 H4, 3 cat_field | 0.2447 | 0.2469 | 0.9% |
| RG4_req | faithful | 1 mul_G | 0.0360 | 0.0376 | 4.2% |
| RG4_RTA | faithful | 1 mul_G, 3 compress, 1 mul_mod, 1 add_mod, 1 H1, 1 H2, 1 H4, 1 xor, 9 cat_field, 1 msk_reproduce | 0.3355 | 0.3366 | 0.3% |
| RG4_check | faithful | 1 mul_G, 1 mul, 1 point_add, 1 point_add_inf, 1 point_eq, 2 compress, 1 H4, 3 cat_field | 0.2447 | 0.2450 | 0.1% |
| OffSign | faithful | 1 mul_G, 2 mul, 2 point_add, 1 point_add_inf, 2 compress, 1 H4, 3 cat_field | 0.4162 | 0.4155 | -0.2% |
| OnSign | faithful | 3 compress, 1 inv, 1 mul_mod, 1 add_mod, 1 H5, 1 H6, 1 xor, 6 cat_field, 1 ct_new | 0.0703 | 0.0722 | 2.7% |
| UnSign_single | faithful | 1 mul_G, 3 mul, 3 point_add, 2 point_add_inf, 1 point_eq, 3 compress, 2 inv, 1 mul_mod, 3 add_mod, 1 H5, 1 H6, 1 xor, 6 cat_field | 0.6288 | 0.6313 | 0.4% |
| UnSign_single_cold | faithful | 1 mul_G, 3 mul, 3 point_add, 2 point_add_inf, 1 point_eq, 5 compress, 2 decompress, 2 inv, 1 mul_mod, 3 add_mod, 1 H4, 1 H5, 1 H6, 1 xor, 9 cat_field | 0.8773 | 0.9332 | 6.0% |
| Verify_indiv | faithful | 1 mul_G, 3 mul, 3 point_add, 2 point_add_inf, 1 point_eq, 3 compress, 2 inv, 1 add_mod, 1 H5, 1 H6, 1 xor, 6 cat_field | 0.6281 | 0.6318 | 0.6% |
| Trace | faithful | 1 mul, 1 compress, 1 decompress, 1 H1, 1 H2, 1 H3, 2 xor, 6 cat_field, 1 msk_reproduce | 0.5600 | 0.5980 | 6.4% |
| Setup | optimized | 1 mul_G, 1 compress, 1 H1, 1 H2, 1 xor, 6 cat_field, 1 msk_enroll | 0.2401 | 0.2438 | 1.5% |
| RG1 | optimized | 1 mul_G, 1 mul, 1 H3, 1 xor | 0.2235 | 0.2256 | 1.0% |
| RG2 | optimized | 1 mul_G, 1 mul, 5 compress, 1 mul_mod, 1 add_mod, 1 H1, 1 H2, 1 H3, 1 H4, 2 xor, 9 cat_field, 1 msk_reproduce | 0.5552 | 0.5828 | 4.7% |
| RG3 | optimized | 1 mul_G, 1 mul, 1 point_add, 1 point_add_inf, 1 point_eq, 4 compress, 1 H4, 6 cat_field | 0.2773 | 0.2806 | 1.2% |
| RG4_req | optimized | 1 mul_G | 0.0360 | 0.0387 | 6.8% |
| RG4_RTA | optimized | 1 mul_G, 3 compress, 1 mul_mod, 1 add_mod, 1 H1, 1 H2, 1 H4, 1 xor, 9 cat_field, 1 msk_reproduce | 0.3355 | 0.3157 | -6.3% |
| RG4_check | optimized | 1 mul_G, 1 mul, 1 point_add, 1 point_add_inf, 1 point_eq, 2 compress, 1 inv, 1 add_mod, 1 H4, 3 cat_field | 0.2462 | 0.2505 | 1.7% |
| OffSign | optimized | 1 mul_G, 1 mul, 1 compress, 1 H5_enc | 0.2229 | 0.2241 | 0.6% |
| OnSign | optimized | 1 inv, 1 mul_mod, 1 add_mod, 1 H6, 1 xor, 3 cat_field, 1 ct_new | 0.0046 | 0.0051 | 10.8% |
| UnSign_single | optimized | 1 mul_G, 3 mul, 3 point_add, 2 point_add_inf, 1 point_eq, 3 compress, 1 inv, 1 mul_mod, 2 add_mod, 1 H5, 1 H6, 1 xor, 6 cat_field | 0.6273 | 0.6310 | 0.6% |
| UnSign_single_cold | optimized | 1 mul_G, 3 mul, 3 point_add, 2 point_add_inf, 1 point_eq, 5 compress, 2 decompress, 1 inv, 1 mul_mod, 2 add_mod, 1 H4, 1 H5, 1 H6, 1 xor, 9 cat_field | 0.8759 | 0.9316 | 6.0% |
| Verify_indiv | optimized | 1 mul_G, 3 mul, 3 point_add, 2 point_add_inf, 1 point_eq, 3 compress, 1 inv, 1 H5, 1 H6, 1 xor, 6 cat_field | 0.6266 | 0.6300 | 0.5% |
| Trace | optimized | 1 mul, 1 compress, 1 decompress, 1 H1, 1 H2, 1 H3, 2 xor, 6 cat_field, 1 msk_reproduce | 0.5600 | 0.5939 | 5.7% |
| UnSign_batch n=1 | faithful | 1 mul_G, 3 mul, 3 point_add, 2 point_add_inf, 1 point_eq, 3 compress, 2 inv, 1 mul_mod, 3 add_mod, 1 H5, 1 H6, 1 xor, 6 cat_field | 0.6288 | 0.6293 | 0.1% |
| UnSign_individual n=1 | faithful | 1 mul_G, 3 mul, 3 point_add, 2 point_add_inf, 1 point_eq, 3 compress, 2 inv, 1 add_mod, 1 H5, 1 H6, 1 xor, 6 cat_field | 0.6281 | 0.6281 | -0.0% |
| UnSign_batch n=5 | faithful | 1 mul_G, 11 mul, 15 point_add, 6 point_add_inf, 1 point_eq, 15 compress, 6 inv, 5 mul_mod, 11 add_mod, 5 H5, 5 H6, 5 xor, 30 cat_field | 2.3025 | 2.3178 | 0.7% |
| UnSign_individual n=5 | faithful | 5 mul_G, 15 mul, 15 point_add, 10 point_add_inf, 5 point_eq, 15 compress, 6 inv, 1 add_mod, 5 H5, 5 H6, 5 xor, 30 cat_field | 3.1347 | 3.1478 | 0.4% |
| UnSign_batch n=10 | faithful | 1 mul_G, 21 mul, 30 point_add, 11 point_add_inf, 1 point_eq, 30 compress, 11 inv, 10 mul_mod, 21 add_mod, 10 H5, 10 H6, 10 xor, 60 cat_field | 4.3945 | 4.4055 | 0.2% |
| UnSign_individual n=10 | faithful | 10 mul_G, 30 mul, 30 point_add, 20 point_add_inf, 10 point_eq, 30 compress, 11 inv, 1 add_mod, 10 H5, 10 H6, 10 xor, 60 cat_field | 6.2679 | 6.2615 | -0.1% |
| UnSign_batch n=20 | faithful | 1 mul_G, 41 mul, 60 point_add, 21 point_add_inf, 1 point_eq, 60 compress, 21 inv, 20 mul_mod, 41 add_mod, 20 H5, 20 H6, 20 xor, 120 cat_field | 8.5787 | 8.6383 | 0.7% |
| UnSign_individual n=20 | faithful | 20 mul_G, 60 mul, 60 point_add, 40 point_add_inf, 20 point_eq, 60 compress, 21 inv, 1 add_mod, 20 H5, 20 H6, 20 xor, 120 cat_field | 12.5344 | 12.5934 | 0.5% |
| UnSign_batch n=50 | faithful | 1 mul_G, 101 mul, 150 point_add, 51 point_add_inf, 1 point_eq, 150 compress, 51 inv, 50 mul_mod, 101 add_mod, 50 H5, 50 H6, 50 xor, 300 cat_field | 21.1311 | 21.2627 | 0.6% |
| UnSign_individual n=50 | faithful | 50 mul_G, 150 mul, 150 point_add, 100 point_add_inf, 50 point_eq, 150 compress, 51 inv, 1 add_mod, 50 H5, 50 H6, 50 xor, 300 cat_field | 31.3338 | 31.4209 | 0.3% |
| UnSign_batch n=100 | faithful | 1 mul_G, 201 mul, 300 point_add, 101 point_add_inf, 1 point_eq, 300 compress, 101 inv, 100 mul_mod, 201 add_mod, 100 H5, 100 H6, 100 xor, 600 cat_field | 42.0519 | 42.4895 | 1.0% |
| UnSign_individual n=100 | faithful | 100 mul_G, 300 mul, 300 point_add, 200 point_add_inf, 100 point_eq, 300 compress, 101 inv, 1 add_mod, 100 H5, 100 H6, 100 xor, 600 cat_field | 62.6661 | 62.9007 | 0.4% |
| UnSign_batch n=200 | faithful | 1 mul_G, 401 mul, 600 point_add, 201 point_add_inf, 1 point_eq, 600 compress, 201 inv, 200 mul_mod, 401 add_mod, 200 H5, 200 H6, 200 xor, 1200 cat_field | 83.8934 | 84.5153 | 0.7% |
| UnSign_individual n=200 | faithful | 200 mul_G, 600 mul, 600 point_add, 400 point_add_inf, 200 point_eq, 600 compress, 201 inv, 1 add_mod, 200 H5, 200 H6, 200 xor, 1200 cat_field | 125.3307 | 125.7540 | 0.3% |
| UnSign_batch n=500 | faithful | 1 mul_G, 1001 mul, 1500 point_add, 501 point_add_inf, 1 point_eq, 1500 compress, 501 inv, 500 mul_mod, 1001 add_mod, 500 H5, 500 H6, 500 xor, 3000 cat_field | 209.4179 | 211.1420 | 0.8% |
| UnSign_individual n=500 | faithful | 500 mul_G, 1500 mul, 1500 point_add, 1000 point_add_inf, 500 point_eq, 1500 compress, 501 inv, 1 add_mod, 500 H5, 500 H6, 500 xor, 3000 cat_field | 313.3245 | 318.2170 | 1.5% |

_Gap = (measured − model) / measured: Python call overhead, object creation other than γ, ledger look-ups and pre-checks are not in the model._
_Byte handling is modelled: xor, cat (per field = 6-field median / 6), γ creation._
_Setup, RG2, RG4_RTA and Trace include the emulated msk source (biometric, fuzzy extractors, PUF)._

<!-- generated from primitives_darwin-arm64_20261207T181722Z.csv, primitives_darwin-arm64_20261208T064046Z.csv, primitives_darwin-arm64_20261208T084237Z.csv, phases_darwin-arm64_20261207T181734Z.csv, phases_darwin-arm64_20261208T064025Z.csv, phases_darwin-arm64_20261208T084205Z.csv, phases_darwin-arm64_20261208T100012Z.csv, batch_darwin-arm64_20261207T181839Z.csv, batch_darwin-arm64_20261208T100113Z.csv -->
