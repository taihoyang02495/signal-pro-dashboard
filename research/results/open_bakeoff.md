# Weekly screen — open-execution bake-off

run `20260915T000945Z-30635b0` · markets ['US', 'KR', 'TW'] · TRAIN ('2018-06-01', '2026-01-01') · TEST ('2026-01-22', '2026-09-14') · slip x1.0 · floor 2% ADV · n_perm 200

## Verdict: **SHIP NOTHING**

Gate text: research/results/weekly_screen_prereg.md (committed before this code). TEST is looked at once; this run id is the look.

| condition | pass | detail |
|---|:--:|---|
| B1 | ✅ | win 0.612 [0.545,0.676] n=209 |
| B2 | ✅ | Sharpe +1.83 [-0.45,+4.29] |
| B3 | ❌ | DD TEST -13.7% / TRAIN -24.8% |
| E1 | ❌ | vs RANDOM daily +0.00004 [-0.00241,+0.00232] |
| E2 | ❌ | vs index o2o -0.00048 [-0.00295,+0.00208] |
| E3 | ❌ | Sharpe +1.83 vs null 95th pct +2.15 (n_perm=200) |
| E4 | ❌ | skip1: vs RANDOM [-0.00325,+0.00169]; mid: vs RANDOM [-0.00284,+0.00215] |
| E5 | ❌ | slip2: vsRANDOM lo -0.00268, vsIndex lo -0.00319; floor1: vsRANDOM lo -0.00246, vsIndex lo -0.00278 |
| E6 | ❌ | null mean win 0.486, mean Sharpe +0.73 |
| E7 | ❌ | DSR 0.507; primary null-p 0.104; BH keeps primary: False |
| E8 | ❌ | US: bear mean +0.00036 over 418 days; KR: bear mean -0.00081 over 837 days; TW: bear mean -0.00112 over 439 days | TEST bear days {'US': 13, 'KR': 2, 'TW': 0} |
| E9 | ✅ | fills at <=2% ADV: 1.000; share of dates with >= 30 eligible: US 1.00, KR 1.00, TW 1.00 |
| E10 | ❌ | quality US ix 0.000/names 0.007, KR ix 0.001/names 0.047, TW ix 0.000/names 0.083 | freshness US 2026-09-11 (1 td), KR 2026-09-14 (0 td), TW 2026-09-14 (0 td) |

## Data

| market | cache max date | stale (td) | index bad | names bad | bear days TRAIN / TEST | dates with >=30 eligible |
|---|---|---:|---:|---:|---|---:|
| US | 2026-09-11 | 1 | 0.000 | 0.007 | 418 / 13 | 1.00 |
| KR | 2026-09-14 | 0 | 0.001 | 0.047 | 837 / 2 | 1.00 |
| TW | 2026-09-14 | 0 | 0.000 | 0.083 | 439 / 0 | 1.00 |

## TRAIN — books

| arm | window | variant | trades | net win [CI] | Sharpe | max DD | mean net | hold | exposure | cost/yr |
|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| R | TRAIN | base | 2452 | 0.555 [0.535,0.574] | +0.40 | -24.8% | +0.0023 | 6.7 | 0.87 | 17.87% |
| R | TRAIN | fixed5 | 3129 | 0.491 [0.473,0.508] | +0.07 | -39.7% | +0.0003 | 5.0 | 0.83 | 22.67% |
| R | TRAIN | floor1 | 2452 | 0.552 [0.532,0.572] | +0.48 | -32.9% | +0.0029 | 6.7 | 0.87 | 16.75% |
| R | TRAIN | mid | 2428 | 0.554 [0.535,0.574] | +0.56 | -22.8% | +0.0033 | 6.8 | 0.87 | 17.89% |
| R | TRAIN | nohedge | 2452 | 0.555 [0.535,0.574] | +0.38 | -42.1% | +0.0023 | 6.7 | 0.87 | 17.87% |
| R | TRAIN | pit | 2413 | 0.545 [0.525,0.565] | +0.22 | -34.3% | +0.0012 | 6.8 | 0.87 | 17.12% |
| R | TRAIN | skip1 | 2159 | 0.558 [0.537,0.579] | +0.46 | -21.4% | +0.0024 | 6.7 | 0.77 | 15.76% |
| R | TRAIN | slip2 | 2452 | 0.535 [0.515,0.555] | +0.01 | -43.1% | -0.0002 | 6.7 | 0.87 | 25.64% |
| R | TRAIN | slip4 | 2452 | 0.497 [0.477,0.517] | -0.46 | -100.7% | -0.0052 | 6.7 | 0.87 | 41.11% |
| RANDOM | TRAIN | base | 2448 | 0.535 [0.515,0.555] | +0.12 | -44.0% | +0.0002 | 6.7 | 0.87 | 16.24% |
| RV | TRAIN | base | 2231 | 0.531 [0.510,0.552] | +0.17 | -37.0% | +0.0004 | 7.4 | 0.88 | 16.12% |
| V | TRAIN | base | 2188 | 0.474 [0.453,0.495] | -0.02 | -37.6% | -0.0008 | 7.6 | 0.88 | 14.53% |

### TRAIN — single-market books (multiplicity cells)

| arm | window | variant | trades | net win [CI] | Sharpe | max DD | mean net | hold | exposure | cost/yr |
|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| R | TRAIN | only:KR | 1445 | 0.529 [0.504,0.555] | -0.00 | -49.0% | -0.0003 | 6.7 | 0.52 | 15.49% |
| R | TRAIN | only:TW | 1453 | 0.522 [0.497,0.548] | -0.19 | -48.0% | -0.0017 | 6.6 | 0.52 | 16.91% |
| R | TRAIN | only:US | 1493 | 0.573 [0.547,0.598] | +0.92 | -17.4% | +0.0062 | 6.7 | 0.52 | 5.92% |
| RV | TRAIN | only:KR | 1330 | 0.496 [0.469,0.523] | -0.02 | -54.1% | -0.0006 | 7.4 | 0.52 | 14.15% |
| RV | TRAIN | only:TW | 1310 | 0.498 [0.471,0.526] | +0.03 | -32.6% | -0.0001 | 7.5 | 0.53 | 15.22% |
| RV | TRAIN | only:US | 1352 | 0.567 [0.540,0.593] | +0.27 | -21.6% | +0.0011 | 7.5 | 0.53 | 5.28% |
| V | TRAIN | only:KR | 1333 | 0.404 [0.378,0.431] | +0.28 | -98.7% | -0.0059 | 7.4 | 0.53 | 13.65% |
| V | TRAIN | only:TW | 1336 | 0.396 [0.370,0.422] | -0.71 | -74.8% | -0.0049 | 7.3 | 0.52 | 15.24% |
| V | TRAIN | only:US | 1347 | 0.499 [0.472,0.526] | +0.25 | -15.7% | +0.0007 | 7.5 | 0.53 | 5.14% |

## TEST — books

| arm | window | variant | trades | net win [CI] | Sharpe | max DD | mean net | hold | exposure | cost/yr |
|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| R | TEST | base | 209 | 0.612 [0.545,0.676] | +1.83 | -13.7% | +0.0155 | 6.4 | 0.87 | 18.69% |
| R | TEST | fixed5 | 260 | 0.515 [0.455,0.575] | +0.86 | -16.4% | +0.0063 | 5.0 | 0.83 | 22.79% |
| R | TEST | floor1 | 211 | 0.607 [0.539,0.670] | +1.86 | -14.5% | +0.0156 | 6.3 | 0.86 | 18.25% |
| R | TEST | mid | 204 | 0.574 [0.505,0.639] | +1.39 | -16.6% | +0.0122 | 6.6 | 0.86 | 17.84% |
| R | TEST | nohedge | 209 | 0.612 [0.545,0.676] | +1.80 | -14.5% | +0.0155 | 6.4 | 0.87 | 18.69% |
| R | TEST | pit | 199 | 0.583 [0.513,0.649] | +0.81 | -17.6% | +0.0071 | 6.7 | 0.87 | 16.52% |
| R | TEST | skip1 | 183 | 0.612 [0.540,0.680] | +1.08 | -15.5% | +0.0096 | 6.5 | 0.76 | 16.58% |
| R | TEST | slip2 | 209 | 0.603 [0.535,0.667] | +1.53 | -14.3% | +0.0129 | 6.4 | 0.87 | 27.03% |
| R | TEST | slip4 | 209 | 0.589 [0.521,0.653] | +0.91 | -15.6% | +0.0076 | 6.4 | 0.87 | 43.61% |
| RANDOM | TEST | base | 201 | 0.607 [0.538,0.672] | +2.28 | -8.2% | +0.0157 | 6.7 | 0.87 | 17.04% |
| RV | TEST | base | 189 | 0.550 [0.479,0.619] | +1.31 | -9.4% | +0.0136 | 7.1 | 0.88 | 17.43% |
| V | TEST | base | 181 | 0.486 [0.414,0.559] | +0.70 | -15.3% | +0.0046 | 7.5 | 0.88 | 15.47% |

### TEST — single-market books (multiplicity cells)

| arm | window | variant | trades | net win [CI] | Sharpe | max DD | mean net | hold | exposure | cost/yr |
|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| R | TEST | only:KR | 119 | 0.513 [0.424,0.601] | +0.59 | -21.1% | +0.0060 | 6.7 | 0.52 | 16.10% |
| R | TEST | only:TW | 117 | 0.590 [0.499,0.675] | +2.18 | -6.8% | +0.0240 | 6.8 | 0.52 | 15.97% |
| R | TEST | only:US | 125 | 0.632 [0.545,0.711] | +0.47 | -5.4% | +0.0054 | 6.5 | 0.52 | 5.76% |
| RV | TEST | only:KR | 113 | 0.540 [0.448,0.629] | +1.73 | -15.6% | +0.0251 | 7.1 | 0.52 | 15.30% |
| RV | TEST | only:TW | 106 | 0.557 [0.462,0.648] | +2.16 | -9.4% | +0.0288 | 7.5 | 0.53 | 14.70% |
| RV | TEST | only:US | 112 | 0.464 [0.375,0.556] | -0.43 | -16.7% | -0.0022 | 7.4 | 0.53 | 5.03% |
| V | TEST | only:KR | 111 | 0.468 [0.378,0.561] | -0.45 | -29.2% | -0.0135 | 7.3 | 0.53 | 14.83% |
| V | TEST | only:TW | 102 | 0.382 [0.294,0.479] | +0.19 | -9.8% | +0.0030 | 7.8 | 0.53 | 14.04% |
| V | TEST | only:US | 107 | 0.561 [0.466,0.651] | +2.67 | -4.3% | +0.0194 | 7.8 | 0.53 | 4.78% |

## Permutation null (score shuffled within each cross-section, full simulator)

- n = 200 · Sharpe mean +0.73, 95th pct +2.15, max +3.69
- win rate mean 0.486, 95th pct 0.539

## Reading this

- `ADVANCE` = the user's bar at the point estimate AND every edge condition. `EDGE BELOW BAR` = the edge conditions hold but the bar does not — a distinct, honest outcome; shadow proceeds. `SHIP NOTHING` = an edge condition failed. N/A is neither.
- TEST cannot confirm Sharpe 1.5 (SE ~1.25 at this length) or separate 60% from 55% (~600 trades). This run measures; the forward scorecard decides.
- Ledger: research/results/open_bakeoff_ledger.csv (append-only, keyed by run id).
