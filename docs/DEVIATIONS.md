# Deviations, corrections and implementation choices

This file lists every place where the code differs from, or adds to, Section IV of the
original draft of the paper "Physically Secure Offline–Online Signcryption with Blockchain-Assisted
Pseudonymous Management for Internet of Vehicles" (PS-OOSC). Equations use the paper's notation.
This file is self-contained: each correction gives both the original and the corrected equations.

---

## 1. Corrections to the original draft

These corrections were approved by the supervisor on 7 Dec 2026, and Section IV of the paper has been
revised to match. They are part of the scheme, not deviations.

### D1: One input order for H4: `H4(R ‖ ID ‖ X)`

| Where | Original draft | Corrected (implemented) |
|---|---|---|
| RG2 | `h_v = H4(R_v ‖ PID ‖ X_v)` | unchanged |
| RG4 | "similar to RG2" (`h_rsu` not written out) | `h_rsu = H4(R_rsu ‖ ID_rsu ‖ X_rsu)` |
| Off-SignCryption, Table III | `h_rsu = H4(ID_rsu ‖ X_rsu ‖ R_rsu)` | `h_rsu = H4(R_rsu ‖ ID_rsu ‖ X_rsu)` |

Why: with the original order, the vehicle's `Q_rsu = X_rsu + R_rsu + h_rsu·P_pub` is not
`(x_rsu + μ_rsu)·P`, so the RSU cannot recover `L_v`.
Code: `scheme.h_of` is the only call to H4.
Test: `test_rsu_registration_and_d1_consistency` also checks that the old order fails.

### D3: Stabilized biometric `T_TA`

| Step | Original draft | Corrected (implemented) |
|---|---|---|
| Setup d) | `R_TA = PUF(bio_TA)`; `(A_TA,B_TA) = FGen(R_TA)`; `D_TA = H1(A_TA‖B_TA‖bio_TA‖P_pub) ⊕ s`; `ch_TA = H2(s‖D_TA)`; keep `(P_pub, B_TA, ch_TA, D_TA)` | `(T_TA, τ_TA) = FGen(bio_TA)`; `R_TA = PUF(T_TA)`; `(A_TA,B_TA) = FGen(R_TA)`; `D_TA = H1(A_TA‖B_TA‖T_TA‖P_pub) ⊕ s`; `ch_TA = H2(s‖D_TA)`; delete `s` and `T_TA`; keep `(P_pub, τ_TA, B_TA, ch_TA, D_TA)` |
| RG2 | `R_TA = PUF(bio'_TA)`; `A_TA = FRep(R_TA, B_TA)`; `s' = H1(A_TA‖B_TA‖bio'_TA‖P_pub) ⊕ D_TA` | `T_TA = FRep(bio'_TA, τ_TA)`; `R'_TA = PUF(T_TA)`; `A_TA = FRep(R'_TA, B_TA)`; `s' = H1(A_TA‖B_TA‖T_TA‖P_pub) ⊕ D_TA` |

Why: the noisy reading `bio'_TA` differs from `bio_TA`, so with the original equations H1 can never give
back the same mask, and `s` cannot be recovered.
Code: `scheme.protect_msk` and `scheme.recover_msk` hold the equations. `msk.PhysicalKeySource` provides
`(T_TA, A_TA)`; since M3 the default source is `msk.EmulatedKeySource` (see "Physical-security emulation (M3)").

### D7: US4, locating invalid ciphertexts after a failed batch check

- Original draft: US3 holds → accept, otherwise → reject the **whole** batch.
- Corrected: if US3 fails, split the batch into halves and run US3 on each half recursively until every invalid
  ciphertext is isolated. Reject only those ciphertexts and accept the rest. A sub-batch of one ciphertext
  is checked with individual verification `β_i·P == α_i⁻¹(X_i + R_i + h_i·P_pub) + L_i`.

Code: `scheme.locate_invalid`, `scheme.individual_check`, `RSU.unsigncrypt_individual` (baseline).
The search has two variants, selected by `us4_variant`:

- `"literal"` (default) checks both halves, as the corrected text says.
- `"shortcut"` skips the right half when the parent failed and the left half passed. US3 is
  linear in the sums, so the right half must then fail.

Both variants always return the same indices (tested). Only their cost differs, which M2 will benchmark.

---

## 2. Implementation choices

- **D2.** `h_rsu` in Off-SignCryption is computed from the ledger entry `(R_rsu, ID_rsu, X_rsu)` with
  `scheme.h_of`. This is the same value the RTA used to issue `μ_rsu`.
- **D4. Hashes.** Each hash input is prefixed with a one-byte tag `0x01`–`0x06`.
  - H1, H2: SHA-256.
  - H3, H5: SHAKE-256 with output length `|RID|` = 16 B and `|m|` respectively.
  - H4, H6: `SHA-512(tag ‖ ctr ‖ data) mod q`, with a one-byte counter starting at 0. If the result is 0,
    the counter is incremented and the hash recomputed, so the output is in `Z_q^*` as the paper requires.
  - The paper writes `H3, H5 : G → {0,1}*`. The output lengths above make that concrete.
- **D5. Encoding.**
  - Points are SEC1 compressed (33 B). Scalars are 32 B big-endian. Ts is 8 B unsigned (unix ms).
  - `PID` and `RID` are 16 B. **`ID_rsu` is also 16 B.** The paper does not give its size; fixed by agreement on 7 Dec 2026.
  - `|m|` = 100 B by default and is configurable through `SystemParams.msg_len`.
  - `‖` inside hash inputs gives each field a 2-byte big-endian length prefix (`encoding.cat`).
  - Wire messages concatenate fixed-size fields:
    - RG1 request `(PID, X_v)`: 49 B
    - RG4 request `(X_rsu, ID_rsu)`: 49 B
    - RG2/RG4 response `(R, μ)`: 65 B
    - Ciphertext `γ = (PID, δ, β, M_v, Ts)`: 89 + |m| B (189 B at |m| = 100)
  - Decoding rejects points that are not on the curve, scalars ≥ q, a zero μ, and wrong lengths.
    β is allowed to be 0, since that is a valid value.
- **D6. Two modes, faithful and optimized.**
  - Vehicle, faithful: `Q_rsu` is recomputed on each offline call (3 scalar multiplications), and
    `μ_v + x_v` on each online call.
  - Vehicle, optimized: `Q_rsu` is cached per RSU (offline = 1 fixed-base + 1 variable-base multiplication),
    and `μ_v + x_v` is cached.
  - RSU, faithful: `(μ_rsu + x_rsu)⁻¹` is computed once per Un-SignCryption call (per batch, not per
    ciphertext, following "L_i = (μ_rsu + x_rsu)⁻¹·M_i for 1 ≤ i ≤ n").
  - RSU, optimized: `(μ_rsu + x_rsu)⁻¹` is cached after registration.
  - All four sender/receiver mode combinations interoperate (tested).
- **D6b. Message-independent parts of On-SignCryption moved offline (optimized mode only; agreed 8 Dec 2026).**
  - In IV-D, `δ = m ⊕ H5(L_v)` and `α = H6(m ‖ PID ‖ X_v ‖ R_v ‖ L_v ‖ Ts)` use `L_v` only through
    `H5(L_v)` and the encoding of `L_v`, and neither depends on `m`.
  - Optimized mode computes both during Off-SignCryption and stores them in the single-use offline token:
    `L_enc = compress(L_v)` and `mask = H5(L_v)` (|m| bytes). On-SignCryption then computes only
    `δ = m ⊕ mask`, `α = H6(m ‖ PID ‖ X_v ‖ R_v ‖ L_enc ‖ Ts)`, `α⁻¹` and `β`.
  - The equations are unchanged; only the time at which two values are computed changes. The ciphertext is
    bit-identical to the one paper-faithful mode produces from the same token, `m` and `Ts` (tested), and the
    RSU is unaffected.
  - Faithful mode is unchanged: its tokens carry no precomputed values and IV-D is computed exactly as written.
  - Code: `scheme.precompute_online_inputs`, `hashes.H5_enc` (H5 on an already-compressed point, so `L_v` is
    compressed once), `Vehicle.offline`. Tests: `tests/test_d6b.py`.
  - Cost of the token: 33 + |m| more bytes of storage per pooled token (133 B at |m| = 100).
- **D6c. Cached encodings of the vehicle's own public values (optimized mode only; agreed 8 Dec 2026).**
  - `α = H6(m ‖ PID ‖ X_v ‖ R_v ‖ L_v ‖ Ts)` encodes `PID`, `X_v` and `R_v` on every call, although they are
    constant for a pseudonym (two point compressions per call).
  - Because `‖` length-prefixes every field on its own (D5),
    `cat(m, PID, X_v, R_v, L_v, Ts) = cat(m) + cat(PID, X_v, R_v) + cat(L_v, Ts)`.
    In optimized mode the vehicle computes the identity block `cat(PID, X_v, R_v)` once, right after the
    RG3 check passes, and On-SignCryption hashes `cat(m) + identity block + cat(L_enc, Ts)`.
  - The equations and the H6 input bytes are unchanged (tested bit for bit, also in combination with D6b).
    Faithful mode is unchanged and recomputes every encoding as written in IV-D.
  - The cost moves to registration: optimized RG3 does two more point compressions.
  - Code: `scheme.identity_block`, `scheme.alpha_of_cached`, `Vehicle.finish_registration` / `Vehicle.online`.
    Tests: `tests/test_d6b.py`.
- **D8. Replay protection.**
  - The default window is ΔT = 2000 ms, and a ciphertext is fresh if `|now − Ts| ≤ ΔT`.
  - A cache of `(PID, Ts, β)` rejects exact replays inside the window, including duplicates within one batch.
  - Only **accepted** ciphertexts enter the cache, so an attacker cannot block a genuine ciphertext by
    sending a corrupted copy first.
  - Cache entries older than ΔT are dropped.
- **D9. Multiple pseudonyms per vehicle (agreed 7 Dec 2026; implemented in M4).**
  Section IV-F has the RTA keep, for each vehicle, an index set of several pseudonyms.
  - Each pseudonym is a fresh key pair `(x_v, X_v, PID, R_v, μ_v)`, made by a full RG1–RG3 run.
  - RG2 rejects a registration only if the recovered RID is **revoked**, or if the same `X_v` is
    already registered.
  - An existing, non-revoked RID may get an additional pseudonym, which is added to its index set.
  - Revoking a vehicle revokes all of its pseudonyms together (one block), and its RID can never
    register again.
  - Code: `RTA.register_vehicle` (RG2 checks), `RTA.register_pseudonym`, `RTAIndex`.
    Tests: `test_second_pseudonym_for_same_rid_accepted`, `test_revoked_rid_rejected`,
    `test_three_pseudonyms_revoked_together`, `test_duplicate_x_rejected`.
- **D10. DSMT and ledger (M4, IV-F).** IV-F does not fix these details.
  - **Leaf addressing and depth.** Leaves are addressed by a sequential index ("first free leaf"),
    not by H(PID). The depth is **32**: 2^32 ≈ 4.3·10^9 leaves, e.g. 280 M vehicles × 15 pseudonyms
    over the system's lifetime. A depth-32 insert costs 32 node hashes and a full proof is 32 × 32 B;
    depth 64 would double both without a practical gain.
  - **Hashes** (SHA-256, tags not used elsewhere): leaf = SHA-256(0x40 ‖ cat(PID, X_v, R_v)) with
    compressed points; node = SHA-256(0x41 ‖ left ‖ right); block = SHA-256(0x42 ‖ header);
    tx = SHA-256(0x43 ‖ tx); tx-Merkle node = SHA-256(0x44 ‖ l ‖ r).
    EMPTY leaf = 32 zero bytes; **H("0") := SHA-256(0x40 ‖ "0")**, the revoked leaf. Because `cat`
    length-prefixes every field, no pseudonym leaf can equal H("0"). Empty-subtree hashes are precomputed.
  - **Revoked leaves are never reused.** The first free leaf is always the next unused index, a
    revocation proof stays valid, and a cached entry can never refer to a reused slot. The tree is
    therefore left-dense and is stored as one byte array per level.
  - **Proofs.** Full: 1 B depth + 4 B index + 32 siblings × 32 B = 1029 B. Compressed: 1 B depth + 4 B index
    + 4 B bitmap + only the siblings that are not empty-subtree hashes.
  - **Non-membership** is a proof that a given leaf index is EMPTY. Since the tree is index-addressed, an
    unregistered PID cannot be shown absent through the tree; the RSU rejects it because the ledger has
    no entry for it (`UNKNOWN_PID`). A revoked PID is shown by a proof that its leaf equals H("0").
  - **Blocks.** One block per IV-F operation, as in the paper's flow: Register = 1 tx, Revoke = 1 tx that
    lists every (PID, leaf) of the vehicle (never the RID). RG4 also writes one block; **RSUs are ledger
    entries but not DSMT leaves** (IV-F's tree holds pseudonyms). Header: height, prev_hash, timestamp
    (ms), DSMT root, tx root (112 B).
  - **Who writes the Register block.** RG3 says the vehicle writes (PID, X_v, R_v) to the ledger; IV-F says
    the RTA registers it. The vehicle's publish call goes to the RTA, which checks that the entry matches
    an RG2 issuance and that the RID is not revoked, and then executes IV-F Register.
  - **Storage.** SQLite with WAL and `synchronous=NORMAL` (survives a process crash, not a power cut; no
    fsync per block) and a **64 MB page cache per connection** (`PRAGMA cache_size=-65536`; the ledger and
    the RTA index each have one; `ledger.DEFAULT_CACHE_MB`). The cache was added after the first M4 run
    (configuration choice, agreed 8 Dec 2026): with SQLite's default cache (2000 KiB), Register and Revoke
    slowed down as N grew (Register 0.12 → 0.90 ms from 10^3 to 10^6), while the DSMT work stayed flat. Records
    are keyed by random 16-byte IDs, so every insert touches a random B-tree page of a 244 MB index and a
    401 MB ledger. WAL was already enabled in the first run; it is unchanged. The tuned run did not
    confirm an improvement: at 10^6 Register and Revoke-1 are bimodal in both configurations, so their
    medians are unstable, and at 10^3 both agree within 3 % (see "Measurement choices (M4)"). The ledger file holds the blocks plus a derived world state (PID → leaf, keys,
    status; RSUs), rebuildable from the blocks. The RTA's private index (RID, pseudonyms, leaves,
    revoked flag, pending RG2 issuances, issued X_v) is in a **separate** SQLite file. On restart the
    DSMT is rebuilt from the ledger and must match the head block's root.
  - **RSU lookups and cache.** Each RSU has its own ledger view (`LedgerDirectory`). A PID enters its
    cache only after its Merkle proof verified against the latest root. Before every lookup the view
    compares the ledger height with the last height it processed and evicts every PID named in a new
    Revoke transaction. A cache hit is thus valid under the latest root (registrations never change
    existing leaves), and a PID is rejected from the first lookup after its revocation block.
    A world-state entry whose proof does not verify is treated as unknown (`UNKNOWN_PID`).
  - **Trace** reads X_v from PID's Register transaction in its block, so revoked PIDs can still be traced.
  - **Interface for M7.** `pseudonym.PseudonymRegistry` (register, revoke, validation data, reads) and
    `ledger.Ledger` are the boundaries a Hyperledger Fabric client will implement.
- **Order of checks at the RSU.** Decode → freshness → replay → ledger lookup (unknown or revoked PID) →
  US1–US2 → US3 → US4. Each ciphertext gets one of these verdicts:
  `ACCEPT`, `MALFORMED`, `STALE`, `REPLAY`, `UNKNOWN_PID`, `REVOKED`, `INVALID`.
- **Duplicate registration.** Since M4 (D9), RG2 rejects a revoked `RID`, an `X_v` that was already issued,
  and a PID already in use; RG4 rejects an `ID_rsu` that is already registered.
- **`(PID, X_v, R_v)` goes to the ledger only after the RG3 check passes**, as in the paper (through the
  RTA's IV-F Register, see D10). The ledger stores only `(PID, X_v, R_v)`; an RSU computes
  `h_v = H4(R_v ‖ PID ‖ X_v)` once when it admits the entry to its cache.

### Wiping the msk (Python limitation)

The paper says the RTA "deletes msk = s". In the code:

- `s` exists only as a function argument or local variable (`scheme.setup`, `RTA.register_vehicle`,
  `RTA.register_rsu`, `RTA.trace`). It is never stored on an object, and the reference is removed with
  `del` after use. `T_TA` and `A_TA` are also never stored.
- The same holds for the intermediate values of the emulated source (templates `b`, `b′`, PUF responses,
  numpy feature vectors): they are local variables, never attributes, and are not zeroed when freed.
- Python cannot securely erase memory. Integers are immutable, may be copied by the interpreter, and are
  freed by the garbage collector without being zeroed, so the bytes of `s` can remain in process memory
  until they are overwritten.
- A production RTA would need a language or hardware with explicit zeroization (C/Rust with
  `explicit_bzero`, or an HSM/TEE). This does not affect timing results.

### Placeholders in M1 (to be replaced in later milestones)

- **`msk.NoiselessKeySource` (superseded in M3).** The noiseless M1 stand-in for the biometric, the PUF and
  both fuzzy extractors. It is no longer the default and is kept only for tests that need a noise-free
  source. Its benchmark rows (`*_placeholder`) remain in the M2 raw CSVs but are left out of all tables.
- **`directory.InMemoryDirectory` (replaced in M4).** The M1 "ledger" was a dictionary of
  `PID → (X, R, h)` plus a set of revoked PIDs. Since M4 every entity uses the DSMT + SQLite ledger
  (`pseudonym.LedgerDirectory`). `InMemoryDirectory` remains only as the M2 baseline of the RSU's read
  path in benchmarks (`--directory memory`, filled with `InMemoryDirectory.from_registry`).

### Physical-security emulation (M3)

No PUF hardware or biometric sensor is available. The components described in README (Emulated physical-security components) are software
emulations that run on the RTA host, and their times are emulation times, not hardware times.

- **Cancelable biometric** (`psoosc/biometric.py`).
  - A synthetic person is f ~ N(0, I_d) with d = 128, and a reading is f′ = f + N(0, σ²I_d).
  - The template is b = sign(W·f), 256 bits. W ∈ R^{256×d} is Gaussian, generated by PCG64 seeded with
    SHAKE-256 of the user token seed. Revocation means a new token seed.
  - **Default σ = 0.1** (the specification gives no value). It gives a template bit-error rate of about
    arctan(σ)/π ≈ 3.2 %, comparable to p_noise = 0.03.
  - Enrolment uses the reference vector f, which stands for an averaged enrolment capture; every later
    reading (RG2, Trace) is noisy.
  - `FeatureSource` is an interface, so a real dataset can replace the synthetic source.
- **Fuzzy extractor** (`psoosc/fuzzy.py`, `psoosc/bch.py`): code-offset sketch plus a hash extractor.
  Each stage has its own code. The biometric stage uses the code below; the PUF stage uses
  Rep(3) ∘ BCH(511, 421) (see "Parameter change: PUF stage").
  - `FGen(w)`: c ←R C, P = (w ⊕ c ‖ seed), R = SHAKE-256(0x10 ‖ seed ‖ w)[:32].
  - `FRep(w′, P)` decodes `w′ ⊕ sketch`, rebuilds w and returns R.
  - **Biometric-stage code: BCH(511, 295) over GF(2^9)** (primitive polynomial x^9+x^4+1), with deg g = 216 and true
    t = 26: the design distance jumps because cyclotomic cosets coincide. It is **shortened to
    (n, k, t) = (256, 40, 26)**, so it corrects up to 26 of 256 bits (≈ 10.2 %).
  - More errors either raise a decoding error or, rarely, give a different codeword; the `ch_TA` check
    then rejects it.
  - **Library choice.**
    - `bchlib` has no Linux aarch64 wheels and no cp313 wheels, so it would need a C build on the Pi.
    - `galois` needs numba/llvmlite (JIT at import, dispatch overhead inside timed loops, heavy on the Pi).
    - The BCH code is therefore implemented in pure Python, with numpy for the Chien search, and is
      checked against standard BCH tables in `tests/test_bch.py`.
  - **Entropy of the biometric stage.** The sketch reveals n − k = 216 bits, so T_TA keeps at most
    H∞(b) − 216 ≤ 40 bits of min-entropy. Biometric templates have limited entropy in any case. The key
    strength of A_TA comes from the PUF stage (≤ 421 bits, see below), and H1(A_TA ‖ B_TA ‖ T_TA ‖ P_pub)
    takes both A_TA and T_TA, so the msk mask does not rest on the biometric alone.
- **Emulated PUF** (`psoosc/puf.py`).
  - `PUF(c)` = SHAKE-256(0x30 ‖ secret ‖ c) truncated to 1533 bits (192 B, top 3 bits zero), with i.i.d.
    bit flips of probability p_noise (default 0.03) on each evaluation.
  - The device secret is name-mangled, has no accessor, is not shown by repr, and the object refuses pickling.
  - **Enrolment reference by majority vote (implementation choice).** At Setup, `R_TA` is the bitwise
    majority of 11 noisy evaluations, as is usual in PUF key generation. Each RG2 evaluation is a single
    noisy reading.
  - Without the vote, two noisy readings differ at rate 2p(1−p) ≈ 5.8 %, and recovery failed in about 0.5 %
    of RG2 calls at the defaults (measured before this change: 16 of 3000).
- **Parameter change: PUF stage (agreed 8 Dec 2026; no equation changes).**
  - **Before:** a 256-bit PUF response with the biometric-stage code BCH(256, 40, 26). The remaining key
    entropy was ≤ 40 bits, far below the 128-bit level of P-256.
  - **After:** a 1533-bit PUF response with the concatenated code **Rep(3) ∘ BCH(511, 421, t = 10)** over
    GF(2^9), the standard PUF key-generation design (Bösch et al., CHES 2008).
    - Each outer bit is stored as 3 copies and decoded by majority; the outer BCH corrects any 10 wrong
      majorities.
    - Any ≤ 21 bit errors are always corrected, since a failure needs ≥ 11 wrong triples × 2 flips.
  - **Entropy.** n − k = 1112 bits of redundancy, so the remaining key entropy is ≤ 421 bits. A_TA is 32 B,
    so it carries at most 256 bits.
  - **Reliability.** The predicted failure rates use the majority-of-11 reference, which is unchanged:

    | p_noise | 0.01 | 0.03 | 0.05 | 0.08 | 0.10 |
    |---|---|---|---|---|---|
    | failure | 2.0e-17 | 1.9e-7 | 1.5e-3 | 33 % | 85 % |
  - **Helper data.** B_TA grows from 48 B to 208 B (192 B sketch + 16 B seed); the RTA storage after Setup
    grows from 193 B to 353 B.
  - **Candidates considered.**

    | Candidate | Remaining entropy | Failure @ 0.03 | Success @ 0.05 | B_TA | FRep |
    |---|---|---|---|---|---|
    | BCH(1023, 443, t = 73) over GF(2^10) | ≤ 443 bits | 1.0e-11 | 99.88 % | 144 B | ≈ 1.4 ms |
    | Rep(5) ∘ BCH(255, 231, t = 3) | ≤ 231 bits | 7.2e-7 | 99.97 % | 176 B | ≈ 0.04 ms |

    The chosen code meets every target (≥ 256 bits, ≤ 1e-6 at p = 0.03, ≥ 99 % at p = 0.05). It decodes
    about 35× faster than BCH(1023) and reuses the GF(2^9) BCH implementation.
  - **Code:** `fuzzy.ConcatenatedCode`, `fuzzy.puf_code`, `puf.RESPONSE_BITS`. Tests: `tests/test_bch.py`.
- **Errors.** `MskRecoveryError` is raised when a fuzzy extractor cannot decode, with the stage `"bio"` or
  `"puf"`. `MskTamperedError` is raised when ch_TA fails. Both derive from `MskError`, and the RTA treats
  either one as a failed msk recovery.
- **Helper-data tampering.** Any change to τ_TA or B_TA, in the sketch or the seed part, changes T_TA or A_TA.
  The next stage then cannot decode, or ch_TA fails (tested for both parts).

### Measurement choices (M2)

These affect only how the benchmarks measure, not the scheme. Every CSV records the settings it used.

- **Harness.** `bench/common.py` follows README: Measurement methodology: 100 warm-up iterations, 5 runs × 1000 timed
  iterations, fresh random inputs generated before each timed loop, `perf_counter_ns`, garbage collection
  disabled in timed loops; median and p95 reported. The machine's hostname is never recorded; files use a
  host label such as `darwin-arm64`.
- **Sub-microsecond primitives** (`mul_mod`, `add_mod`): one sample is 100 calls on distinct inputs divided
  by 100 (column `inner`), because the timer's own overhead (recorded in each `_env.json`) would otherwise
  dominate.
- **Batch benchmark iterations (approved 7 Dec 2026).** `bench_batch` uses 10 warm-up batches and
  5 runs × max(20, ⌈1000/n⌉) batches per configuration (1000 at n = 1, 20 at n ≥ 50), so that n = 500
  does not need millions of ciphertexts. Every point still has at least 100 timed samples.
- **Ledger writes excluded from RG3 / RG4 check.** These phases are timed against a bench-only
  `NullDirectory` whose publish calls do nothing; the ledger write (IV-F Register) is timed in
  `bench_dsmt` (row `register`).
- **Fake clock at the RSU.** The RSU gets its time through the public `clock=` argument. Sample i's
  ciphertext carries `Ts = T0 + 3000·i` ms and the clock is set to that value before the sample (untimed),
  so every ciphertext is fresh and the replay cache stays at its steady-state size.
- **Un-SignCryption input.** Ciphertexts are passed as decoded objects; decoding (`Ciphertext.from_bytes`,
  dominated by point decompression) is timed separately in `bench_primitives`.
- **Sender mode in batch benchmarks.** Batch ciphertexts are produced by optimized-mode vehicles (faster
  to generate; the ciphertext is the same in both modes). The RSU runs in faithful mode unless `--mode`
  says otherwise; the modes differ by one inversion per Un-SignCryption call.
- **msk source.** Since M3, Setup, RG2, RG4 (RTA side), Trace and the `msk_*` / `protect_msk` / `recover_msk`
  primitive rows use the emulated source. These rows were re-measured with `--only` in the M3 run; the M2
  placeholder rows remain in the raw CSVs and are not shown in tables.
- **Re-running single rows.** Every benchmark accepts `--only NAME ...`. The analysis scripts merge all
  runs of a benchmark and use the most recent measurement of each row (`analysis.common.merged_rows`); every
  table lists all source CSVs, and the phases table names the rows that come from a later run.
- **Mode-independent phases in the paper table.** Phases with `mode_dependent = 0` (Setup, RG1, RG2, RG4 request,
  RG4 issue, Trace) run the same code in both D6 modes. The phases table shows one row for each, with the median
  and p95 of the pooled samples of both runs (10 000 samples), read from the `_samples.csv.gz` files. The raw CSVs
  keep one row per mode.
- **Runs on uncommitted code.** When the working tree differs from HEAD, the env.json records
  `diff_vs_commit_sha256` (SHA-256 of `git diff --binary HEAD`) and the changed files, so the run can be
  matched to the commit that later contains those changes.
- **Iteration counts in env.json.** env.json lists the warm-up/runs/iterations of every row
  (`methodology.iterations_per_row`). The batch env.json of the first M2 run, written before this was
  recorded, was corrected from its own CSV by `scripts/fix_env_iterations.py` (the original block is kept
  under `methodology_corrected.original`).
- **Operation counts.** `psoosc/opcount.py` counts operations by temporarily wrapping the library's
  primitives (instrumentation only, never inside timed loops). An operation inside another counted
  operation is not counted again, and additions with the point at infinity (accumulator start values)
  are counted separately (`point_add_inf`) and not as Eepac.
  Byte handling is counted too (`xor`, `cat_field` = fields of a `‖` concatenation, `ct_new` = creating γ)
  and priced with its own primitive rows (`cat_field` = median of a 6-field concatenation / 6). These are
  negligible next to scalar multiplication but are a large share of optimized On-SignCryption after D6b/D6c.


### Measurement choices (M3, `bench/bench_msk.py`)

- **Stage timings** use the M2 harness: 100 warm-up iterations and 5 × 1000 timed iterations, with inputs
  generated before each timed loop.
  - `FRep_*` rows use readings at the default noise, so the number of errors varies. `FRep_bio_worst` has
    exactly t = 26 bit errors and `FRep_puf_worst` exactly 10 wrong triples (2 of 3 bits flipped in each):
    the slowest inputs that still decode.
  - `H1_H2_*` rows time `scheme.protect_msk` / `scheme.recover_msk` with a source that returns precomputed
    values, so only the D_TA / ch_TA / s′ equations are timed.
  - The protect total excludes the one-time generation of W (done when the token is issued). The recover
    total includes the emulated sensor reading, which also has its own row.
- **Success rates.**
  - At least 1000 trials per point, and each trial uses a fresh enrolment (person, token, PUF device, s)
    followed by one recovery.
  - σ ∈ {0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5} at p_noise = 0.03, and
    p_noise ∈ {0, 0.01, 0.03, 0.05, 0.08, 0.10, 0.15} at σ = 0.1.
  - Wilson 95 % intervals.
  - The "predicted" column is a binomial approximation. Template errors are over-dispersed (they depend on
    the person), so at large σ the measured biometric failures exceed the prediction.
  - The BER columns come from one extra, independent reading per trial.
- **Impostors.** 10 000 trials per class, each with a fresh enrolment:
  - a different person holding the stolen token;
  - the same person with a revoked token;
  - the right biometric on a different PUF device.
- **Seeds.** All noise comes from one numpy generator, and its seed is recorded in env.json. FGen randomness
  and s come from `secrets`, so they are not reproducible by design.

### Measurement choices (M4, `bench/bench_dsmt.py`, ledger re-runs)

- **Sizes.** N ∈ {10^3, 10^4, 10^5, 10^6} registered pseudonyms, grown in one file-backed ledger; every
  row is measured at each N.
- **Iterations.** 100 warm-up + 5 × 1000 for every row except full-chain verification, which uses
  **1 warm-up + 5 × 1** (one replay of 10^6 blocks takes tens of seconds).
- **Rollback.** Write operations (register, DSMT insert, block append, revoke) are undone after every
  sample, untimed (`LocalRegistry._undo_last`, `SQLiteLedger._truncate`, `RTAIndex` helpers), so the tree
  and the ledger stay at exactly N. After each undo the root and height are checked against the values
  before the sample. Without it, 5100 inserts would turn N = 10^3 into about 6·10^3.
- **Filler pseudonyms.** The ledger is populated through the real Register path (RG2 pending entry +
  `RTA.register_pseudonym`: DSMT insert, block, SQLite), in SQLite transactions of 20 000 blocks. Their
  keys are valid points X_{i+1} = X_i + P and R_{i+1} = R_i + P, and PID/RID are derived from i; RG1–RG3
  are skipped, since 10^6 msk recoveries would take hours. No measured operation depends on the
  fillers' keys. Leaves 0–299 belong to 100 vehicles with 3 pseudonyms each (for `revoke_3`); every other
  vehicle has one.
- **Register** is timed from the vehicle's publish call (after RG3) to the end of IV-F Register: revocation
  check, leaf, root, block (SQLite commit), RTA index update. The RG2 pending entry is created untimed.
- **Uncached lookup**: the RSU's cache is cleared before each sample (SQL read, proof generation and
  verification, two point decompressions, H4). **Cached lookup**: sync check plus dictionary hit.
- **SQLite cache: untuned defaults and tuned run.** The first full `bench_dsmt` run (73ae85d,
  `dsmt_darwin-arm64_20261208T091822Z`) used SQLite's default page cache; its rows have no `sqlite_cache_mb`
  column and are kept as the **"untuned SQLite defaults"**. The re-run with the 64 MB cache (column
  `sqlite_cache_mb = 64`) is the main source of the `dsmt_ops` and `dsmt_sizes` tables;
  `dsmt_sqlite_tuning` compares the Register and Revoke medians and p95 of both runs at the smallest and
  largest N. `--cache-mb 0` reproduces the untuned configuration.
- **Power guard (`--require-ac`, macOS; added 9 Dec 2026).** A row starts only after the Mac has been on
  AC power for 120 s without a battery or sleep event in `pmset -g log`. After the row, the log is read
  again; if it shows "Using Batt", "Entering Sleep" or "Entering DarkWake" (07a6baf) at any time since
  the row started, or the Mac is not on AC, the row is discarded and re-measured (at most 3 attempts,
  otherwise the run aborts). Discarded attempts are listed in env.json (`power_remeasured`), and the time
  spent waiting for stable AC in `power_wait_s`. The check runs outside the timed loops.
  The full run is wrapped in `caffeinate -i` so the Mac cannot idle-sleep.
- **Per-size output and `--resume` (337dd4b).** `bench_dsmt` writes one `dsmt_…_N<N>` and one
  `dsmt_sizes_…_N<N>` file (each with env.json, `size_N`) as soon as a size is finished. `--resume` skips
  sizes already saved by a run on the same commit (clean tree) with the same `--cache-mb`, `--quick` and
  `--require-ac`; the ledger is still rebuilt to those sizes (untimed population), so larger sizes are
  measured on the same ledger contents.
- **History of the tuned run (8–9 Dec 2026).**
  1. First attempt (7b89e43, 8 Dec): on battery 15:54:26–15:56:50, then repeated idle sleep from 16:06;
     the process was stopped during the 10^6 rows. At that time the CSV was written only at the end of
     the run, so nothing was saved and no row of that attempt is used.
  2. Second attempt (0562d98, 9 Dec, with the power guard): waited from 10:43 to 14:41 for Chrome to be
     quit and never started (the Mac was on battery 13:35–13:40 and at 14:36 during the wait). It was
     stopped to commit the DarkWake key (07a6baf) and the per-size output (337dd4b).
  3. Third attempt (337dd4b, 9 Dec 14:45:33–15:40:09, `--require-ac --resume` under `caffeinate -i`):
     all four sizes measured in one run, from a clean tree; **0 row attempts discarded, 0 s waiting for
     stable AC**, and `pmset -g log` shows no battery, sleep or DarkWake event in the window. Files:
     `dsmt_darwin-arm64_20261209T091533Z_N1000`, `…T091629Z_N10000`, `…T091751Z_N100000`,
     `…T092358Z_N1000000` and the matching `dsmt_sizes_…` files. These are the tuned results.
- **Bimodal Register / Revoke-1 times at 10^6 (both configurations).** At N = 10^6 the samples of
  `register` and `revoke_1` fall in two modes, about 0.15–0.2 ms and about 0.9–1.2 ms, in the untuned and
  the tuned run alike; the 5 per-run medians switch between the modes (untuned `revoke_1`: 0.16, 0.17,
  0.90, 0.15, 0.90 ms). The reported median therefore depends on which mode holds just over half of the
  samples, and the 10^6 Δ medians of these two rows in `dsmt_sqlite_tuning` (−38 % and +212 %) are not
  cache effects. `revoke_3`, which only touches the 100 three-pseudonym vehicles, is unimodal (0.23 ms
  in both). Both rows draw a random vehicle out of 10^6 (random keys in a 244 MB index and a 401 MB
  ledger); the cause of the slow mode has not been investigated. The table shows each run's spread of
  per-run medians so that this is visible. At 10^3 the two configurations agree within 3 %.
  Conclusion: the 64 MB cache gives no measurable improvement at these sizes; it is kept as the
  configuration of record (D10) because the tuned run is the clean, complete one.
- 10^6 Register/Revoke latencies may be pessimistic due to a bench-only rollback scan; not
  used for headline results.
- **Re-runs with the ledger.** `bench_phases --directory ledger` (RG2 and Trace changed in M4, plus
  Un-SignCryption and individual verification, and the new `UnSign_single_cold` row with the cache cleared
  before each sample) and `bench_batch --directory ledger` (RSU faithful mode, as in M2). Rows carry a
  `directory` column; M2 rows have none and count as `memory`. Tables use the ledger row where one exists
  (`analysis.common.current_rows`) and the M2 row otherwise; `ledger_vs_m2` compares the two.
  In these benchmarks the ledger is a temporary SQLite file holding the vehicles and RSUs the benchmark
  registers.

### Network testbed (M5, `net/`, `bench/bench_e2e.py`)

- **Roles.** The laptop runs one process (`net.mac_servers`) with two TCP services on two ports: the RTA
  (`net.rta_server`, port 5556: Setup, RG2, RG4, IV-F Register/Revoke/Trace) and the RSU (`net.rsu_server`,
  port 5555: HELLO and Un-SignCryption). The Raspberry Pi runs the vehicle (`net.vehicle_client`, which wraps
  the unchanged `psoosc.vehicle.Vehicle`) and talks to both ports over a Wi-Fi router.
- **One process, one thread, shared ledger.** Both services run in the same thread (a `selectors` loop over
  all sockets), because the SQLite ledger and the RSU objects are not thread-safe; requests are handled one at a
  time in arrival order. They share the local SQLite ledger, the stand-in for the blockchain of M7: the RTA writes
  Register and Revoke blocks, and each RSU reads through its own proof-checked `LedgerDirectory`, which syncs with
  new blocks before every lookup. Block propagation from the RTA to the RSU therefore takes no network time in the
  revocation-to-rejection measurement; with Fabric (M7) it would add the block-dissemination latency.
- **RG4 is an in-process call.** The RSUs are registered with the RTA at start-up by calling the same functions the
  RTA uses for vehicles (same process). The RG4 equations are unchanged.
- **Revoke and Trace requests.** In the testbed the vehicle-side scripts send the Revoke and Trace requests to the
  RTA port (standing in for the authority's operator), so that revocation-to-rejection can be timed on one clock.
- **One RSU per D6 mode.** At startup the server runs RG4 for two RSUs (faithful and optimized mode, each
  with its own `ID_rsu`). The vehicle picks one in HELLO, so one server run covers both modes.
- **Distribution of Σ and the RSU's keys.** HELLO gives the vehicle `P_pub`, `|m|`, ΔT and the RSU's
  `(ID_rsu, X_rsu, R_rsu)`; the vehicle computes `h_rsu` itself (D1). In a deployment Σ would be preloaded
  and the RSU's keys read from the ledger. The Pi keeps no copy of the ledger: its RG3 publish is sent to the
  RTA through the server, which runs the same IV-F Register as in D10.
- **Wire format.** Each frame is a 4-byte length, a 1-byte type and the payload (5 B overhead). The
  ciphertext is `Ciphertext.to_bytes()` unchanged (189 B at |m| = 100). The reply carries the verdict
  (1 B) and the server's decode + Un-Sign time (8 B); the message `m` is not sent back. The RG2 reply is
  `(R_v, mu_v)` (65 B) followed by the RTA's processing time (8 B); the Register, Revoke and Trace replies
  carry the RTA's time too. These time fields are measurement instrumentation, not part of the scheme's
  messages; communication costs are taken from `psoosc/encoding.py`. `TCP_NODELAY` is
  set on both ends.
- **Un-SignCryption per message.** Each ciphertext is Un-SignCrypted on its own (`RSU.unsigncrypt([raw])`, n = 1).
- **Clocks.** The RSU checks `Ts` (vehicle clock) against its own clock. The router has no internet, so there is
  no NTP: `scripts/clock_sync.py` sets the Pi's clock from the laptop's before every network step (Cristian's
  method: 50 TIME round trips, the one with the smallest round trip is used, offset = server time − midpoint;
  then `clock_settime`, and a second measurement of the remaining offset). Every sync writes a
  `clock_sync_*.json` record. The client also estimates the offset at HELLO and aborts if it exceeds ΔT/4 (500 ms).
- **Pi platform and library versions.** The Pi runs the lab's 32-bit Raspbian bookworm (armhf, Python 3.11.2),
  unchanged. gmpy2 has no wheel for 32-bit ARM (armv7l) on PyPI or piwheels, so `scripts/pi_setup.sh` installs
  Debian's `python3-gmpy2` with apt and creates the venv with `--system-site-packages`; if apt fails, it builds the
  pinned gmpy2 from source. pycryptodome, numpy and pytest are the pinned versions, from piwheels armv7l wheels
  (bundled by `scripts/make_pi_bundle.sh`; numpy needs the apt libraries libopenblas0-pthread and libgfortran5).
  - **Version difference.** Debian bookworm's `python3-gmpy2` is **2.1.2**, while the laptop uses the pinned **2.3.2**.
    gmpy2 is used for one operation only, the mod-q inversion `ec.inv` (`gmpy2.invert`). Its result is the same
    in every version; only its speed may differ, with the GMP library linked (Debian's GMP on the Pi). This affects
    the Pi's `inv` primitive time (bench_primitives) and the Pi phases that invert (On-SignCryption: `alpha^{-1}`;
    the Un-SignCryption rows of bench_phases when run on the Pi).
    pycryptodome and numpy are the pinned versions on both hosts.
  - Every env.json records, under `library_details`, the exact version, the file it was loaded from, the source
    (`debian-apt` or `pip`), the GMP/MPFR/MPC versions, and `differs_from_pin`. `pi_run_all.sh` also saves
    `system/libraries.json` and `.venv/gmpy2_source.txt` (apt or source) for each run. Tables that put Pi and
    laptop times side by side should cite these versions.
  - The bundle has no `.git`; env.json takes the commit from `BUNDLE_INFO.json`.
- **Pi settings during runs** (`scripts/pi_run_all.sh`). Performance governor; Wi-Fi power saving off (it adds
  wake-up latency to the network times; restored afterwards; recorded in `run_info.json`); a 1-second log of
  `get_throttled`, temperature and ARM clock. If throttling occurs at the normal clock, the attempt is discarded and
  every benchmark step is re-run at a fixed 600 MHz (performance governor, scaling_min = scaling_max), as in the
  B-FAIL testbed, so all Pi numbers come from one clock.
- **Time split** (vehicle clock, `perf_counter_ns`): OnSign = `Vehicle.signcrypt` with a pooled token
  (includes reading `Ts`); Encode = `to_bytes` + framing; RSU = server time of `unsigncrypt` (decode,
  freshness, replay, ledger lookup, US1–US3); Network = round trip − RSU, which includes both kernels'
  TCP stacks and the server's framing. Total = the sum, from the start of On-SignCryption to the reply.
- **Registration, revocation and Trace over the network** (`bench/bench_testbed.py`, on the Pi). Registration:
  RG1 and RG3 on the Pi, RG2 as the full round trip and as the RTA's own time; the IV-F Register round trip is
  reported separately (Total_RG1-RG3 excludes it, Total_with_ledger includes it). Revocation-to-rejection: from
  sending the Revoke request to receiving the RSU's REVOKED verdict for the vehicle's next message (the vehicle's
  On-SignCryption of that message is inside the span). Trace: the RTA's time (msk recovery + RID) and the
  requester's round trip; every traced RID is checked. Each: 100 warm-up + 5 × 1000 samples, one fresh vehicle per
  registration and per revocation sample.
- **Methodology.** Per mode: a fresh vehicle; one offline token per message, made before the timed loops
  (untimed); `warmup` untimed messages; then n_b2b messages back to back and n_idle messages, each after a
  500 ms idle period (the sleep is not timed). GC is disabled during each scenario. The back-to-back samples
  are stored as consecutive runs of 1000 messages for the run-to-run spread. The server's environment
  record and its macOS power events go into the client's env.json; with `--require-ac` the run is
  discarded if the laptop was on battery or asleep.

- **After-idle effects (analysis/idle_effects.py).** After 500 ms of idle time the network round trip is
  about one Wi-Fi beacon interval (100 TU = 102.4 ms). The evidence points to the laptop's Wi-Fi power saving,
  since the AP buffers frames to a sleeping station until the next beacon:
  - the idle-scenario requests reach the laptop on a grid with exactly the beacon period, on both bands;
  - the round trips stay below the back-to-back value plus one beacon interval;
  - the Pi ran with power save off.
  macOS offers no supported switch for this, so the laptop was left as it was. The draft reports the
  back-to-back figures as the representative network path. The RSU's in-server time grows with the idle gap
  before each request, consistent with CPU clock ramp-down while idle. The B-FAIL paper (under review) reports
  the same effect in its Section VII-C (RSU steps 2.54 ms within the authentication vs 0.46 ms in its Table VIII,
  with the RSU idle ~35 ms between requests). As in B-FAIL, no artificial CPU spinning is used.

### Comparison pricing (M6, `bench/bench_baseline_prims.py`, `analysis/comparison.py`)

- **Counts from the paper, prices from the testbed.** The operation counts of [14]–[16], [24]–[27] are
  transcribed from Table V (and ciphertext lengths from Table VI) into `baselines/opcounts.yaml`; nothing is
  re-derived from the cited papers. `tests/test_comparison.py` recomputes the totals stated in Section VI from
  Table IV's prices and checks the transcription (every value matches, except the three [26] values in the
  notes below). Each class is priced with one measured primitive: Esmc = P-256 `mul` (k·Q, arbitrary point, the
  general case; the fixed-base `mul_G` is cheaper), Eepac = `point_add`, Ehc = `H1` (SHA-256, short input),
  Emmc = `mul_mod`, Einvc = `inv` (256-bit, mod q), Ebpc = optimal ate pairing on BLS12-381, and
  Eexc = GMP `powmod` with a 3072-bit modulus and a 256-bit exponent. All schemes get the same prices.
- **Why these choices.** BLS12-381 and a 3072-bit modulus give about 128-bit security, the level of P-256.
  The pairing comes from `py_arkworks_bls12381` 0.5.0 (Rust arkworks), the library of the B-FAIL testbed, with
  native wheels for both devices. That library has no native exponentiation in GT; a Python square-and-multiply
  over its GT multiplication (`gt_exp_py`) would overstate a native one and favour PS-OOSC, so Eexc is priced with
  native GMP `powmod` instead. 1024/2048-bit and full-exponent variants, the G1 scalar multiplication and
  `gt_exp_py` are measured as reference rows only.
- **Devices.** Off-SignCryption, On-SignCryption and their total (vehicle) are priced with the Pi's medians;
  aggregate Un-SignCryption (RSU) with the Mac's. A cost that needs a price not measured on that device is
  printed as "—"; no price is ever carried over from the other device or from Table IV.
- **Priced vs measured.** For PS-OOSC both are shown: its Table V counts priced the same way, and the measured
  phase (or batch) times. The measured times are higher than the priced counts because Table V leaves out
  point compression, encoding, mod-q additions and XOR; the compared schemes would pay similar costs, which
  priced counts cannot show.
- **Ciphertext length.** Under the paper's convention (|G| = 77 B, |Zq| = 32, |m| = 100, |ID| = 16, |T| = 16 B)
  and under the testbed's encoding (|G| = 33 B compressed P-256, |T| = 8 B); for PS-OOSC also the measured
  serialized γ (189 B).

---

## 3. Notes for the authors

- **Table VI: the ciphertext length of PS-OOSC.** Table VI gives `3|Zq| + |m| + |ID| + |T|` (228 B), but
  γ = (PID, δ, β, M_v, Ts) contains one group element (M_v) and one scalar (β): `|G| + |Zq| + |m| + |ID| + |T|`,
  which is 241 B under the paper's convention, the same as [14]–[16] (not 94.6% of them). The serialized γ in
  the testbed is 189 B (compressed P-256 point, 8 B Ts).
- **Wang et al. [26] in Section VI-A.** Table V and the text agree on the counts: offline `2Esmc + 1Einvc + 3Ehc
  + 1Ebpc` (the `+1Ebpc` is wrapped onto a second line of the row, in the Offline column) and Un-SignCryption
  `3nEsmc + nEbpc + 2nEhc` (≈ 8.9236n ms, matches). Only the stated prices disagree: with Table IV the offline
  phase costs 10.1159 ms, not 13.9659 ms (the difference, 3.85 ms, is one Emmc that the expression does not
  contain), so the total is 13.9682 ms, not 17.8182 ms. An earlier transcription read the wrapped `+1Ebpc` as a
  `+1Ebpc` constant of Un-SignCryption and priced the offline phase without the pairing; corrected on
  2026-12-17 (the tables before the correction are in git history, commit f593be9, the initial public release).
- **Table IV prices of Emmc and Einvc.** Table IV gives 3.85 ms for a modular multiplication and 2.226 ms for a
  modular inversion, more than a scalar multiplication (1.036 ms). Measured mod q (256-bit), they are 0.0113 ms
  and 0.0249 ms on the Pi, 0.00047 ms and 0.0014 ms on the Mac, i.e. 0.1–0.3% of a scalar multiplication. The
  paper's online-phase advantage over [24]–[27] comes from these two prices: priced with measured primitives
  (`results/tables/comparison_sign`), the online phase of [26] costs less than PS-OOSC's, those of [25] and
  [27] are of the same order. In total signcryption cost, [26] is above PS-OOSC's Table V counts because
  of its offline pairing (71.6698 ms vs 26.0473 ms on the Pi), and [15] and [16] are just below them (25.8725 ms);
  PS-OOSC's measured optimized mode (11.1110 ms) is below all of them. The offline/online split, the batch
  Un-SignCryption and the measured end-to-end latency are not affected. Please revise the comparison text
  (Section VI-A, VI-C, Figs. 3–6) with the measured prices.

- **The plain sum check in US3 accepts errors that cancel.** US3 checks only the sum `β = Σ β_i`. If an
  attacker changes two ciphertexts to `β_1 + e` and `β_2 − e`, each is invalid, but the sum and so
  the batch equation are unchanged, and the batch is accepted. Because US3 passes, US4 is never run,
  so D7 does not catch it. Individual verification rejects both.
  - The code implements US3 exactly as written. The behaviour is documented by
    `tests/test_negative.py::test_known_property_plain_sum_check_accepts_cancelling_errors`, which is
    expected to pass: it records a property of the scheme, not a bug.
  - The usual remedy in the literature is the small-exponent batch test: weight each equation with a short
    random `c_i` chosen by the verifier, i.e. `(Σ c_i β_i)·P == Σ c_i α_i⁻¹(X_i+R_i) + (Σ c_i α_i⁻¹ h_i)·P_pub + Σ c_i L_i`.
  - We have not changed it, because the security analysis is outside the testbed's scope. The authors
    may want to address it in Section V or in the batch-verification text.
- **Operation counts differ from Table V for Un-SignCryption.** `analysis/model_vs_measured.py` counts what
  the implementation of Section IV-E executes for a valid batch of n ciphertexts:
  `(2n+2)Esmc + 3n·Eepac + 2n·Ehc + (n+1)Einvc` (faithful RSU; `n` Einvc when `(μ_rsu + x_rsu)⁻¹` is cached),
  against Table V's `(2n+1)Esmc + (2n−1)Eepac + 2nEhc + 2nEinvc`.
  - Esmc: US1 needs n multiplications (`L_i`), US3 n more (`α_i⁻¹(X_i + R_i)`), plus one for
    `(Σ α_i⁻¹h_i)·P_pub` and one for `β·P`: 2n + 2.
  - Eepac: per ciphertext `X_i + R_i`, then adding that term and `L_i` to the sum, plus one final addition.
  - Einvc: one `α_i⁻¹` per ciphertext plus one `(μ_rsu + x_rsu)⁻¹` per call, not 2n.
  - Off-SignCryption and On-SignCryption in paper-faithful mode match Table V exactly. In optimized mode
    (D6, D6b, D6c) Off-SignCryption is 2Esmc + 1Ehc (the H5 moved from the online phase) and
    On-SignCryption is 1Ehc + 1Einvc with no point compression.
  - Table V also omits point compression (needed for every point that enters H4, H5, H6 or the wire
    format); the cost model in `model_vs_measured.py` prices it as a separate operation.
