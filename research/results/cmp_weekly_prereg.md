# CMP weekly rebalance — pre-registration

**Committed 2026-12-08, before any weekly backtest is run.** Owner (TY) decided on
2026-12-08 that the model portfolio (CMP) trades weekly, not monthly. The weekly
rule goes live on that decision. This test only measures what the change costs or
earns. It is not an adoption gate, and its result goes in the first line of the
report as "weekly passed / failed the no-harm bar".

## Status of the evidence (stated before the run)

- The CMP rule (cmp-v2 / cmp-v2.1) was designed on monthly data. Its TEST period
  (2023-2026) is already opened. A weekly variant run over the same years is
  **in-sample** for every design choice except the cadence itself. The report says so.
- This is one new configuration (one trial). Cumulative trials in the 3-layer
  workstream become >= 152 (retro/trials.csv).

## Rule under test (identical to live cmp-v2.1 except cadence)

- Score = 1/3 revision z + 2/3 regime-weighted style score (fs_v2, REV_W = 1/3).
- Rank on the trailing average score over the last 13 weekly observations
  (= 3 months; monthly uses the last 3 month-ends).
- Hold while rank <= 30; fill empty slots by rank only (no technical priority,
  PR #88); always 20 names, equal weight at entry.
- Decision on Friday close data; fill at the next session's open (Monday unless
  a holiday, per exchange_calendars).
- Costs: research/harness/costs.py per name, the same `cost_side` and sqrt-impact
  model as the 5-year backfill (USD 100mn per market).

## Data

- Prices: daily total-return-adjusted closes validated against Bloomberg TR
  (Mac signal-pro/tech_v3_results C1 US, G1_KR, G1_TW). Momentum (12-1) and
  low-vol (12m) are recomputed weekly from them.
- Fundamentals and consensus revision: monthly Bloomberg BDH, carried forward
  within the month with the existing report lag. Weekly consensus history is not
  available yet. If the 12/12 Citrix pull gets it, a second run uses it and is
  reported separately as its own trial.
- Universe: the same point-in-time rule as the monthly backfill (historical index
  members; TW TAIEX top 150 by month-end cap), held fixed within each month.

## Comparison (both run by the same code on the same dates)

- Weekly vs monthly book, per market (US, KR, TW).
- Periods: 2021-11-30 .. 2026-11-30 (the 5-year backfill shown to TY) and
  2011 .. 2026 where the daily price files reach back that far. Any shorter
  coverage is stated.
- Reported: CAGR net and gross, cost %/yr, one-way turnover per year, number of
  trades, tracking difference vs index, max drawdown.

## No-harm bar (fixed now)

Weekly passes in a market if its net-of-cost CAGR minus the monthly book's is
>= 0 over the 5-year period and the 2011-2026 period. Weekly "passes overall" if
it passes in >= 2 of 3 markets. Simpler (monthly) wins within error: if the
difference is inside +-1 standard error of the monthly difference series, it is
reported as "no evidence of a difference".

## What happens with the result

- The owner has already chosen weekly. If weekly fails, the report says
  "below bar" first, the monthly book keeps being tracked beside it as the
  shadow, and returning to monthly is the owner's decision.
- No parameter (buffer, smoothing length, N) is tuned on this run. A change to
  any of them is a new pre-registration.
