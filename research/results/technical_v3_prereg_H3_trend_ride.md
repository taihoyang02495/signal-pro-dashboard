# Technical v3 - amendment H3: ride the long trend, block drawdown, keep the gain, seek more upside; other SMA lengths

Committed 2027-01-02 before any H3 run. Owner request 2027-01-02. post_test = 1, **paper only, same TEST window**.
Data, universe, costs, fills, 10 slots, no leverage, random priority: as H1/H2. Buying as TY fixed it, with S = short and L = long SMA:
1/3 when S crosses above L (close > L); up to 2 more parts when close recovers above S while S > L and close > L.
Re-entry allowed on a recovery signal while S has stayed above L. Initial stop 15% below average cost.

## Grid: 11 x 7 x 2 x 3 markets = 462 trials, cumulative 405 + 462 = **867**
- **SMA (S/L):** 10/60, 20/60, 10/120, 20/120, 50/120, 10/200, 20/200, 50/200, 10/250, 20/250, 50/250
- **Structure:** trail30 (all out 30% below highest close) | runner3 (1/3 at +30%, 1/3 when half the peak gain is lost, rest S < L) |
  mix (1/3 at +30%, rest trail30) | **floor** (trail30, and once the trade has been +30%: all out when 2/3 of the peak profit is lost) |
  floordead (floor rule, S < L instead of trail30) | **cycle** (floor; once up 20%, sell half on close < S and buy the same
  shares back on the next recovery signal) | **press** (floor; once up 30%, up to 2 extra parts on recovery signals)
- **Market filter:** off | on (no buying while the equal-weight member index is below its 200-session average)

## Choice and bar
Score = CAGR scaled to <= 20% max drawdown, 10 seeds, mean of 2010-18 and 2019-22 and of the three markets (one rule for all; H2
showed per-market picks fail). Pick each factor by its **average over the other factors**, not the best cell. Structures whose
share of +30% trades ending <= 0 exceeds 5% (average) are not eligible: the gain must be protected.
TEST once, 50 seeds: the pick, and the same structure and filter at 20/120 (if the pick has other lengths).
Controls and bar as H2 (random uptrend names CI-lo > 0; DSR > 0.95 at 867; CAGR above equal weight scaled by its own 2010-22
drawdown; MDD within -20%). Stability: Spearman of SMA and structure averages between the two periods and between markets.

## Stated before the run
SMA length will probably matter less than the exit structure, and neighbours should look alike. floor should fix the vanishing
+30% at small cost. Beating scaled equal weight is unlikely.
