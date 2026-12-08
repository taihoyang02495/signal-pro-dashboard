# Technical v3 — amendment C1: US daily momentum / trend candidates (Yahoo data)

Committed 2026-12-08 before any C1 data is downloaded or run. TY chose (decision card, 2026-12-08):
"Yahoo만으로 지금 전부" — run TRAIN/VAL/TEST now on Yahoo daily data. Intent (TY): the technical layer
goes INTO the screen (not display-only); look for momentum/trend rules with a high hit ratio.

## Known biases, stated before the run
1. **Survivorship.** Yahoo serves few delisted names, so the universe = historical S&P 500 members that still
   trade (or traded under the same symbol). Results are biased upward; coverage is reported per run.
2. **Re-used tickers.** A symbol may now belong to another company. Guard: keep a name only if Yahoo adjusted
   monthly returns match Bloomberg TOT_RETURN monthly returns (corr >= 0.90 and median |diff| <= 1%, >= 24 months).
3. **TEST window 2023-26 already seen** for US monthly momentum (A1/B1). The daily rules below were never run on it.
4. Yahoo adjusted prices (auto_adjust) are not Bloomberg; Bloomberg-first rule is waived here by TY's choice.

## Mechanics
Signal at each week's last close; trade at the next week's first open (Yahoo adjusted open); weekly rebalance;
equal weight; costs research/harness/costs.py + 10bp slippage per side. Membership = last completed month-end list.

## Candidates (8 trials; cumulative for DSR = 170)
| rule | BUY (all also require index member) | SELL / exit |
|---|---|---|
| ma20_120 | close > MA20 > MA120 | close < MA120 or MA20 < MA120 |
| gcross | MA20 crossed above MA120 in the last 5 sessions, close > MA20 | MA20 < MA120 |
| hi52 | close >= 95% of 252d high, close > MA120 | close < 85% of 252d high or < MA120 |
| donchian | close > prior 20d high, MA20 > MA120 | close < prior 20d low or MA20 < MA120 |
| dual_mom | 12-1 mom top 20%, 20d return > 0, close > MA120 | mom pct < 50% or close < MA120 |
| ma_vol | ma20_120 + 20d/60d traded value > 1 | as ma20_120 |
| pullback | close > MA120, MA20 > MA120, 5d return bottom 20% | as ma20_120 |
| mom_hi52 | 12-1 mom top 20%, close >= 90% of 252d high | mom pct < 50% or close < MA120 |
Baseline COMMON (daily form): 12-1 top 20% + close > MA200; exit mom pct < 50% or < MA200.

## Choice and bar (unchanged)
TRAIN 2010-18 choice: best IR vs random, or fewer indicators within 1 SE. VAL 2019-22, TEST 2023-01..2026-11 once.
Bar on TEST: CI-lo > 0 vs random; >= 2 of 3 rate regimes; DSR > 0.95 at 170 trials; beat COMMON by > 1 SE; CMP no-harm (separate).
**Hit ratio is reported, not a gate**: per trade after costs, absolute and vs equal-weight members over the
same weeks, with average win, average loss, payoff ratio and expectancy. A high hit ratio with negative
expectancy is a fail.
