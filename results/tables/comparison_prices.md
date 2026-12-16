**Unit prices of the Table V operation classes (median of 5 × 1000 calls)**

| Operation class | Measured as | Pi (ms) | Mac (ms) | Paper Table IV (ms) |
|---|---:|---:|---:|---:|
| Ehc hash | H1 | 0.0183 | 0.00046 | 0.0023 |
| Eepac point addition | point_add | 0.0714 | 0.0021 | 0.0288 |
| Esmc scalar multiplication | mul | 8.6082 | 0.1700 | 1.0360 |
| Eexc modular exponentiation | modexp_3072_e256 | 27.0450 | 0.4688 | 4.3300 |
| Einvc inversion mod q | inv | 0.0249 | 0.0014 | 2.2260 |
| Emmc multiplication mod q | mul_mod | 0.0113 | 0.00047 | 3.8500 |
| Ebpc bilinear pairing | pairing | 54.3440 | 0.8996 | 5.8110 |

_Pi: vehicle (Raspberry Pi 4, 32-bit armhf Python, fixed 600 MHz); Mac: RSU (Apple M2)._
_mul = P-256 k·Q for an arbitrary point; pairing = optimal ate on BLS12-381 (arkworks); modexp_3072_e256 = GMP powmod, 3072-bit modulus, 256-bit exponent (DEVIATIONS.md, M6)._
_Paper Table IV: Intel Core i7-10700, as printed; not used for any result here._

<!-- generated from primitives_linux-armv7l-armhf32_20261212T093015Z.csv, baseline_prims_linux-armv7l-armhf32_20261212T175526Z.csv, primitives_darwin-arm64_20261207T181722Z.csv, primitives_darwin-arm64_20261208T064046Z.csv, primitives_darwin-arm64_20261208T084237Z.csv, baseline_prims_darwin-arm64_20261212T172333Z.csv -->
