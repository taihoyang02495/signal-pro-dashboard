# Technical v3 - amendment H4: hold for the long trend, trim before a 20% fall, add back, full exit

Committed 2027-01-02 before any H4 run. Owner request 2027-01-02: stay in the long trend, cut weight or leave before the position is
20% below its high, come back on recovery, have a full-exit rule, keep it simple, any indicator. He accepts a lower return than
buy-and-hold; the goal is risk and volatility control. post_test = 1, **paper only, same TEST window**.

## Set-up
Each stock is a sleeve whose weight is 100%, 50% or 0% (vol rules: steps of 25%); the rest is cash at 0%. Signal at close, trade at the
next open, costs as H1. Data and names as H1 (survivorship-biased). Stocks = index members at the start of each period, held to its end.
Judged on **books of 10 random stocks** (200 books per market and period, no rebalancing between sleeves) and on single stocks.

## 18 rules, each checked daily or only at the week's last close = 36 x 3 markets = 108 trials, cumulative 867 + 108 = **975**
"A half + B half" = 50% while A is true plus 50% while B is true; full exit when neither is.
- price vs SMA: close > short half + close > long half: 20/120, 50/120, 50/200, 20/200
- **badge** (the dashboard's 4 states): close > long half + short > long half: 10/60, 20/120, 50/200 (green 100%, yellow or gray 50%, red 0%)
- drawdown steps from the 252-session high close: -10% -> 50%, -20% -> 0%; back to 100% when close > SMA50, or > SMA120, after the cut
  (high restarts at re-entry)
- ATR: 3 ATR(20) below the highest close since entry -> 50%, 6 ATR -> 0%; back to 100% on a 20-session high close
- Donchian: half leaves on a 20-session low close and returns on a 20-session high; other half 55/55. And 55 / 120
- MACD(12,26) line > 0 half + close > SMA200 half | RSI14 (off below 40, on above 60) half + close > SMA120 half |
  Supertrend(10,3) half + close > SMA120 half | 3-month return > 0 half + 12-month return > 0 half
- volatility: weight = 25% / 60-session annualised volatility, capped at 100%, in 25% steps; and the same only while close > SMA200

## Choice and bar
Comparators: buy-and-hold of the same books, and **the same stocks at a constant weight equal to the rule's average weight**
(does timing beat simply owning less?).
Score = median book CAGR / |max drawdown|, averaged over 2010-18, 2019-22 and three markets; one rule for all. Among rules within 10% of
the best score, pick the one with the fewest weight changes per stock-year (simplicity).
TEST 2023-26 once for the pick and for badge 20/120 (already on the dashboard). Bar per market in TEST: median book MDD no worse than
-20%; CAGR/|MDD| above buy-and-hold; above the constant-weight book in at least 90% of books; DSR > 0.95 at 975 (all-stock book excess
over constant weight).

## Stated before the run
Every rule should cut drawdown against buy-and-hold. Few or none will beat constant weight clearly. Single-stock gaps (earnings) pass any stop.

## Amendment, after the 2010-22 grid and before TEST was opened
The registered pick is vol25, weekly check. It has no full exit and its 2010-22 median book drawdown was -28%, so it does not do what
the owner asked for. Two more rules are opened on TEST, chosen on 2010-22 only: **donch_55_120 weekly** (best-scoring family with a full
exit, fewest changes) and **vol25_200 weekly** (the only weekly rule with a full exit whose median book drawdown was within -20%).
badge_20_120 is opened with the weekly check. Extra looks add no new configurations to the 108.
