# Technical v3, monthly (amendment A1) — results, run 2 (2026-12-08)

**Below bar in all three markets: adopt nothing.** Cumulative trials 152 (DSR basis); TEST opened once.
Source: Mac INVESTMENTS/signal-pro/tech_v3_results/summary.json (run 2; run 1 crashed on loading, no results).
Excess = annualised vs size/duration-matched random books from the same members (50 seeds), after costs.

| market | chosen on TRAIN | TRAIN ex / IR | VAL ex / IR | TEST ex (CI) / IR / DSR | COMMON TEST ex / IR | gates |
|---|---|---|---|---|---|---|
| US | mom12_1 top20 ma10m (= COMMON) | +0.1% / 0.01 | -3.1% / -0.33 | +2.7% (-2.7, +12.1) / 0.29 / 0.02 | same | CI x, regimes ok, DSR x, beat COMMON x |
| KR | mom12_3 top20 ma2m vol (~13 names) | +11.7% / 0.66 | +9.5% / 0.44 | +1.2% (-28.5, +34.4) / 0.04 / 0.005 | +8.2% / 0.46 (VAL -2.4%) | all x |
| TW | hi52 top20 ma6m | +8.2% / 1.09 | +0.5% / 0.06 | +9.7% (-6.5, +25.7) / 0.67 / 0.08 | +12.5% / 0.61 (VAL +6.6%) | CI x, regimes ok, DSR x, beat COMMON x |

Gate 5 (CMP no-harm) not run. Regime splits of 46 TEST months are small samples.
Limits: month-end data only (20d MA, weekly timing, TW limit-up untested); delisted names earn 0 the month after.

## B1 (US-only candidates, 10 trials, cumulative 162) — 2026-12-08
**Below bar: adopt nothing.** TEST window was already seen for US (not clean out-of-sample).
TRAIN best rev1+ma10m IR 0.33 (CI-lo -1.4%); chosen (fewest indicators within 1 SE) mom12_1 no trend filter:
TRAIN +0.9% IR 0.18 | VAL -3.0% IR -0.38 (below all 50 random books) | TEST +3.1% (CI -1.0, +10.6) IR 0.41 DSR 0.035.
52w high, 6-1 momentum and MA distance were all ~0 or negative in TRAIN. Books hold ~115-176 names (enter top 20%, exit below median).
Source: Mac signal-pro/tech_v3_results/summary_B1.json.
