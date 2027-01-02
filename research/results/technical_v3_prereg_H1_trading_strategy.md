# Technical v3 - amendment H1: SMA20/120 trading strategy (entry x scaling x exit, per market)

Committed 2027-01-02 before any H1 run. Owner request 2027-01-02: return first, max drawdown -20%, all index members
(US / KR / TW), ~10 names, buy in ~3 parts, sell in ~3 parts, keep the long trend but stop a +30% gain going to zero.
post_test = 1: the 2023-26 TEST window was already viewed (US, KR, TW). **Paper only, same TEST window**: a pass can only
start a 12-month forward paper track; the live CMP is not touched.

## Data
Yahoo daily adjusted O/H/L/C cached 2026-12-08 (to 2026-12-04), names validated against Bloomberg monthly returns (C1, G1).
Members: last completed month-end list (SPX, KOSPI200, TAIEX top 150). Survivorship-biased (names Yahoo no longer serves
are missing), so absolute returns are overstated; comparisons use the same panel. Cash earns 0%.
Signal at close t, trade at open t+1. Costs: half of ROUND_TRIP_COST + slippage per side (costs.py, tech_v3.py).

## Common
Uptrend = close > SMA120, SMA20 > SMA120, SMA120 above its level 20 sessions ago. ATR = 20-session mean true range.
Initial stop for every variant: close < first entry price - 3 ATR (ATR at entry) -> sell all. Backstop: close < SMA120 -> sell all.
Slot = 10% of equity, max 10 names, no leverage, no second entry while held. Signals compete at random (seeds), because no ranking is assumed.

## Grid: 3 entries x 3 buying styles x 4 exits = 36 per market, 108 in total
- Entry: **pullback** (uptrend; closed below SMA20 within the last 10 sessions; closes back above SMA20 today) |
  **breakout** (uptrend; close above the prior 60-session high, that high at least 20 sessions old) |
  **cross** (SMA20 crosses above SMA120 today, close > SMA120)
- Buying: **one** (whole slot) | **strength** (1/3, then 1/3 at +1 ATR and +2 ATR above first entry) |
  **dip** (1/3, then 1/3 at -1 ATR and -2 ATR while close > SMA120). No adds after any sale.
- Exit: **ma20** (all on close < SMA20) | **ma120** (all on close < SMA120) |
  **trend3** (1/3 on close < SMA20; 1/3 on close < highest close - 3 ATR; rest on SMA120; a new entry signal buys the sold part back) |
  **lock3** (1/3 at +30%; once peak gain >= 20%: 1/3 when 1/3 of the peak gain is lost, rest when 1/2 is lost; SMA120 backstop)

## Choice and bar
Score = CAGR after scaling exposure down so TRAIN max drawdown is at most 20% (scale = min(1, 20%/MDD)), mean of 10 seeds.
TRAIN 2010-18 only. Per market pick each factor by its **average score over the other two factors** (not the best cell).
Then, 50 seeds, TRAIN scale kept: VAL 2019-22 and TEST 2023-26 once, for the chosen combination only. Also +3 temporary names
(allowed only when 10 are held and the open book is in profit; after 21 sessions weakest sold back to 10): 1 extra run per market.
Controls: (a) **random names in an uptrend, same days, same number, same buying and exit** = does the entry trigger matter;
(b) equal-weight members rebalanced monthly; (c) index (monthly).
Bar, all in TEST: daily excess vs (a) block-bootstrap 95% CI-lo > 0; DSR > 0.95; CAGR above (b) scaled to the same -20% drawdown
rule from TRAIN; MDD no worse than -20%.
Trials: 216 + 108 + 3 = **327** cumulative (technical).
Descriptive: trade hit ratio, payoff, share of trades with peak gain >= 30% that ended <= 0, share of peak gain kept; single-name
replay of GOOGL and 128940.KS with the chosen rule (illustration, no inference).

## Stated before the run
Entry triggers probably do not beat random uptrend names. Exits and sizing change drawdown more than return.
