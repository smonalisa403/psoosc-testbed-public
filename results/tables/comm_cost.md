**Communication cost: serialized size vs paper convention**

| Message | Direction | \|m\| (B) | Measured (B) | Paper convention | Paper (B) |
|---|---:|---:|---:|---:|---:|
| RG1 request (PID, X_v) | vehicle → RTA | – | 49 | \|ID\| + \|G\| | 93 |
| RG2 response (R_v, μ_v) | RTA → vehicle | – | 65 | \|G\| + \|Zq\| | 109 |
| RG4 request (X_rsu, ID_rsu) | RSU → RTA | – | 49 | \|G\| + \|ID\| | 93 |
| RG4 response (R_rsu, μ_rsu) | RTA → RSU | – | 65 | \|G\| + \|Zq\| | 109 |
| γ = (PID, δ, β, M_v, Ts) | vehicle → RSU | 100 | 189 | \|ID\| + \|m\| + \|Zq\| + \|G\| + \|T\| | 241 |
| γ = (PID, δ, β, M_v, Ts) | vehicle → RSU | 50 | 139 | \|ID\| + \|m\| + \|Zq\| + \|G\| + \|T\| | 191 |
| γ = (PID, δ, β, M_v, Ts) | vehicle → RSU | 200 | 289 | \|ID\| + \|m\| + \|Zq\| + \|G\| + \|T\| | 341 |

_Measured: SEC1-compressed points (33 B), 32 B scalars, 16 B IDs, 8 B Ts (D5)._
_Paper convention: |G| = 77 B, |Zq| = 32 B, |ID| = 16 B, |T| = 16 B._

<!-- generated from comm_cost_darwin-arm64_20261207T183459Z.csv -->
