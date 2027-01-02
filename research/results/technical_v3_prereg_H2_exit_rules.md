# Technical v3 - amendment H2: which exit earns the most, given TY's buying rule

Committed 2027-01-02 before any H2 run. Owner request 2027-01-02: buy when SMA20 crosses above SMA120, buy 1-2 more times on
pullbacks, find the exit with the highest return. post_test = 1, **paper only, same TEST window** (2023-26 seen many times).
Data, universe, costs, next-open fills, 10 slots of 10%, no leverage, random priority among signals: as H1.

## Buying (fixed, TY's rule)
Part 1 (1/3 slot) when SMA20 crosses above SMA120 and close > SMA120. Parts 2 and 3 (1/3 each): close moves back above SMA20
from below, while SMA20 > SMA120 and close > SMA120. No buying after a partial sale.
Factor **re-entry**: off = a sold name returns only on a new cross; on = it may also return on a pullback signal while
SMA20 has stayed above SMA120 since it was sold.

## Exits (13). All have an initial stop: close 15% below average cost -> sell all (15% = Han, Zhou & Zhu headline level)
ma120: close < SMA120 | dead: SMA20 < SMA120 | slope: close < SMA120 and SMA120 below its level 20 sessions ago |
trail20, trail30, trail40: close that % below the highest close since entry | atr5, atr10: same in ATR(20) units |
lock3: 1/3 at +30%; once peak gain >= 20%, 1/3 when 1/3 of it is lost, rest when 1/2 is lost; or dead |
ladder3: 1/3 at +30%, 1/3 at +60%, rest dead | runner3: 1/3 at +30%, 1/3 when half of a peak gain >= 30% is lost, rest dead |
steps3: 1/3 on close < SMA120, 1/3 on trail30, rest dead | none: initial stop only (control)

## Choice and bar
13 x 2 x 3 markets = 78 trials, cumulative 327 + 78 = **405**.
Score per cell = CAGR after scaling exposure so that period's max drawdown is at most 20%, mean of 20 seeds, averaged over
2010-18 and 2019-22. Unscaled CAGR is reported beside it (TY: return first).
Primary pick = best (exit, re-entry) by score averaged over the three markets; secondary = best per market.
TEST 2023-26 once, for the primary pick and, where different, the market pick. Scale fixed on 2010-22.
Controls in TEST: random uptrend names bought on the same days with the same exit; equal-weight members scaled the same way.
Bar (each market): excess vs random CI-lo > 0; DSR > 0.95 at 405; CAGR above scaled equal weight; MDD no worse than -20%.
Stability reported: rank correlation of the 26 cells between 2010-18 and 2019-22.

## Stated before the run
Slow exits (dead, trail30/40, atr10) should earn more than fast ones and profit targets should cost return.
The entry is unlikely to beat random uptrend names (H1).
