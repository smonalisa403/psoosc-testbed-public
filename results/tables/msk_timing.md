**Physical protection of the msk: stage timings (emulated biometric, PUF, BCH fuzzy extractor)**

| Step | Stage | Median (ms) | p95 (ms) | Samples |
|---|---:|---:|---:|---:|
| Setup d) | Projection matrix W from token seed (one-time) | 0.1555 | 0.1759 | 5000 |
| Setup d) | Template b = sign(W·f) | 0.0083 | 0.0259 | 5000 |
| Setup d) | (T_TA, τ_TA) = FGen(b) | 0.0049 | 0.0055 | 5000 |
| Setup d) | R_TA = PUF(T_TA), majority of 11 | 0.1258 | 0.1342 | 5000 |
| Setup d) | (A_TA, B_TA) = FGen(R_TA) | 0.0305 | 0.0390 | 5000 |
| Setup d) | D_TA = H1(…) ⊕ s, ch_TA = H2(s ‖ D_TA) | 0.0195 | 0.0277 | 5000 |
| Setup d) | Total (protect_msk) | 0.2018 | 0.2288 | 5000 |
| RG2 | Emulated sensor reading f′ = f + noise | 0.0015 | 0.0020 | 5000 |
| RG2 | Template b′ = sign(W·f′) | 0.0075 | 0.0114 | 5000 |
| RG2 | T_TA = FRep(b′, τ_TA), default noise | 0.1481 | 0.2061 | 5000 |
| RG2 | T_TA = FRep(b′, τ_TA), t = 26 errors | 0.2999 | 0.3320 | 5000 |
| RG2 | R′_TA = PUF(T_TA) | 0.0103 | 0.0111 | 5000 |
| RG2 | A_TA = FRep(R′_TA, B_TA), default noise | 0.0621 | 0.0830 | 5000 |
| RG2 | A_TA = FRep(R′_TA, B_TA), 10 wrong triples | 0.1201 | 0.1356 | 5000 |
| RG2 | s′ = H1(…) ⊕ D_TA, check ch_TA | 0.0190 | 0.0272 | 5000 |
| RG2 | Total (recover_msk) | 0.2702 | 0.3357 | 5000 |

_Emulated components (README: Emulated physical-security components): PUF and sensor times are software-emulation times, not hardware times._
_The protect total excludes the one-time W generation (done when the token is issued); the recover total includes the emulated sensor reading._
_Fuzzy extractors (code-offset): biometric stage BCH(511, 295) shortened to (256, 40), t = 26; PUF stage Rep(3) ∘ BCH(511, 421), 1533-bit response, t = 10 wrong triples._

<!-- generated from msk_darwin-arm64_20261208T084119Z.csv -->
