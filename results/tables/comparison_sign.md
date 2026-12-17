**Signcryption cost on the vehicle: Table V counts priced with Pi primitives, and PS-OOSC measured**

| Scheme | Offline (Table V) | Online (Table V) | Offline (ms) | Online (ms) | Total (ms) |
|---|---:|---:|---:|---:|---:|
| Shao et al. [14] | NA | 2Ehc + 1Esmc + 1Eexc + 1Ebpc | NA | 90.0338 | 90.0338 |
| Wang et al. [15] | NA | 2Ehc + 3Esmc + 1Emmc | NA | 25.8725 | 25.8725 |
| Chen et al. [16] | NA | 2Ehc + 3Esmc + 1Emmc | NA | 25.8725 | 25.8725 |
| Hou et al. [24] | 1Ehc + 1Eepac + 4Esmc + 1Eexc + 2Einvc + 1Ebpc | 3Ehc + 2Esmc + 2Emmc | 115.9613 | 17.2939 | 133.2552 |
| Yang et al. [25] | 2Ehc + 2Eepac + 4Esmc | 3Ehc + 1Einvc + 3Emmc | 34.6123 | 0.1137 | 34.7260 |
| Wang et al. [26] | 3Ehc + 2Esmc + 1Einvc + 1Ebpc | 1Ehc + 1Emmc | 71.6402 | 0.0296 | 71.6698 |
| Yang et al. [27] | 3Ehc + 2Eepac + 5Esmc + 1Einvc | 2Ehc + 1Einvc + 1Emmc | 43.2637 | 0.0728 | 43.3365 |
| PS-OOSC (Table V counts) | 1Ehc + 2Eepac + 3Esmc | 2Ehc + 1Einvc | 25.9858 | 0.0616 | 26.0473 |
| PS-OOSC measured, faithful | measured on the Pi |  | 20.3883 | 2.6135 | 23.0018 |
| PS-OOSC measured, optimized | measured on the Pi |  | 10.9667 | 0.1443 | 11.1110 |

_Priced rows: Σ count × median Pi price (comparison prices table). Measured rows: median of the whole Off-/On-SignCryption call on the Pi (phases table), which also contains work Table V does not count (point compression, encoding, mod-q additions, XOR)._

<!-- generated from primitives_linux-armv7l-armhf32_20261212T093015Z.csv, baseline_prims_linux-armv7l-armhf32_20261212T175526Z.csv, phases_linux-armv7l-armhf32_20261212T094336Z.csv -->
