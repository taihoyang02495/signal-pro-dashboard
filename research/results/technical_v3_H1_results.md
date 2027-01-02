# Technical v3 - H1 SMA20/120 trading strategy: results (2027-01-02)

**FAILED the pre-registered bar in all 3 markets. Adopt nothing. Paper only, same TEST window.** Cumulative technical trials 327.
Prereg 03203d7 (committed before the run). Yahoo daily adjusted to 2026-12-04, historical index members that Yahoo still serves
(average 404 US / 187 KR / 140 TW), survivorship-biased. Costs included, cash 0%. Medians of 50 seeds; exposure scale fixed on TRAIN.

| TEST 2023-01..2026-11 | rule picked on TRAIN | CAGR | MDD | random uptrend names, same exits | EW members, scaled to -20% TRAIN MDD | excess vs random (95% CI) | DSR |
|---|---|---|---|---|---|---|---|
| US | pullback / one / ma120 | 3.5% | -23.4% | 5.0% | 12.7% (MDD -16.3%) | -1.8% (-5.3, +1.3) | 0.00 |
| KR | breakout / dip / ma120 | 2.4% | -19.1% | 5.2% | 12.5% (MDD -24.1%) | -3.0% (-9.7, +3.6) | 0.00 |
| TW | breakout / one / lock3 | 24.2% | -20.4% | 23.4% | 19.3% (MDD -22.0%) | +0.6% (-7.9, +8.6) | 0.00 |

VAL 2019-22 CAGR: US 9.6 vs EW 13.1; KR -1.1 vs 2.7; TW 10.9 vs 11.9. MDD -29.8 / -25.4 / -36.1%: the -20% limit broke in all three.

## TRAIN 2010-18, average score (CAGR at <= 20% MDD) of each factor
| | pullback | breakout | cross | one | strength | dip | ma20 | ma120 | trend3 | lock3 |
|---|---|---|---|---|---|---|---|---|---|---|
| US | 4.5 | 3.0 | 3.8 | 4.6 | 4.2 | 2.5 | -0.1 | 6.5 | 2.5 | 6.1 |
| KR | -0.3 | 4.6 | 1.0 | 1.7 | 1.7 | 1.7 | -2.2 | 3.9 | 1.8 | 3.4 |
| TW | 1.3 | 2.1 | 1.3 | 1.8 | 1.7 | 1.2 | -1.3 | 3.0 | 1.1 | 3.5 |

- Consistent in 3/3 markets: selling everything on an SMA20 break is the worst exit; ma120 and lock3 are close to each other.
- Entry differences did not survive: in TEST no trigger beat random uptrend names bought on the same days.
- +3 temporary names (TEST CAGR / MDD): US 3.9/-23.0 vs 3.5/-23.4; KR 1.3/-24.7 vs 2.4/-19.1; TW 27.7/-25.8 vs 24.2/-20.4.
- lock3: no trade with a peak gain >= 30% ended at a loss (TRAIN 3/3 markets; TW VAL and TEST). ma120 in KR: 11% TRAIN, 14% TEST.
- Base rate since 2010 (member bought every 21 sessions; reached +30% within 126 sessions): back to <= 0 within 126 sessions
  after that in 16% US / 28% KR / 22% TW.
- Single names since 2010 (illustration, hindsight choice): GOOGL with the US rule 3.1%/yr, MDD -38% (44 trades, 25% winners) vs hold 18.8%, -44%.
  128940.KS with the KR rule -0.3%, -25% (5 trades) vs hold 13.4%, -70%.

## Check
GOOGL entry and exit dates re-derived with a separate loop: 44 of 44 trades match. tests/test_tech_v3_trading.py covers fills, stop, scaling, lock.

## Owner-constrained version (3 buys, 3 sells), TRAIN evidence only; its VAL/TEST were not opened
strength + lock3: US pullback 7.1% CAGR / -17.2% MDD; KR breakout 8.0% / -29.2% (5.6% when scaled to -20%); TW breakout 2.9% / -19.2%.
