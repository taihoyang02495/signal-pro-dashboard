# Technical v3 - H2 exit rules for "SMA20/120 cross + pullback adds": results (2027-01-02)

**FAILED the pre-registered bar in all 3 markets. Adopt nothing. Paper only, same TEST window.** Cumulative technical trials 405.
Prereg f59a08f, committed before the run. Data, universe, costs as H1 (Yahoo daily to 2026-12-04, survivorship-biased, cash 0%).

## TEST 2023-01..2026-11 (exposure scaled to 2010-22 drawdown; 50 seeds, medians)
| | exit | CAGR / MDD | unscaled | random uptrend names, same exit | EW members scaled | excess (95% CI) | DSR |
|---|---|---|---|---|---|---|---|
| US | trail30 (primary) | 6.1 / -15.1 | 6.8 / -16.8 | 9.8 | 7.1 / -9.2 | -3.8 (-10.5, +3.3) | 0.00 |
| KR | trail30 | 15.1 / -21.1 | 22.8 / -31.1 | 12.2 | 7.4 / -14.4 | +2.6 (-5.7, +11.8) | 0.01 |
| TW | trail30 | 15.1 / -20.0 | 16.3 / -21.6 | 14.7 | 18.6 / -21.3 | -0.9 (-9.8, +7.0) | 0.00 |
| US | trail40, re-entry (market pick) | 5.7 / -14.3 | 6.6 / -16.8 | 10.6 | 7.1 / -9.2 | -5.9 (-13.0, +1.7) | 0.00 |
| KR | ma120 (market pick) | -0.8 / -23.6 | -2.3 / -36.8 | 6.0 | 7.4 / -14.4 | -7.0 (-13.9, -0.6) | 0.00 |
| TW | atr10 (market pick) | 18.2 / -30.6 | 18.8 / -31.7 | 19.2 | 18.6 / -21.3 | -0.6 (-13.8, +14.2) | 0.00 |
Unscaled EW: US 13.9 / -17.8, KR 16.4 / -31.8, TW 27.4 / -29.9. Picking an exit per market did not help: the KR pick failed outright.

## 2010-22 (mean of the 2010-18 and 2019-22 books, unscaled CAGR / MDD, mean of 20 seeds)
| exit | US | KR | TW | 3-market mean CAGR | score | +30% trades that ended <= 0 |
|---|---|---|---|---|---|---|
| trail30 | 9.0 / -21.5 | 1.6 / -32.2 | 8.6 / -21.5 | 6.4 | 6.0 | 20% |
| ma120 + re-entry | 7.5 / -18.4 | 1.7 / -36.9 | 8.2 / -22.1 | 5.8 | 5.4 | 11% |
| dead + re-entry | 7.5 / -21.9 | 1.7 / -43.5 | 8.9 / -22.8 | 6.0 | 5.3 | 11% |
| runner3 + re-entry | 7.9 / -18.5 | 1.4 / -36.6 | 7.5 / -20.9 | 5.6 | 5.3 | 0% |
| ladder3 + re-entry | 7.7 / -17.9 | 0.9 / -34.7 | 6.8 / -19.7 | 5.2 | 5.1 | 0.4% |
| none (15% initial stop only) | 9.6 / -24.3 | 1.2 / -52.1 | 7.2 / -28.0 | 6.0 | 4.9 | 33% |
| lock3 + re-entry | 7.7 / -16.7 | 0.0 / -35.7 | 4.8 / -19.9 | 4.2 | 4.1 | 0% |
| EW members | 13.6 / -30.8 | 3.8 / -37.1 | 10.5 / -28.8 | 9.3 | 6.7 | |

- Ranking is unstable: Spearman of the 26 cells, 2010-18 vs 2019-22: US -0.32, KR -0.40, TW +0.01. trail30 scored 7.9 then 4.2;
  runner3 + re-entry 5.0 then 5.7. Differences of ~1 point are noise.
- GOOGL alone since 2010 (hindsight choice): hold 18.8%/yr, MDD -44%; trail30 15.5%, -33% (5 trades); runner3 + re-entry 7.1%, -35%; ma120 0.5%, -37%.
- 128940.KS alone: hold 13.4%, -70%; trail30 4.6%, -79%; dead + re-entry 8.1%, -74%.

## Check
GOOGL trail30 trades re-derived with a separate loop: 5 of 5 entry and exit dates match. tests/test_tech_v3_exits.py.
runner3 was not opened on TEST.
