# Technical signal v3 (per-market) — pre-registration

Committed BEFORE any v3 data is computed. TEST (2023-01..2026-11) is opened once.
Design doc: https://claude.ai/artifact/NBAWPBqTTEtTa5juXozuwn (interview with TY 2026-12-06..07).

## Question

Does a simple per-market technical rule (<= 3 indicators, weekly) pick stocks whose
next 12 weeks beat size-matched random picks from the same universe, net of costs,
by more than a common one-rule-for-all baseline? Use: fill priority and exit signal
in the checklist model portfolio (CMP) + chart display. Long only.

Prior (stated before the run): most likely NOT. A2/Stage 0 found the 12-strategy
selector at random; S13-S20 all failed; S21 (12-1 momentum) TEST hit 52%; KR monthly
FLOW leg Sharpe 0.09 < random 0.16; KR MOM TEST -0.33 (monthly_kr_decision.md).

## Data (point in time)

- Universe = CMP universe: US S&P 500, KR KOSPI 200 historical members, TW TAIEX
  top 150 by month-end cap (Bloomberg panel, INVESTMENTS/signal-pro/bbg-hist).
  Membership at each month end applies to the following month.
- Prices: Bloomberg WEEKLY (Friday) PX_LAST, PX_HIGH, PX_LOW, TURNOVER, TOT_RETURN_INDEX_GROSS_DVDS,
  2009-01..2026-11 (pull spec: screening-design/05_weekly_price_pull_spec.md).
  Day-based windows map to weeks: 20d=4w, 50d=10w, 60d=12w, 120d=24w, 200d=40w, 52w high = max weekly high over 52w.
- Flows: KR Naver daily foreign/organ net qty (Mac signal-pro/flows/kr, 2010+, not split-adjusted:
  use value = qty x same-day close, then / market cap at prior month end); TW TWSE T86
  foreign/trust net shares (2012-05+; foreign definition changes 2017-12-18: before = incl. foreign dealers).
- Signal formed on Friday close t; trade at the next session open is approximated by
  week t+1 return from Friday close (stated simplification; slippage 10/15 bp per side added).
- Costs: research/harness/costs.py (round trip US 0.20%, KR 0.40%, TW 0.50%) + slippage.

## Rules (grid fixed here; chosen on TRAIN only)

| part | US | KR | TW |
|---|---|---|---|
| rank indicator | 12-1 momentum | momentum t-12..t-3 (skip 2m) | close / 52w high |
| BUY cut | top 20% / top 30% | same | same |
| trend MA (close > MA) | 20 / 50 / 120 / 200d | 20 / 60 / 120 / 200d | 20 / 60 / 120 / 200d |
| volume confirm | none / 20w-to-60w turnover ratio >= 1 | same | same |
| flow confirm | — | none / 20d foreign+organ net value / mcap > 0 | none / 20d foreign+trust net value / mcap > 0 |
| overheat exclude | — | none / exclude top 10% 1-month return | — |
| limit-up rule | — | — | skip entry the week after a +9.5% day (daily proxy unavailable weekly -> skip if any weekly high/prior close >= 1.095) |
| SELL (exit) | close < MA or rank in bottom 50% | same | close < MA or ratio < 80% |

Trials: US 2x4x2 = 16, KR 2x4x2x2x2 = 64, TW 2x4x2x2 = 32. Total 112.
Cumulative technical trials for Deflated Sharpe: 112 + >= 40 earlier (Stage 0 5, S13-S22 10,
signal-methods 6, Stage 2 4, flip book 1, KR monthly ~14) = 152 (use 152).
State: BUY / NEUTRAL / SELL weekly; score = rank percentile. No market-regime gate
(TY: always invested); index below its 200d MA is display-only.

## Baselines

1. RANDOM: 50 seeds, size-matched to each week's BUY set, same universe, same holding rule.
2. COMMON: 12-1 momentum top 20% + close > 200d MA, all three markets.
3. Index (cap-weighted, total return) for reporting.
4. Current 12-strategy engine: reported only where its stored published states exist (2026-03+); not a gate.

## Metric

Primary: equal-weight BUY basket, entered when a name turns BUY, exited on SELL;
weekly net return minus RANDOM mean; reported per year as %p and as IR.
Horizon check: 12-week forward return of new BUYs minus random (1-3 month horizon, TY).
CI: block bootstrap by 12-week blocks.

## Splits

TRAIN 2010-01..2018-12 (choose 1 config per market: highest TRAIN IR vs RANDOM;
ties within 1 SE -> fewer indicators). VALIDATION 2019-01..2022-12 (report; if
VALIDATION excess <= 0 the market's rule is flagged). TEST 2023-01..2026-11 once.
Note: 2023-26 was already used as TEST by the 3-layer screen and earlier technical
studies used 2026-01..09; v3 rules were chosen with knowledge of those results
(literature + repo findings). TEST is out of sample for these exact rules only.

## Adoption bar (all must hold, per market)

1. TEST excess vs RANDOM: 95% CI lower bound > 0.
2. Excess > 0 in >= 2 of 3 rate regimes (US 10Y 6m change beyond +-0.75 sd: rising / falling / flat).
3. Deflated Sharpe > 0.95 with 152 trials.
4. Beats COMMON on TEST by more than 1 SE; otherwise COMMON is preferred (simpler wins).
5. CMP no-harm: CMP 5-year backfill with v3 BUY priority + SELL exit >= CMP with no technical priority.
   Also report SELL-exit vs hold-to-rebalance (TY decided exit; cost reported, not a gate).

Fail -> adopt nothing for that market; technical stays display-only; CMP fills by rank.

## Stop rule (live)

12-month cumulative v3-CMP below no-priority CMP AND in the bottom 10% of random books -> stop and review.
