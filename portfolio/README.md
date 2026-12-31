# Checklist model portfolio (cmp)

Rule cmp-v2 (TY 2026-12-06; design doc "Signal Pro 체크리스트 모델 포트폴리오 설계 (v2)" and
the regime-style doc https://claude.ai/artifact/GL6gZhDkp8pBSX7H6QMu79):

- US / KR / TW, 20 names each, equal weight. **Trades weekly from 2026-12-14** (TY
  2026-12-08), **below the pre-registered bar**: weekly earned less than monthly in all six
  market-period cells of the test (research/results/cmp_weekly_result.md; differences within
  1 SE). The monthly book is kept as a shadow in `shadow_monthly/` (published as US_M/KR_M/TW_M).
- Six sector-neutral factors: revision (1/3 of the composite) and five styles (2/3):
  growth, quality, value, momentum, low volatility (research/harness/fs_v2.py; dividend dropped).
- Two variants: `static` (equal factor weights) and `regime` (the five styles tilted by
  ISM PMI phase and US 10Y 6-month change, each confirmed two months). The live variant is
  in `cmp_data/config.json`; the other is tracked as a shadow in the monthly backfill.
- Rank on the ~3-month average composite (weekly book: last 13 weekly scores; monthly shadow:
  last 3 month-end scores). Hold while rank <= 30; fill empty slots by rank only (cmp-v2.1,
  technical state is display only). Fill at the next session open.
- Weekly scores: Bloomberg metrics are the latest monthly panel row (as backtested); momentum
  and low volatility are recomputed from daily closes each week.
- Costs: half round trip + slippage + square-root impact per name (decision `cost_side`).

## Files
- `decisions/<id>.json`: one per decision, never edited once pushed. `kind`:
  `inception` / `rebalance` (trade) or `monitor` (weekly scores only; the book ignores it).
  Commit it BEFORE its `effective_session` opens; the commit time is the audit record.
  The inception decision (2026-12-06) continues the 5-year backfill: names the backfill
  already held are `carried` and bought at the first open without cost.
- `cmp_data/backfill_<variant>_<M>.json`: hypothetical 5-year record (2021-11-30 on),
  monthly holdings, entries/exits, returns vs index and equal-weight universe. Shown on
  `/portfolio` separately from the live record (never linked).
- `lib/cmp_book.py`: rule + book engine. `scripts/cmp_book.py`: replays and publishes to
  Turso (`cmp_*`), run by `.github/workflows/cmp-book.yml`.

## Weekly decision (every weekend; research/harness/cmp_weekly.py)
1. Daily closes up to Friday: Bloomberg daily total-return index from the Saturday Citrix
   pull (`--tri-csv`, columns date,ticker,tri) or validated Yahoo closes (`--px-dir`).
2. `FS_DATA=... python research/harness/cmp_weekly.py OUTDIR --asof <Friday session>`.
3. `python scripts/cmp_decide.py --id <Saturday> --asof <Friday> --backfill-dir OUTDIR
   --variant regime` (writes `decisions/<id>.json`, marked `below_bar`).
4. In the weekend after a month-end, also the monthly shadow: step 2 with `--cadence monthly
   --asof <month's last session>`, then step 3 with `--book shadow`.
5. Commit and push before Monday's open.

## Monthly panel refresh (first weekend after month-end)
1. Bloomberg pull through Citrix (Mac), rebuild the panel (research/harness/fs_panel.py).
2. Technical states (`--tech file.json`, or from Turso).
3. For each variant: `FS_DATA=... python research/harness/cmp_backfill.py OUTDIR --variant V
   --tech tech.json --static-dir cmp_data` (OUTDIR outside the repo).
   Then `FS_DATA=... python scripts/cmp_lens.py` (cmp_data/lens.json, the philosophy card on
   /portfolio; display only) and commit it.
4. (Superseded by the weekly decision; the backfill is kept for the hypothetical record.)
5. Commit and push cmp_data. The trading decisions come from the weekly steps above.
