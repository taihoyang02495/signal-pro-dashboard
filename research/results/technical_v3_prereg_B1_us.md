# Technical v3 — amendment B1: US-only candidate set (monthly)

Committed 2026-12-08, after the A1 monthly result (adopt nothing) and **before** any B1 run.
Requested by TY 2026-12-08 ("미국만 ... 새 전략 후보로 재검증").

## Honest status of the test window
TEST 2023-01..2026-11 was already opened once today for US (12-1 momentum family, A1). B1 re-uses it,
so a B1 TEST number is **not a clean out-of-sample result**: we have seen how US momentum behaved there.
The new rank signals below were not run on any period before this commit. A pass is "candidate for
live paper tracking", not "adopt"; a clean test needs data after 2026-11 (paper track) or the weekly pull.

## Grid (10 trials, US S&P 500 historical members, month-end, top 20% by rank)
| rank signal | definition (month-end, known at t) | source |
|---|---|---|
| mom12_1 | TR(t-1)/TR(t-12) - 1 | Jegadeesh-Titman 1993 |
| mom6_1 | TR(t-1)/TR(t-6) - 1 | Jegadeesh-Titman 1993 |
| hi52 | PX(t) / max PX over last 12 month-ends | George-Hwang 2004 |
| rev1 | -(TR(t)/TR(t-1) - 1), last month's losers | Jegadeesh 1990 |
| ma_dist | PX(t) / 10-month average - 1 | Faber 2007 / Han-Zhou-Zhu 2016 |
Each with trend filter off, or on (price > 10-month average). Sell: below trend (if on), rank pct < 0.5, or not a member.

## Unchanged from A1
Splits, choice on TRAIN (best IR, fewer indicators within 1 SE), random books (20 seeds grid, 50 seeds VAL/TEST),
costs, regimes, the bar (CI-lo > 0, 2 of 3 regimes, DSR > 0.95, beat COMMON 12-1+10m by > 1 SE, CMP no-harm).
Deflated Sharpe uses **162** cumulative trials (152 + 10).

Run: `python3 tech_v3_monthly.py --markets US --grid B1 ...` -> summary_B1.json, US_B1_*.csv. Once.
