**Primitive operations (P-256, |m| = 100 B)**

| Operation | Median (ms) | p95 (ms) | Mean (ms) | Std (ms) | Samples |
|---|---:|---:|---:|---:|---:|
| k·P, fixed base P (Esmc) | 0.0360 | 0.0428 | 0.0369 | 0.0067 | 5000 |
| k·Q, arbitrary point (Esmc) | 0.1700 | 0.1931 | 0.1755 | 0.0228 | 5000 |
| Point addition (Eepac) | 0.0021 | 0.0023 | 0.0022 | 0.00061 | 5000 |
| Point addition with ∞ (accumulator start) | 0.0021 | 0.0022 | 0.0022 | 0.00079 | 5000 |
| Point comparison | 0.00071 | 0.00079 | 0.00073 | 0.00029 | 5000 |
| Point compression (SEC1) | 0.0161 | 0.0164 | 0.0163 | 0.0016 | 5000 |
| Point decompression + curve check | 0.1074 | 0.1208 | 0.1099 | 0.0131 | 5000 |
| Multiplication mod q | 0.00047 | 0.00051 | 0.00048 | 0.000029 | 5000 |
| Addition mod q | 0.00011 | 0.00012 | 0.00011 | 0.000015 | 5000 |
| Inversion mod q (Einvc) | 0.0014 | 0.0018 | 0.0014 | 0.00028 | 5000 |
| H1 SHA-256 [137 B in] | 0.00046 | 0.00050 | 0.00048 | 0.000084 | 5000 |
| H2 SHA-256 [68 B in] | 0.00046 | 0.00050 | 0.00046 | 0.00034 | 5000 |
| H3 SHAKE-256 on a point [33 B in] | 0.0169 | 0.0172 | 0.0171 | 0.0017 | 5000 |
| H4 SHA-512 mod q [88 B in] | 0.0011 | 0.0012 | 0.0011 | 0.00065 | 5000 |
| H5 SHAKE-256 on a point [33 B in] | 0.0170 | 0.0178 | 0.0174 | 0.0024 | 5000 |
| H6 SHA-512 mod q [235 B in] | 0.0012 | 0.0013 | 0.0015 | 0.0117 | 5000 |
| Encode γ | 0.0165 | 0.0171 | 0.0169 | 0.0021 | 5000 |
| Decode γ | 0.1092 | 0.1232 | 0.1109 | 0.0064 | 5000 |
| H5 on a compressed point (D6b) [33 B in] | 0.00067 | 0.00071 | 0.00067 | 0.000078 | 5000 |
| XOR of \|m\| bytes | 0.00052 | 0.00053 | 0.00052 | 0.000023 | 5000 |
| 6-field concatenation ‖ (H6 input) | 0.00071 | 0.00073 | 0.00071 | 0.000041 | 5000 |
| Create γ object | 0.00058 | 0.00060 | 0.00058 | 0.000072 | 5000 |
| msk source enroll (template, FGen, PUF, FGen) | 0.1857 | 0.2076 | 0.1895 | 0.0108 | 5000 |
| msk source reproduce (template, FRep, PUF, FRep) | 0.2469 | 0.3090 | 0.2489 | 0.0351 | 5000 |
| Protect msk, Setup d) (incl. enroll) | 0.2060 | 0.2157 | 0.2075 | 0.0057 | 5000 |
| Recover msk, RG2 (incl. reproduce) | 0.2727 | 0.3334 | 0.2745 | 0.0345 | 5000 |

_msk rows use the emulated cancelable biometric, BCH fuzzy extractors and noisy PUF (M3); stage breakdown in the msk timing table._

<!-- generated from primitives_darwin-arm64_20261207T181722Z.csv, primitives_darwin-arm64_20261208T064046Z.csv, primitives_darwin-arm64_20261208T084237Z.csv -->
