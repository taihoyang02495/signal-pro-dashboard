# Monthly KR book — pre-registered bake-off (v2)

run `20260916T191304Z-a7df1e3` · WF ('2018-06-01', '2025-12-31') · TEST ('2026-01-22', '2026-09-16') · top_n 25 · hold cap 3 · block 21 · folds 8 (embargo 63d) · RANDOM seeds 50 · permutations 200

## Verdict: **SHIP NOTHING**

Gate text: research/results/monthly_kr_prereg.md. TEST is printed, never a pass condition.

| condition | pass | detail |
|---|:--:|---|
| W1 | ❌ | vs RANDOM_mean +0.00001 [-0.00035,+0.00035] (eff. blocks 90) |
| W2 | ❌ | vs KOSPI o2o -0.00032 [-0.00070,+0.00006] |
| W3 | ❌ | IR -0.58 [-1.29,+0.13]; folds IR>0: 3/8 -2.57 -1.02 +0.70 -0.19 -1.09 +0.36 +0.16 -1.72 |
| W4 | ❌ | IR -0.58 vs RANDOM 95th -0.17 (n=50) and permutation 95th -0.30 (n=200, mean -0.63) |
| W5 | ❌ | slip2: vsRANDOM lo -0.00042, vsKOSPI lo -0.00078; floor1: vsRANDOM lo -0.00031, vsKOSPI lo -0.00064 |
| W6 | ❌ | turnover/rebalance 0.55; cost/yr 4.54% |
| W7 | ❌ | DSR 0.004 over 11 pooled trials; BH over 40 (arm x fold) cells; primary permutation p 0.403; BH keeps primary: False |
| W8 | ✅ | bear days 933; mean excess on bear days +0.00017 |
| W9 | ✅ | fills <=2% ADV 1.000; dates with >= 100 eligible 1.00; delisted/forced exits 3 |
| W10 | ❌ | bad opens 0.097; coverage flows 1.00 fund 0.97; cache stale 0 td |
| TEST | N/A | (not a condition) vs RANDOM_mean +0.00094 [-0.00124,+0.00328]; IR vs KOSPI -0.85; rebalances 9 |

## WF — books

| arm | window | variant | rebalances | trades | net win | Sharpe | max DD | mean net | turnover/rb | cost/yr | avg hold (rb) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| COMPOSITE | WF | base | 91 | 1232 | 0.441 | +0.21 | -53.2% | +0.0022 | 0.55 | 4.54% | 1.8 |
| COMPOSITE | WF | floor1 | 91 | 1152 | 0.437 | +0.23 | -48.2% | +0.0030 | 0.51 | 4.15% | 1.9 |
| COMPOSITE | WF | hold1 | 91 | 2250 | 0.470 | -0.02 | -55.4% | -0.0021 | 1.00 | 8.15% | 1.0 |
| COMPOSITE | WF | holdNone | 91 | 963 | 0.426 | +0.24 | -52.8% | +0.0038 | 0.43 | 3.58% | 2.3 |
| COMPOSITE | WF | slip2 | 91 | 1232 | 0.428 | +0.11 | -54.4% | -0.0006 | 0.55 | 6.38% | 1.8 |
| COMPOSITE | WF | top20 | 91 | 1016 | 0.444 | +0.15 | -53.8% | +0.0010 | 0.56 | 4.73% | 1.8 |
| COMPOSITE | WF | top30 | 91 | 1436 | 0.437 | +0.16 | -52.0% | +0.0007 | 0.53 | 4.33% | 1.9 |
| FLOW | WF | base | 91 | 1578 | 0.409 | +0.09 | -59.6% | -0.0017 | 0.70 | 5.95% | 1.4 |
| LOWVOL | WF | base | 91 | 951 | 0.469 | +0.33 | -47.0% | +0.0074 | 0.42 | 3.44% | 2.3 |
| MOM | WF | base | 91 | 1167 | 0.433 | +0.38 | -55.8% | +0.0145 | 0.52 | 4.51% | 1.9 |
| VALUE | WF | base | 91 | 955 | 0.501 | +0.42 | -55.8% | +0.0128 | 0.42 | 3.64% | 2.3 |

RANDOM (50 seeds): win 0.452, Sharpe mean +0.16, IR mean -0.59 / 95th -0.17, max DD mean -56.2%

## TEST — books

| arm | window | variant | rebalances | trades | net win | Sharpe | max DD | mean net | turnover/rb | cost/yr | avg hold (rb) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| COMPOSITE | TEST | base | 9 | 88 | 0.500 | +0.70 | -18.6% | +0.0353 | 0.44 | 4.28% | 1.8 |
| COMPOSITE | TEST | floor1 | 9 | 84 | 0.548 | +1.32 | -19.3% | +0.0650 | 0.42 | 3.94% | 1.9 |
| COMPOSITE | TEST | hold1 | 9 | 175 | 0.480 | +0.31 | -23.7% | +0.0095 | 0.88 | 8.49% | 1.0 |
| COMPOSITE | TEST | holdNone | 9 | 75 | 0.520 | +0.79 | -18.6% | +0.0351 | 0.38 | 3.64% | 1.9 |
| COMPOSITE | TEST | slip2 | 9 | 88 | 0.500 | +0.62 | -18.8% | +0.0316 | 0.44 | 6.33% | 1.8 |
| COMPOSITE | TEST | top20 | 9 | 68 | 0.515 | +0.64 | -18.0% | +0.0346 | 0.43 | 4.12% | 1.8 |
| COMPOSITE | TEST | top30 | 9 | 107 | 0.505 | +0.76 | -17.8% | +0.0342 | 0.45 | 4.23% | 1.8 |
| FLOW | TEST | base | 9 | 123 | 0.463 | -0.16 | -42.9% | -0.0038 | 0.61 | 6.19% | 1.3 |
| LOWVOL | TEST | base | 9 | 75 | 0.427 | +0.47 | -16.8% | +0.0059 | 0.38 | 3.45% | 2.1 |
| MOM | TEST | base | 9 | 93 | 0.366 | -0.33 | -51.8% | -0.0554 | 0.47 | 4.31% | 1.7 |
| VALUE | TEST | base | 9 | 84 | 0.512 | +0.86 | -18.0% | +0.0369 | 0.42 | 4.37% | 1.9 |

RANDOM (50 seeds): win 0.427, Sharpe mean -0.09, IR mean -1.53 / 95th -0.95, max DD mean -36.0%

## Fold IRs (COMPOSITE vs KOSPI, walk-forward)

F1 -2.57 · F2 -1.02 · F3 +0.70 · F4 -0.19 · F5 -1.09 · F6 +0.36 · F7 +0.16 · F8 -1.72

## Permutation null (within-date score shuffles through the full simulator, n=200): IR mean -0.63, 95th -0.30, max +0.21

## Eligibility: 104 decision dates, 0 below 100 eligible; median eligible 280

## Reading this

- `ADVANCE TO SHADOW` = W1–W10 all pass. `EDGE UNCONFIRMED` = W4–W10 pass and W1/W2 point estimates > 0 but a CI includes 0 or fold consistency < 6/8 — paper shadow, no capital decision. `SHIP NOTHING` = a W4–W10 condition failed or W1/W2 ≤ 0.
- Detectable excess is ≈ 5–7%/yr at this sample; an IR below ~0.6 cannot clear W1–W3 whether or not it is real. Ledger: research/results/monthly_kr_ledger.csv.
