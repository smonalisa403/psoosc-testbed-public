**Fuzzy-extractor stages of the msk protection (code-offset construction)**

| Stage | Input | Code | (n, k, t) | Always corrected | Helper data (B) | Output (B) | Readings enrol / recover | Entropy loss n − k (bits) | Remaining key entropy (bits) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Biometric: (T_TA, τ_TA) = FGen(b) | template b (256 bits) | BCH(511, 295) over GF(2^9), shortened | (256, 40, 26) | any ≤ 26 bit errors (10.2 %) | τ_TA = 48 | T_TA = 32 | 1 / 1 | 216 | ≤ 40 |
| PUF: (A_TA, B_TA) = FGen(R_TA) | PUF response R_TA (1533 bits) | Rep(3) ∘ BCH(511, 421) over GF(2^9) | (1533, 421, 10 triples) | any ≤ 21 bit errors, or ≤ 10 wrong triples | B_TA = 208 | A_TA = 32 | 11 / 1 | 1112 | ≤ 421 |

_Helper data = code-offset sketch (⌈n/8⌉ B) ‖ extractor seed (16 B). Output = SHAKE-256(seed ‖ w), 32 B._
_PUF stage: each outer BCH bit is repeated 3 times and decoded by majority; the outer code corrects any 10 wrong triples. Typical tolerance: see the success-rate table._
_Readings: the PUF enrolment reference is the bitwise majority of 11 evaluations; the biometric is enrolled from the reference feature vector. RG2 uses one reading each._
_Remaining key entropy: H∞(w) − (n − k) ≤ k bits for an n-bit input; the 32 B output carries at most 256 bits._
_Biometric templates have limited entropy (≤ 40 bits left after the sketch here). The key strength of A_TA comes from the PUF stage (≤ 421 bits, capped at 256 by the 32 B output); H1(A_TA ‖ B_TA ‖ T_TA ‖ P_pub) takes both A_TA and T_TA._
_Emulation defaults: d = 128, σ = 0.1, p_noise = 0.03._

<!-- generated from msk_params_darwin-arm64_20261208T084249Z.csv -->

**RTA storage after Setup: (P_pub, τ_TA, B_TA, ch_TA, D_TA); s and T_TA deleted**

| Stored by the RTA after Setup | Size (B) |
|---|---:|
| P_pub (SEC1 compressed) | 33 |
| τ_TA | 48 |
| B_TA | 208 |
| ch_TA = H2(s ‖ D_TA) | 32 |
| D_TA = H1(…) ⊕ s | 32 |
| Total | 353 |

<!-- generated from msk_params_darwin-arm64_20261208T084249Z.csv -->
