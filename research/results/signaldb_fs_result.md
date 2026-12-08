# Signals DB phase 2: result of the display-threshold research

Pre-registration: `signaldb_fs_prereg.md` (commit 202f8ee). Run once on TY's Mac on
2026-12-08, about 13:3x UTC, with `research/harness/signaldb_fs_eval.py` at 202f8ee, and no
code changes. Output: `signaldb_fs_thresholds.json` (copied verbatim, sha256 536173e5...).
The full cell table is in Mac `INVESTMENTS/signal-pro/signaldb_fs_results/signaldb_fs_eval.json`.

**Below bar.** The underlying scores failed their own bar. These rows are display only.

## Result

1. Only 1 of 24 market x type cells is informative under the rule: **US value, down, p95**
   (k = 0.153). When a name's value z drops by at least 0.153 in a week, its 20-session
   excess return against the EW universe is negative more often than the base rate.

   | Split | n | hit | rate | base | p | BH |
   |---|---|---|---|---|---|---|
   | TRAIN | 899 | 493 | 54.8% | 49.5% | 0.0015 | yes |
   | VAL | 666 | 374 | 56.2% | 49.8% | 0.0011 | yes |
   | TEST | 632 | 342 | 54.1% | 50.3% | 0.061 | no |

   TRAIN offsets 1-3 point the same way (52.4/52.5/51.8% vs 50.2/48.7/49.9%).

   Hardest reading: the edge is +4 to +6 points of hit rate, and in TEST it is not
   significant. TEST was already in-sample for the scores, so the result cannot be called
   confirmed. A weekly value drop is mostly a price rise (value = fundamentals/price), so
   this is probably short-term reversal showing up through the value factor rather than
   anything fundamental (inference, not tested).

2. **KR and TW: no informative type.** No TRAIN cell survives BH (0 of 44 in each market).
   US had 7 of 44 TRAIN cells survive, and only value-down then passed VAL and the offset
   checks.

3. **Rank band (top 20 / 21-30 / outside 30): no information in any market.** TW down in
   TRAIN had p = 0.046, but it failed BH, and its hit rate was below base, i.e. the wrong
   direction.

4. **Every other type falls back to the TRAIN 95th percentile of |weekly change|** and is
   labelled "큰 변화 (예측 신호 아님)".

5. **Scan load.** The TEST period averages about 26 / 23 / 23 rows per week (US/KR/TW).
   This counts among the top 50 ranked names, a proxy for the default scope. It is above
   the ~10 the prereg says to flag to TY. Per the prereg, k does not change without a new
   pre-registration.

Prediction P012 (p = 0.70, "no type informative anywhere") resolves FALSE, by one weak cell.

## Trials and caveats

- **Trials:** 22 per market x 3 markets = 66 in workstream `signaldb` (cumulative 66).
  Deflated Sharpe does not apply here: there is no traded return series. Multiple testing
  is handled by BH plus the VAL and offset checks.
- **FS_CACHE was rebuilt** with `fs_panel.build` from the 12-06 Bloomberg panel
  (`signal-pro/bbg-hist/panel`), because the cache used by the morning weekly test was
  gone. The build should be deterministic; byte equality with that cache was not checked
  (pandas 2.3.3 here).
- **Gaps against the prereg text:**
  - The thresholds JSON carries k, pct, informative, direction and verdict. The hit, base,
    n and p numbers are in the eval JSON and in this file.
  - The scan count uses a top-50 proxy.
- **Survivorship:** names without a validated Yahoo series are dropped, as in the weekly
  test.

## What the page does with it

- US value rows in the down direction read "20일 초과수익 < 0 비율이 기준률보다 높음
  (약함, below bar)".
- Every other fund/style/rank row reads "큰 변화 (예측 신호 아님)".
- Regime rows are always shown.
