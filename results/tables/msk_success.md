**msk reconstruction success vs biometric noise σ and PUF noise p_noise**

| Sweep | σ | p_noise | Recovered | Rate (%) | 95% CI (%) | Predicted (%) | Fail bio | Fail PUF | Fail ch_TA | Wrong s | BER bio (%) | BER PUF (%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| σ sweep | 0.0 | 0.03 | 1000/1000 | 100.00 | [99.62, 100.00] | 100.00 | 0 | 0 | 0 | 0 | 0.00 | 3.00 |
| σ sweep | 0.05 | 0.03 | 1000/1000 | 100.00 | [99.62, 100.00] | 100.00 | 0 | 0 | 0 | 0 | 1.62 | 2.97 |
| σ sweep | 0.1 | 0.03 | 1000/1000 | 100.00 | [99.62, 100.00] | 100.00 | 0 | 0 | 0 | 0 | 3.10 | 2.99 |
| σ sweep | 0.15 | 0.03 | 999/1000 | 99.90 | [99.44, 99.98] | 99.99 | 1 | 0 | 0 | 0 | 4.69 | 3.03 |
| σ sweep | 0.2 | 0.03 | 992/1000 | 99.20 | [98.43, 99.59] | 99.38 | 8 | 0 | 0 | 0 | 6.25 | 2.99 |
| σ sweep | 0.25 | 0.03 | 902/1000 | 90.20 | [88.20, 91.89] | 93.16 | 98 | 0 | 0 | 0 | 7.79 | 2.98 |
| σ sweep | 0.3 | 0.03 | 730/1000 | 73.00 | [70.16, 75.66] | 72.95 | 270 | 0 | 0 | 0 | 9.25 | 2.97 |
| σ sweep | 0.4 | 0.03 | 227/1000 | 22.70 | [20.21, 25.40] | 19.56 | 773 | 0 | 0 | 0 | 12.09 | 3.01 |
| σ sweep | 0.5 | 0.03 | 33/1000 | 3.30 | [2.36, 4.60] | 1.97 | 967 | 0 | 0 | 0 | 14.82 | 3.00 |
| p_noise sweep | 0.1 | 0.0 | 1000/1000 | 100.00 | [99.62, 100.00] | 100.00 | 0 | 0 | 0 | 0 | 3.15 | 0.00 |
| p_noise sweep | 0.1 | 0.01 | 1000/1000 | 100.00 | [99.62, 100.00] | 100.00 | 0 | 0 | 0 | 0 | 3.19 | 1.01 |
| p_noise sweep | 0.1 | 0.03 | 1000/1000 | 100.00 | [99.62, 100.00] | 100.00 | 0 | 0 | 0 | 0 | 3.15 | 3.02 |
| p_noise sweep | 0.1 | 0.05 | 998/1000 | 99.80 | [99.27, 99.95] | 99.85 | 0 | 2 | 0 | 0 | 3.13 | 4.99 |
| p_noise sweep | 0.1 | 0.08 | 670/1000 | 67.00 | [64.03, 69.84] | 67.02 | 0 | 330 | 0 | 0 | 3.20 | 7.98 |
| p_noise sweep | 0.1 | 0.1 | 153/1000 | 15.30 | [13.20, 17.66] | 14.85 | 0 | 847 | 0 | 0 | 3.17 | 10.00 |
| p_noise sweep | 0.1 | 0.15 | 0/1000 | 0.00 | [0.00, 0.38] | 0.00 | 0 | 1000 | 0 | 0 | 3.20 | 15.21 |

_Each trial: fresh enrolment (person, token, PUF device, s), then one recovery (RG2 path)._
_Predicted: binomial approximation, template bit flips with probability arctan(σ)/π and PUF bits against the majority-vote reference; template errors are over-dispersed, so the biometric stage fails more often than predicted at large σ._
_95% CI: Wilson score interval. BER: mean bit-error rate of one extra reading per trial._
_Rows come from several runs: msk_rates_darwin-arm64_20261208T084157Z.csv: p_noise sweep; msk_rates_darwin-arm64_20261208T090226Z.csv: sigma sweep._

<!-- generated from msk_rates_darwin-arm64_20261208T084157Z.csv, msk_rates_darwin-arm64_20261208T090226Z.csv -->
