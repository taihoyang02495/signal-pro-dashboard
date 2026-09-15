# Weekly technical screen — decision

**Verdict under the pre-registered gate: `SHIP NOTHING`.** Run
`20260915T000945Z-30635b0`, TEST looked at once. Reports: `open_bakeoff.md`,
`restrike_baseline.md`, ledger `open_bakeoff_ledger.csv`. Gate text:
`weekly_screen_prereg.md` (committed before any code).

## The one result that matters

The pre-registration said, before the run:

> An 8-month bull TEST window can show an ABSOLUTE net win rate of 58–62% and an
> absolute Sharpe above 1.5 from market drift plus survivorship alone. A pass on
> the absolute bar over that window is expected to be beta.

That is exactly what happened.

| TEST (2026-01-22 → 2026-09-14), 10-slot book at the open | net win | Sharpe | max DD |
|---|---:|---:|---:|
| **R** (1-week reversal, the primary) | **0.612** [0.545, 0.676] | **+1.83** | −13.7% |
| **RANDOM** eligible book, same everything | **0.607** [0.538, 0.672] | **+2.28** | −8.2% |
| permutation null, 200 runs | mean 0.486 · 95th pct 0.539 | mean +0.73 · 95th pct +2.15 | |

The user's bar — 60% net win rate and Sharpe 1.5 — was met by the primary arm at
the point estimate (B1 ✅, B2 ✅). It was also met by a book that picks eligible
names **at random**. R minus RANDOM on the same dates: +0.00004 per day,
CI [−0.0024, +0.0023]. R minus the index: −0.0005. R's Sharpe sits below the 95th
percentile of the shuffled-score null. Every edge condition E1–E7 fails.

**The absolute numbers are the market. The gate was built to say so, and it did.**
Without E1/E2/E3 this run would have been reported as a pass.

## What the edge conditions found

- **E1/E2 — no excess over random or the index** (TEST). On TRAIN (2018-06 → 2025-12,
  2,452 trades) R does beat RANDOM: 0.555 vs 0.535 win, Sharpe +0.40 vs +0.12. That
  edge is US-only (US 0.573 / +0.92; KR −0.00; TW −0.19) and it is gone at 2×
  slippage (+0.01) and negative at 4× (−0.46). A US-only, cost-fragile, in-sample
  edge of ~+0.2%/trade is the literature's answer for large-cap weekly reversal,
  and it is not tradeable on this book.
- **E4 — the microstructure controls were not needed to kill it**, but they point
  the same way: skip-a-day TEST Sharpe +1.08 vs +1.83; midpoint formation +1.39.
  Some of R's in-sample edge is closing-print noise.
- **E6 — the canary did not collapse to ≤ 0.3 Sharpe.** The shuffled-score null
  averages +0.73 on TEST, because the TEST window itself is up: a random long book
  of liquid large caps earned a positive Sharpe. This is the same fact as E1.
- **E8 — bear regime.** TRAIN bear-day mean net return: US +0.0004 (418 days),
  KR −0.0008 (837 days), TW −0.0011 (439 days). The strategy loses in KR/TW bears.
  TEST had 13 / 2 / 0 bear days — a bull-only test window, as warned.
- **E10 — TW open data is unusable.** 8.3% of TW name-bars have Open == Close in
  the yfinance feed (KR 4.7%, US 0.7%; the 5% bar was pre-registered). TW cannot be
  measured on the user's clock with this data source. Any TW result above is
  reported, not trusted.
- **B3 — drawdown.** TRAIN max DD −24.8% with the hedge, −42.1% without. The 20%
  cap is not met over a full cycle.
- **V (volume shock) is negative everywhere** (TRAIN win 0.474; KR/TW single-market
  books −0.6% / −0.5% per trade) — consistent with S20's 32% in the earlier
  bake-off. **RV** (low-turnover reversal) is indistinguishable from RANDOM.

## The clock tax — the second finding

`restrike_baseline.md` strikes the existing champion's BUY flips on three clocks.
The tax is **≈ zero**: net hit differs by ±1pp between the signal's own close
(`c2c_lag0`) and the next open (`o2o`) in every market and horizon, replay and
live. So the optimism in the published numbers was **not** the fill timing.

What the restrike does show is the champion **as a book on the user's clock**:
497 trades, net win **0.483** [0.439, 0.527], Sharpe **+0.27**, max DD **−30.3%**,
CAGR +2.1%. Index-relative hit on replay flips is 0.44–0.50 in every cell. The
existing system, executed as the user executes, is a coin flip with a 30%
drawdown. That — not 59.1% — is the baseline any successor must beat.

## What this closes

- A 1-week cross-sectional reversal screen, long-only, in liquid large/mid caps,
  net of realistic cost, does **not** carry an edge over a random book on this
  data. The prior said < 10%; the answer is consistent with it.
- The volume-shock premium (V) is not present here in any form tested.
- **Absolute win rate and absolute Sharpe over a bull window are not evidence.**
  The RANDOM book must stay in every future gate.
- TW is unmeasurable at the open with yfinance data; the point-in-time bars
  now persisting daily (`daily_bars`) are the only fix, and they need months.

## What this does not close

- **KR/TW bear behaviour** was measured only in TRAIN. A forward record through a
  real drawdown does not exist and cannot be back-filled.
- The US-only TRAIN edge (+0.92 Sharpe, 5.9%/yr cost drag) is the one cell that
  looked alive in-sample. It did not survive out of sample (US-only TEST Sharpe
  +0.47, win 0.632 vs RANDOM-level) and it dies at 2× slippage. It is recorded,
  not pursued.
- Nothing here says a *different* signal family cannot work. It says this one,
  measured honestly, does not.

## What is worth keeping regardless of the verdict

The instrument. Before this run the repository could not compute a book's win
rate, Sharpe or drawdown at the open, had no random control, an unpaired
"paired" comparison, no multiplicity correction, and a price cache that never
topped itself up. Every one of those is fixed and tested (16 suites). `daily_bars`
is accumulating point-in-time OHLCV from today. The next candidate — whatever it
is — runs through the same gate in one push, and cannot pass on beta.
