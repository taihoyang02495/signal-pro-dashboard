# Technical signal v3 — pre-registration amendment A1 (weekly -> monthly)

Committed 2026-12-08, before any real data is run through research/harness/tech_v3_monthly.py.
Amends research/results/technical_v3_prereg.md (c91b9c3). Anything not named here is unchanged.

## Why
TY (2026-12-08): run TRAIN / VAL / TEST now with the data already on the Mac instead of waiting
for the 12/12 weekly Bloomberg pull. The Mac holds Bloomberg **month-end** panels (2008-12..2026-11:
PX_LAST, TOT_RETURN_INDEX_GROSS_DVDS, TURNOVER, CUR_MKT_CAP; SPX / KOSPI2 membership; TAIEX top 150
by month-end cap) and **daily** KR (Naver) and TW (TWSE T86) investor flows. No daily or weekly prices.

## Changes
| item | registered (weekly) | A1 (monthly) | effect |
|---|---|---|---|
| signal / rebalance | Friday close, weekly | month-end close, held the next month | slower; fewer trades |
| moving averages | 20 / 50 (US) or 60 / 120 / 200 days | 2 / 3 / 6 / 10 month-end closes (20d -> 2m, 50-60d -> 3m, 120d -> 6m, 200d -> 10m) | 20d has no monthly equivalent; 2m is the shortest meaningful |
| 52-week high (TW rank, TW sell ratio 0.80) | weekly highs | max of the last 12 month-end closes | understates the true high -> ratio biased up |
| volume confirm | 20d / 60d traded value | month turnover >= mean of prior 3 months | |
| KR overheat | top 10% 1-month winners | same, on month-end total return | |
| flows | 20d net / mcap | sign of 20-session net, lagged 1 session (KR foreign+institution qty x close; TW foreign+trust net shares) | sign only, so no mcap scaling needed |
| TW limit-up rule | skip entry week after +9.5% day | **dropped** (needs daily data) | TW grid shape unchanged |
| entry / exit price | next Monday open | month-end close to month-end close | ignores the overnight gap |
| delisted name with no next TR | n/a | return 0 for that month | survivorship bias, small, unquantified |
| regime | US10Y 6m change +-0.75 sd | same, sd = rolling 60 months (known at t) | |
| bootstrap block | 12 weeks | 3 months | |

## Unchanged
- Grid: US 16, KR 64, TW 32 = 112 trials. Deflated Sharpe at **152** cumulative trials.
- Splits TRAIN 2010-18 (first signals 2010 once 12m history exists), VAL 2019-22, TEST 2023-01..2026-11. TEST opened once.
- Choice on TRAIN only: best IR, or the config with fewer indicators within 1 SE of it.
- Random books: size- and duration-matched, 20 seeds in the TRAIN grid, 50 seeds for VAL/TEST.
- Costs: research/harness/costs.py + slippage.
- Adoption bar (all on TEST): CI lower bound > 0 vs random; positive in >= 2 of 3 regimes; DSR > 0.95;
  beats COMMON (12-1 top 20% + 10-month MA, the monthly form of 200d) by > 1 SE; CMP no-harm.
- CMP no-harm is a separate step after this run (5y CMP backfill with exit-on-SELL), not in this script.

## What a monthly result can and cannot say
- A pass is evidence for the monthly form only. The weekly design still needs the weekly pull before it goes live.
- A fail on monthly data is strong evidence against the weekly design too only for the slow parts
  (momentum rank, 6-10m trend). It says little about 20d MA / weekly timing.

## Run log
- Run 1 (2026-12-08, Mac): crashed in the US TRAIN grid before any VAL/TEST was computed. Cause: the loader
  kept members_monthly rows with weight > 1e-9, but every SPX row carries a constant ~-2.4e-14 weight
  (Bloomberg returned no SPX weights), so the US universe was empty. Loading fix: membership = a row exists
  for that index and month, as in fs_panel.py (3-layer); tickers read as strings (KR leading zeros).
  No rule, grid or bar changed. Run 2 is the first run with results; TEST still opened once.
