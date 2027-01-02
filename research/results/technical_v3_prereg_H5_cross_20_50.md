# Technical v3 - amendment H5: enter on SMA20 > SMA120, leave on SMA20 < SMA50

Committed before the run. Owner's request, 2027-01-02. **Paper only: TEST 2023-26 was already seen.**

## Rule
- Buy: SMA20 crosses above SMA120 with the close above SMA120. Sell all: SMA20 crosses below SMA50. Close signal, next open fill.
- Completion by the analyst: if SMA20 is already below SMA50 at the entry, no cross-down can come, so SMA20 < SMA120 also sells all.
- No stop loss, no profit taking.
- 10 slots of 10% of equity, index members, random choice when signals exceed free slots, cash 0%, same costs and data as H1-H4.

## Grid: 5 variants x 3 markets = 15 trials, 990 cumulative
- `x50`: as above, bought at once, next entry only on a new 20/120 cross (literal reading, **primary**)
- `x50_re`: also buys again when SMA20 crosses back above SMA50 while above SMA120
- `x50_3`, `x50_re_3`: the same two with 1/3 first and 1/3 on each of up to two pullbacks
- `x120`: reference, sells on SMA20 < SMA120 instead

Periods 2010-18, 2019-22 (20 seeds each) and TEST (50 seeds) for all five, unscaled. No selection is made from the grid.

## Bar, per market in TEST, for the primary
Excess over random uptrend names bought on the same days with the same exit: CI low > 0 and DSR > 0.95 at 990; median MDD no worse
than -20%. CAGR, MDD and CAGR/|MDD| are shown beside the equal-weight index members. GOOGL, NVDA, Samsung Electronics, Hanmi Pharm and
TSMC are illustrations chosen with hindsight.
