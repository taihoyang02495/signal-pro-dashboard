# Technical v3 — amendment F2: US trend-only rules (daily, Yahoo)

Committed 2026-12-08 before any F2 run. TY 2026-12-08: "추세신호 전략으로만 테스트하라". Owner-requested search
after six below-bar runs (post_test = 1); US TEST 2023-26 already viewed; a pass = paper-track candidate only.

## Rules (9; not repeating C1's ma20_120, gcross, donchian20, hi52). Absolute per-stock rules, index members only.
| rule | BUY | SELL |
|---|---|---|
| ma50_200 | close > MA50 > MA200 | MA50 < MA200 |
| gc50_200 | MA50 crossed above MA200 in last 5 sessions, close > MA50 | MA50 < MA200 |
| above200 | close > MA200 | close < MA200 (Faber 2007, stock level) |
| ma50_slope | MA50 above its level 20 sessions ago, close > MA50 | slope down or close < MA50 |
| turtle55 | close > prior 55d high | close < prior 20d low |
| tsmom12 | 12-1 return > 0 | <= 0 (Moskowitz, Ooi & Pedersen 2012, stock level) |
| chandelier | close > prior 20d high and > MA100 | close < 22d high close - 3 x ATR22 |
| boll_break | close > MA20 + 2 sd20 | close < MA20 |
| mkt_filter | equal-weight universe index > its MA200: hold all members | index < MA200 |
Weekly sampling, trade next week's first open, costs as before.

## Two questions, both pre-registered
1. **Selection** (as before): equal-weight book of held names vs size/duration-matched random books.
   TRAIN best IR -> VAL -> TEST once; bar: CI-lo > 0, 2 of 3 regimes, DSR > 0.95, beat COMMON by 1 SE.
2. **Timing / risk filter** (new; trend's documented effect is when to hold, which random books erase):
   each held name weighs 1/(index members), the rest is cash at 0%; compared with equal-weight buy-and-hold of
   all members. Chosen on TRAIN by Sharpe minus EW Sharpe. TEST bar: block-bootstrap 95% CI-lo of
   (Sharpe - EW Sharpe) > 0 AND max drawdown shallower than EW. Return, Sharpe, MDD, invested share reported.
Cumulative trials counted as 186 + 9 x 2 = **204**.

## Stated before the run
Selection: similar trend rules were ~0 in C1. Timing: likely lower return than EW (cash drag, missed rebounds such as
April 2020), likely shallower drawdown; Sharpe gain uncertain. Cash earns 0% here (understates the filter slightly).
