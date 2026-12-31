# Quality-core test: pre-registration

Written and committed 2026-12-31, before any return in this file was computed. Only the
coverage and level of the ROE field were looked at first (counts, a few ROE histories, macro
levels). Purpose: check the owner's stated investment beliefs on the project's own data,
and see whether a low-turnover quality book deserves a forward paper track.

**Status: all of 2012-2026 has already been seen by the 3-layer research (152 trials, adopt
nothing). Whatever this finds is "paper only, same TEST window". It cannot change the live
book.**

## Beliefs under test
1. Companies that keep ROE above the cost of equity compound (beat the universe), more so over
   long holding periods.
2. They hold up in down markets and may lag in up markets.
3. Price paid matters (margin of safety).
4. The direction of earnings matters (earnings trajectory).
5. Cyclical winners are worth holding long term too.

## Data
Monthly Bloomberg panel (Mac signal-pro/bbg-hist/panel; US quarterly file after the 2026-12-14
repair), universe = historical index members (fs_panel.universe), returns = local-currency
total return, fundamentals lagged 60 days (90 for December period ends) as in fs_panel.
RETURN_COM_EQY is a trailing-12-month ROE at each quarter end.

## Definitions (fixed, no grid)
- Hurdle = US 10Y yield at that month-end + 5.0%p. One hurdle for all markets, no beta: a
  proxy for the cost of equity, not a measured COE. The 5% is an assumption.
- History = the last 20 quarterly ROE observations known at that month-end, minimum 12.
  Each past ROE is compared with the hurdle at the scoring date.
- **Compounder (C)**: ROE > hurdle in >= 80% of the history AND latest ROE > hurdle.
- **Cyclical winner (W)**: not C, history mean of ROE (each clipped to [-50, 100]) > hurdle.
- **Rest (R)**: history available, neither C nor W. Names without enough history are left out
  of the groups and of the comparison universe.
- Known gap: this measures the result of a moat (persistent ROE), not the moat itself.
  High leverage also raises ROE; reported beside each group as median FNCL_LVRG.

## Tests
Group returns are equal weighted, gross of cost, minus the equal-weighted C+W+R universe.
- **Q1** C and W excess return at 1, 12 and 36 months forward, per market (18 tests).
  12m and 36m use monthly start dates with Newey-West errors (lag = horizon). A delisted name
  keeps its last total-return value (0 after the last price).
- **Q2** up / down capture of C and W: sum of group monthly return over sum of universe return
  in universe-down and universe-up months, and return in the universe's worst decile of months.
  Descriptive (6).
- **Q3** within C: 12m return of names with forward earnings yield above the C median minus
  below (3).
- **Q4** within C: 1m return of names with positive 3-month EPS revision minus negative (3).
- Newey-West t; Benjamini-Hochberg at q = 10% over the 24 tests of Q1, Q3, Q4. Sign stability is
  shown for 2012-18 / 2019-22 / 2023-26.

## One candidate book per market: "quality core" (3 trials)
- Eligible: C, investable (fs_screen.investable, N = 20).
- Rank eligible names by the mean of the existing sector-neutral z-scores quality, value and
  revision (fs_v2.factors, equal weights).
- Hold 20 names, equal weight. **Sell only when the reason for owning breaks**: the share of
  quarters above the hurdle falls below 60%, or the latest 4 known quarters are all below the
  hurdle, or the name leaves the universe / is not investable. Refill by rank. Price rank alone
  never triggers a sale.
- If fewer than 20 names are eligible, the empty slots earn the universe equal-weight return
  at no cost (reported).
- Costs and fills as in fs_screen.run_book (month-end close, a stated simplification).
- Compared with: 1,000 turnover-matched random books, the index total return, the
  static and regime CMP books over 2021-11..2026-11.

## Bar for a forward paper track (not adoption)
In at least 2 of 3 markets: net CAGR above the median random book over the full period AND in
at least 2 of the 3 sub-periods, AND maximum drawdown not deeper than the index over the full
period. Deflated Sharpe is reported at the cumulative count of 185 (152 + 33).
If the bar fails: no paper book; the quality measures are display-only at most.
If it passes: a separate forward pre-registration (12 months) comes before the paper track.

## Trials
18 + 6 + 3 + 3 + 3 = 33. 3-layer workstream cumulative: 152 -> 185.

## What I expect (so it can be wrong)
Belief 2 holds in US (0.65). Belief 1 is significant in at least one market after BH (0.35).
The candidate meets the paper-track bar (0.35).
