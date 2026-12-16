**Primitive operations on the vehicle (Raspberry Pi 4) and the RSU/RTA (MacBook Air M2), ms**

| Operation | Class | Pi median | Pi p95 | Mac median | Mac p95 |
|---|---:|---:|---:|---:|---:|
| k·P, fixed base | Esmc | 1.5875 | 1.6510 | 0.0360 | 0.0428 |
| k·Q, arbitrary point | Esmc | 8.6082 | 8.7556 | 0.1700 | 0.1931 |
| Point addition | Eepac | 0.0714 | 0.0741 | 0.0021 | 0.0023 |
| Point compression |  | 0.6037 | 0.6415 | 0.0161 | 0.0164 |
| Point decompression + check |  | 2.9774 | 3.0939 | 0.1074 | 0.1208 |
| Multiplication mod q | Emmc | 0.0113 | 0.0115 | 0.00047 | 0.00051 |
| Addition mod q |  | 0.0019 | 0.0020 | 0.00011 | 0.00012 |
| Inversion mod q | Einvc | 0.0249 | 0.0259 | 0.0014 | 0.0018 |
| H1 (SHA-256) | Ehc | 0.0183 | 0.0192 | 0.00046 | 0.00050 |
| H2 (SHA-256) | Ehc | 0.0171 | 0.0176 | 0.00046 | 0.00050 |
| H3 (SHAKE-256 on a point) | Ehc | 0.6357 | 0.6717 | 0.0169 | 0.0172 |
| H4 (SHA-512 mod q) | Ehc | 0.0371 | 0.0385 | 0.0011 | 0.0012 |
| H5 (SHAKE-256 on a point) | Ehc | 0.6369 | 0.6785 | 0.0170 | 0.0178 |
| H6 (SHA-512 mod q) | Ehc | 0.0407 | 0.0424 | 0.0012 | 0.0013 |
| Encode γ |  | 0.6132 | 0.6409 | 0.0165 | 0.0171 |
| Decode γ |  | 3.0405 | 3.1625 | 0.1092 | 0.1232 |
| Protect msk (bio + PUF, Setup) |  | 6.5672 | 7.5341 | 0.2060 | 0.2157 |
| Recover msk (bio + PUF, RG2) |  | 7.1831 | 9.0308 | 0.2727 | 0.3334 |
| Bilinear pairing, BLS12-381 | Ebpc | 54.3440 | 54.9141 | 0.8996 | 0.9426 |
| Mod. exponentiation, 3072-bit, 256-bit exp. | Eexc | 27.0450 | 27.3886 | 0.4688 | 0.5028 |
| Mod. exponentiation, 1024-bit, 256-bit exp.* |  | 3.3219 | 3.3790 | 0.0613 | 0.0724 |
| Mod. exponentiation, 2048-bit, 256-bit exp.* |  | 12.9953 | 13.1576 | 0.2139 | 0.2340 |
| Mod. exponentiation, 1024-bit, full exp.* |  | 12.6236 | 12.7652 | 0.2334 | 0.2553 |
| k·P in G1 of BLS12-381* |  | 10.5099 | 11.1444 | 0.1415 | 0.1558 |

_100 warm-up + 5 × 1000 timed calls each, fresh random inputs; P-256 for the scheme, |m| = 100 B. Pi: 32-bit armhf CPython 3.11 at a fixed 600 MHz; Mac: CPython 3.13._
_Class: the Table V operation class the row prices (comparison tables). * reference only._

<!-- generated from primitives_linux-armv7l-armhf32_20261212T093015Z.csv, baseline_prims_linux-armv7l-armhf32_20261212T175526Z.csv, primitives_darwin-arm64_20261207T181722Z.csv, primitives_darwin-arm64_20261208T064046Z.csv, primitives_darwin-arm64_20261208T084237Z.csv, baseline_prims_darwin-arm64_20261212T172333Z.csv -->
