# Technical v3 - H4 results: trim, re-enter, full exit as risk management

**Paper only, same TEST window (2023-26 already seen). Failed the pre-registered bar in 3/3 markets: adopt nothing.**
108 new trials, 975 cumulative. Deflated Sharpe at most 0.01.

## Hardest reading

- On average no rule beat simply holding a smaller constant weight. In the 2010-22 grid the best of 36 variants had the better CAGR/|MDD| in only 26% of books.
- The drawdown cut comes mostly from holding less stock on average, not from timing.
- No rule keeps a single stock within -20%: see median single-stock MDD below.

## TEST 2023-01..2026-11 (weekly check; medians of 200 random 10-stock books)

| market | rule | avg weight | changes/yr | CAGR | MDD | vol | books within -20% | single-stock MDD | constant weight CAGR / MDD | hold CAGR / MDD | beats constant | excess/yr (CI) | DSR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| US | vol25:W | 84.1% | 1.5 | 10.8% | -16.7% | 13.4% | 84.0% | -33.2% | 12.4% / -15.5% | 14.4% / -20.3% | 10.5% | -1.7% (-3.0%, -0.3%) | 0.00 |
| US | donch_55_120:W | 60.7% | 2.8 | 6.0% | -15.0% | 11.1% | 84.5% | -32.2% | 11.1% / -12.5% | 14.4% / -20.3% | 2.0% | -5.1% (-7.9%, -2.3%) | 0.00 |
| US | vol25_200:W | 52.1% | 5.5 | 4.6% | -12.0% | 8.9% | 98.0% | -29.5% | 9.6% / -9.9% | 14.4% / -20.3% | 2.0% | -5.2% (-7.4%, -2.5%) | 0.00 |
| US | badge_20_120:W | 59.5% | 8.1 | 4.6% | -14.9% | 10.9% | 86.5% | -33.0% | 10.8% / -12.6% | 14.4% / -20.3% | 6.0% | -5.4% (-8.5%, -2.3%) | 0.00 |
| KR | vol25:W | 65.5% | 1.8 | 12.4% | -17.9% | 15.3% | 72.5% | -35.4% | 9.8% / -25.6% | 13.7% / -45.2% | 98.5% | 1.7% (-1.3%, 4.8%) | 0.01 |
| KR | donch_55_120:W | 55.5% | 2.6 | 7.2% | -32.1% | 21.8% | 2.0% | -44.9% | 12.0% / -26.8% | 13.7% / -45.2% | 8.0% | -3.4% (-7.4%, 2.0%) | 0.00 |
| KR | vol25_200:W | 32.1% | 5.4 | 5.5% | -11.6% | 10.0% | 99.5% | -26.5% | 7.4% / -13.5% | 13.7% / -45.2% | 42.5% | -1.6% (-3.8%, 1.8%) | 0.00 |
| KR | badge_20_120:W | 52.5% | 7.8 | 7.7% | -27.5% | 20.9% | 4.0% | -46.6% | 11.2% / -25.5% | 13.7% / -45.2% | 22.5% | -2.9% (-7.6%, 3.3%) | 0.00 |
| TW | vol25:W | 76.3% | 1.7 | 17.8% | -23.1% | 15.8% | 16.5% | -34.2% | 19.3% / -22.9% | 30.6% / -37.0% | 39.0% | -1.2% (-3.8%, 1.3%) | 0.00 |
| TW | donch_55_120:W | 63.1% | 2.4 | 20.4% | -27.9% | 21.7% | 12.5% | -38.2% | 22.8% / -25.3% | 30.6% / -37.0% | 23.0% | -1.7% (-3.9%, 2.4%) | 0.00 |
| TW | vol25_200:W | 45.1% | 4.9 | 11.3% | -13.7% | 10.6% | 96.0% | -28.0% | 14.0% / -14.6% | 30.6% / -37.0% | 26.0% | -2.2% (-4.5%, 1.5%) | 0.00 |
| TW | badge_20_120:W | 60.3% | 7.6 | 19.1% | -26.6% | 21.0% | 16.0% | -41.3% | 21.5% / -23.6% | 30.6% / -37.0% | 19.5% | -1.8% (-6.0%, 3.4%) | 0.00 |

Hold CAGR/|MDD| in the single-market columns is the same set of books without any rule.

## 2010-22 grid (mean of 2 periods x 3 markets)

| rule | check | avg weight | changes/yr | CAGR | MDD | books within -20% | constant CAGR / MDD | CAGR/MDD | beats constant |
|---|---|---|---|---|---|---|---|---|---|
| vol25 | D | 80.9% | 1.7 | 6.1% | -27.7% | 12.9% | 7.9% / -28.1% | 0.26 | 26.0% |
| vol25 | W | 80.5% | 1.5 | 5.8% | -28.4% | 13.1% | 7.9% / -28.0% | 0.24 | 24.2% |
| donch_55_120 | D | 55.6% | 4.1 | 4.1% | -21.7% | 45.2% | 6.8% / -20.4% | 0.23 | 21.4% |
| badge_50_200 | W | 56.8% | 5.4 | 4.3% | -23.6% | 30.3% | 7.3% / -20.5% | 0.22 | 14.9% |
| donch_55_120 | W | 56.9% | 2.6 | 4.1% | -22.7% | 36.2% | 7.2% / -20.7% | 0.22 | 14.7% |
| atr_3_6 | D | 68.0% | 9.7 | 4.3% | -26.2% | 26.9% | 7.3% / -24.8% | 0.21 | 19.8% |
| vol25_200 | W | 45.7% | 4.9 | 3.1% | -16.1% | 84.7% | 6.0% / -15.6% | 0.21 | 13.7% |
| dd_50 | D | 79.5% | 7.5 | 4.3% | -28.7% | 17.2% | 8.3% / -28.3% | 0.19 | 14.3% |
| dd_50 | W | 78.1% | 5.7 | 4.4% | -27.7% | 15.4% | 8.3% / -27.6% | 0.19 | 10.4% |
| mom_3_12 | W | 57.6% | 9.0 | 3.6% | -23.0% | 33.7% | 7.2% / -20.8% | 0.19 | 8.1% |
| badge_50_200 | D | 56.8% | 10.1 | 3.7% | -24.7% | 28.7% | 7.3% / -20.5% | 0.19 | 13.2% |
| dd_120 | W | 71.4% | 5.1 | 3.9% | -26.3% | 20.2% | 8.1% / -25.3% | 0.18 | 8.9% |
| atr_3_6 | W | 61.0% | 6.8 | 3.6% | -23.9% | 34.2% | 6.9% / -22.4% | 0.18 | 13.3% |
| donch_20_55 | W | 55.1% | 6.2 | 3.2% | -22.5% | 41.1% | 6.6% / -20.3% | 0.18 | 10.8% |
| dd_120 | D | 73.5% | 6.8 | 3.8% | -27.5% | 21.1% | 8.2% / -26.1% | 0.18 | 10.7% |
| donch_20_55 | D | 54.3% | 11.2 | 3.2% | -22.4% | 42.2% | 6.3% / -20.1% | 0.17 | 16.2% |
| macd_200 | W | 55.7% | 10.4 | 3.2% | -22.8% | 39.8% | 6.8% / -20.2% | 0.17 | 11.4% |
| badge_20_120 | W | 55.6% | 7.7 | 3.0% | -23.7% | 31.4% | 6.9% / -20.3% | 0.16 | 12.1% |
| super_120 | W | 54.6% | 10.8 | 2.9% | -22.5% | 41.1% | 6.5% / -20.1% | 0.16 | 12.8% |
| macd_200 | D | 55.7% | 16.8 | 2.6% | -24.3% | 37.6% | 6.8% / -20.2% | 0.15 | 11.7% |
| vol25_200 | D | 45.8% | 9.7 | 2.2% | -17.8% | 71.7% | 6.0% / -15.6% | 0.15 | 9.9% |
| px_50_200 | W | 55.6% | 11.5 | 2.7% | -23.2% | 37.3% | 6.8% / -20.2% | 0.14 | 8.8% |
| rsi_120 | W | 55.3% | 8.1 | 2.5% | -24.1% | 35.5% | 6.7% / -20.3% | 0.14 | 7.8% |
| badge_20_120 | D | 55.7% | 14.4 | 2.3% | -25.3% | 32.6% | 6.9% / -20.3% | 0.14 | 9.2% |
| px_20_200 | W | 55.0% | 16.8 | 2.3% | -23.8% | 41.9% | 6.7% / -20.1% | 0.13 | 10.8% |
| super_120 | D | 54.6% | 17.6 | 2.0% | -24.9% | 36.2% | 6.5% / -20.1% | 0.13 | 9.6% |
| px_50_120 | W | 55.0% | 12.0 | 2.1% | -24.3% | 33.3% | 6.7% / -20.2% | 0.11 | 7.2% |
| badge_10_60 | W | 54.8% | 11.1 | 2.1% | -24.5% | 30.0% | 6.5% / -20.2% | 0.11 | 6.9% |
| px_20_120 | W | 54.5% | 17.4 | 1.7% | -24.8% | 38.0% | 6.5% / -20.1% | 0.11 | 7.8% |
| rsi_120 | D | 54.9% | 16.3 | 1.7% | -25.9% | 34.1% | 6.6% / -20.2% | 0.11 | 7.1% |
| mom_3_12 | D | 57.6% | 20.3 | 1.6% | -26.5% | 27.2% | 7.2% / -20.8% | 0.10 | 1.7% |
| badge_10_60 | D | 54.8% | 21.6 | 1.3% | -26.5% | 28.4% | 6.5% / -20.2% | 0.08 | 4.3% |
| px_50_200 | D | 55.6% | 25.6 | 0.8% | -27.7% | 30.9% | 6.8% / -20.2% | 0.07 | 4.7% |
| px_50_120 | D | 55.0% | 27.5 | 0.0% | -29.3% | 26.6% | 6.7% / -20.2% | 0.04 | 2.8% |
| px_20_200 | D | 55.1% | 36.8 | -0.6% | -31.3% | 24.7% | 6.7% / -20.1% | 0.02 | 4.3% |
| px_20_120 | D | 54.5% | 38.9 | -1.3% | -32.5% | 20.8% | 6.5% / -20.1% | -0.01 | 2.4% |

Hold: CAGR 8.9%, MDD -35.7%. Rank correlation of rules between the two periods 0.53. Weekly checks beat daily checks on average (0.17 vs 0.13).

## Single names, weekly check, 2010-01..2026-12-04 (hindsight picks, illustration only)

| name | hold | vol25 | donch_55_120 | vol25_200 | badge_20_120 |
|---|---|---|---|---|---|
| GOOGL | 18.9% / -44% | 17.0% / -33% | 7.9% / -39% | 11.8% / -30% | 9.3% / -30% |
| NVDA | 40.8% / -66% | 27.3% / -40% | 35.7% / -54% | 24.0% / -35% | 33.7% / -55% |
| Samsung Electronics | 18.5% / -52% | 14.0% / -41% | 13.7% / -48% | 9.2% / -46% | 12.2% / -43% |
| Hanmi Pharm (128940) | 13.4% / -70% | 9.1% / -52% | 13.8% / -63% | 6.9% / -47% | 6.6% / -77% |

## Data repair made after TEST was first opened

The first US TEST run showed vol25 at +23.4%/yr excess and DSR 1.00 while its books trailed the constant weight. Cause: BIGGQ (Big Lots after
bankruptcy), sub-cent OTC prices with daily moves up to +11,150%. Names out of the index and under $1 now go to cash in every version (US only;
also FRCB). The 2010-22 grid is unchanged to the last digit, so the choice of rules did not move. vol25 excess became -1.7%/yr, DSR 0.00.
H1-H3 market averages use index members only and do not include these prices.

## Not verified

- KR 000240 shows +353% on 2012-10-04 and US MRNA +177% on 2026-08-19 while index members; not checked against Bloomberg daily prices. Both hit all versions.
- Survivorship: part of the delisted names is missing, so absolute returns are too high. Cash earns 0%.
- The Donchian weights for GOOGL were re-derived independently and match on every day; the other rules were checked by unit tests only.
