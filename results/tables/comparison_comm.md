**Ciphertext length**

| Scheme | Ciphertext | Paper Table VI (B) | Paper convention (B) | Testbed encoding (B) |
|---|---:|---:|---:|---:|
| Shao et al. [14] | \|G\| + \|Zq\| + \|m\| + \|ID\| + \|T\| | 241 | 241 | 189 |
| Wang et al. [15] | \|G\| + \|Zq\| + \|m\| + \|ID\| + \|T\| | 241 | 241 | 189 |
| Chen et al. [16] | \|G\| + \|Zq\| + \|m\| + \|ID\| + \|T\| | 241 | 241 | 189 |
| Hou et al. [24] | 2\|G\| + 2\|Zq\| + \|m\| + \|ID\| + \|T\| | 350 | 350 | 254 |
| Yang et al. [25] | \|G\| + 2\|Zq\| + \|m\| + \|ID\| + \|T\| | 273 | 273 | 221 |
| Wang et al. [26] | \|G\| + \|Zq\| + 2\|m\| + \|ID\| + \|T\| | 341 | 341 | 289 |
| Yang et al. [27] | \|G\| + 2\|Zq\| + \|m\| + \|ID\| + \|T\| | 273 | 273 | 221 |
| PS-OOSC (Table V counts) | \|G\| + \|Zq\| + \|m\| + \|ID\| + \|T\| | 228 | 241 | 189 |
| PS-OOSC serialized γ (measured) | PID ‖ δ ‖ β ‖ M_v ‖ Ts |  |  | 189 |

_Paper convention: |G| = 77, |Zq| = 32, |m| = 100, |ID| = 16, |T| = 16 B. Testbed encoding: |G| = 33 (SEC1-compressed P-256), |Zq| = 32, |m| = 100, |ID| = 16, |T| = 8 B._
_PS-OOSC: γ = (PID, δ, β, M_v, Ts) has one group element and one scalar, so it is computed as |G| + |Zq| + |m| + |ID| + |T|; Table VI prints 3|Zq| + |m| + |ID| + |T| = 228 B (DEVIATIONS.md, notes)._

<!-- generated from comm_cost_darwin-arm64_20261207T183459Z.csv -->
