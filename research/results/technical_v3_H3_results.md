# Technical v3 - H3 trend riding with a profit floor, other SMA lengths: results (2027-01-02)

**FAILED the pre-registered bar in all 3 markets. Adopt nothing. Paper only, same TEST window.** Cumulative technical trials 867.
Prereg fe2c642, committed before the run. Data, universe, costs as H1/H2 (Yahoo daily to 2026-12-04, survivorship-biased, cash 0%).

Pick by the pre-registered rule: **SMA 10/60, floor, no market filter** (15% initial stop; trailing stop 30% below the highest close;
once the trade has been +30%, all out when 2/3 of the peak profit is lost; re-entry on recovery signals).

## TEST 2023-01..2026-11 (exposure scaled by 2010-22 drawdown, 50 seeds, medians, CAGR / MDD in %)
| | 10/60 floor | unscaled | 20/120 floor | random uptrend names, 10/60 floor | EW scaled | excess of 10/60 vs random (95% CI) | DSR |
|---|---|---|---|---|---|---|---|
| US | 7.7 / -13.3 | 8.7 / -14.9 | 4.6 / -16.2 | 8.4 | 9.9 / -12.8 | -1.6 (-9.0, +5.2) | 0.00 |
| KR | 7.6 / -20.3 | 12.6 / -34.2 | 8.0 / -20.3 | 8.2 | 10.0 / -19.3 | +0.7 (-5.2, +6.8) | 0.00 |
| TW | 15.3 / -22.9 | 16.4 / -24.4 | 14.6 / -19.7 | 12.2 | 19.0 / -21.6 | +2.3 (-6.8, +12.9) | 0.00 |
Unscaled EW: 13.9 / -17.8, 16.4 / -31.8, 27.4 / -29.9.

## 2010-22, averages over the other factors (score = CAGR at <= 20% MDD; 3 markets, 2 periods)
| structure | score | CAGR | MDD | +30% trades ending <= 0 | share of peak gain kept |
|---|---|---|---|---|---|
| trail30 | 5.8 | 6.6 | -26.5 | 21.5% (not eligible) | 46% |
| **floor** | 5.4 | 6.1 | -26.4 | 1.2% | 48% |
| mix | 5.2 | 5.6 | -22.9 | 0.5% | 56% |
| press | 5.1 | 5.9 | -27.1 | 1.1% | 40% |
| floordead | 4.3 | 4.9 | -26.0 | 1.5% | 49% |
| runner3 | 4.2 | 4.4 | -22.2 | 0.0% | 62% |
| cycle | 3.3 | 3.5 | -24.5 | 0.4% | 42% |

| SMA | 10/60 | 50/250 | 10/120 | 20/250 | 20/200 | 20/120 | 10/250 | 10/200 | 50/200 | 50/120 | 20/60 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| score | 5.8 | 5.6 | 5.6 | 5.0 | 4.8 | 4.7 | 4.4 | 4.3 | 4.3 | 4.0 | 3.9 |

- Structure ranking is fairly stable (Spearman between periods 0.57). **SMA ranking is not (-0.43)**: neighbours 10/60 and 20/60 are
  first and last, so the SMA choice is noise, as far as this data can tell.
- Market filter (no buying below the 200-session average): score 4.3 vs 5.2, MDD -23.9 vs -26.3. Costs more than it saves.
- Trading half out and back inside the trend (cycle) is the worst structure; extra parts after +30% (press) add nothing.
- 10/60 floor 2010-22: US 9.3 / -22.7, KR 4.1 / -36.6, TW 12.2 / -21.3; score 7.4 vs EW 6.7. Best of many cells, and TEST reversed it.
- GOOGL since 2010 (hindsight choice): 10/60 floor 18.3%/yr, MDD -34% (3 trades); 20/120 floor 15.5%, -33%; hold 18.8%, -44%.
- 128940.KS: 10/60 floor 0.8%, -86% (28 trades); 20/120 floor 3.4%, -83%; hold 13.4%, -70%. Sideways, jumpy names whipsaw.

## Check
GOOGL 20/120 floor trades re-derived with a separate loop: 5 of 5 match. tests/test_tech_v3_trend_ride.py.
