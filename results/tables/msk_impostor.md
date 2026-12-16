**Impostor acceptance of the msk recovery path**

| Impostor | Trials | Accepted | 95% upper bound | Rejected: bio FRep | Rejected: PUF FRep | Rejected: ch_TA |
|---|---:|---:|---:|---:|---:|---:|
| Different person, stolen token | 10000 | 0 | 3.8e-04 | 10000 | 0 | 0 |
| Revoked token (new seed), same person | 10000 | 0 | 3.8e-04 | 10000 | 0 | 0 |
| Different PUF device, right biometric | 10000 | 0 | 3.8e-04 | 0 | 10000 | 0 |

_Fresh enrolment per trial. 95% upper bound: Wilson score interval on the acceptance rate._
_Rows come from several runs: msk_impostor_darwin-arm64_20261208T084205Z.csv: other_puf_device; msk_impostor_darwin-arm64_20261208T090243Z.csv: other_person_same_token, revoked_token._

<!-- generated from msk_impostor_darwin-arm64_20261208T084205Z.csv, msk_impostor_darwin-arm64_20261208T090243Z.csv -->
