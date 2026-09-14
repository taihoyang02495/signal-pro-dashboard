# Stage 0 — score-variant A/B

grid `extend_all.csv` — 53925 rows, 484 tickers
TRAIN < 2026-01-01 · TEST >= 2026-01-22 · entry_lag=1 · CAGR_CAP=100.0 · forward-return coverage 99.1%

Ranking is by REALIZED return over the next 13 cursors (~1 quarter), sampled every 4th cursor — the same construction as `replay_analysis.q1_snooping`, which is what the baselines below came from.

Baselines to beat: champion realized forward rank **6.2** of 12 (random 6.5); within-(ticker,cursor) score-vs-realized rho **0.064**.

## Realized forward rank (lower is better; random = 6.50)

| variant | split | n | mean rank | rho | top3 | bottom3 |
|---|---|---:|---:|---:|---:|---:|
| V0_shipped | train | 7974 | 6.385 | 0.0320 | 18.6% | 16.2% |
| V0_shipped | test | 2420 | 6.514 | 0.0149 | 16.8% | 17.1% |
| V1_dd_fixed | train | 7974 | 6.387 | 0.0222 | 17.8% | 15.5% |
| V1_dd_fixed | test | 2420 | 6.597 | 0.0069 | 15.7% | 17.4% |
| V2_dd_cagr | train | 7974 | 6.384 | 0.0220 | 17.8% | 15.4% |
| V2_dd_cagr | test | 2420 | 6.589 | 0.0075 | 15.8% | 17.2% |
| V3_sharpe | train | 7974 | 6.429 | 0.0127 | 15.8% | 14.1% |
| V3_sharpe | test | 2420 | 6.559 | 0.0024 | 14.3% | 14.8% |
| V4_calmar | train | 7974 | 6.513 | 0.0073 | 13.6% | 13.4% |
| V4_calmar | test | 2420 | 6.609 | -0.0035 | 11.4% | 13.2% |

## BUY index-relative hit @10d vs V0 (paired bootstrap)

`n<10` on either side is reported as UNEVALUABLE rather than as a failure: too few flips is an absence of evidence.

| variant | market | delta | CI-lo | CI-hi | n cand | n base |
|---|---|---:|---:|---:|---:|---:|
| V1_dd_fixed | KR | +0.0043 | -0.0882 | +0.0988 | 192 | 209 |
| V1_dd_fixed | TW | -0.0158 | -0.1078 | +0.0753 | 206 | 212 |
| V1_dd_fixed | US | +0.0052 | -0.0654 | +0.0812 | 382 | 382 |
| V2_dd_cagr | KR | +0.0065 | -0.0899 | +0.0980 | 191 | 209 |
| V2_dd_cagr | TW | -0.0158 | -0.1078 | +0.0753 | 206 | 212 |
| V2_dd_cagr | US | +0.0040 | -0.0640 | +0.0772 | 383 | 382 |
| V3_sharpe | KR | +0.0114 | -0.0906 | +0.1097 | 150 | 209 |
| V3_sharpe | TW | +0.0040 | -0.0914 | +0.0998 | 195 | 212 |
| V3_sharpe | US | -0.0084 | -0.0765 | +0.0670 | 333 | 382 |
| V4_calmar | KR | -0.0156 | -0.1156 | +0.0909 | 132 | 209 |
| V4_calmar | TW | -0.0091 | -0.1060 | +0.0927 | 165 | 212 |
| V4_calmar | US | +0.0083 | -0.0681 | +0.0871 | 280 | 382 |

## Verdict

V2 TEST mean rank **6.589**, rho **0.0075**.

**AMBIGUOUS** — report, claim nothing, do not gate Stage 1.

_The engine bug fixes ship regardless of this verdict; correctness is not contingent on improving a metric._
