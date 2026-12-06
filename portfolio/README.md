# Checklist model portfolio (cmp)

Rule cmp-v2 (TY 2026-12-06; design doc "Signal Pro 체크리스트 모델 포트폴리오 설계 (v2)" and
the regime-style doc https://claude.ai/artifact/GL6gZhDkp8pBSX7H6QMu79):

- US / KR / TW, 20 names each, equal weight, monthly.
- Six sector-neutral factors: revision (1/3 of the composite) and five styles (2/3):
  growth, quality, value, momentum, low volatility (research/harness/fs_v2.py; dividend dropped).
- Two variants: `static` (equal factor weights) and `regime` (the five styles tilted by
  ISM PMI phase and US 10Y 6-month change, each confirmed two months). The live variant is
  in `static/cmp/config.json`; the other is tracked as a shadow in the monthly backfill.
- Rank on the 3-month average composite. Hold while rank <= 30; fill empty slots from the
  top 30, Signal Pro BUY-state names first, then by rank. Fill at the next session open.
- Costs: half round trip + slippage + square-root impact per name (decision `cost_side`).

## Files
- `decisions/<id>.json`: one per decision, never edited once pushed. `kind`:
  `inception` / `rebalance` (trade) or `monitor` (weekly scores only; the book ignores it).
  Commit it BEFORE its `effective_session` opens; the commit time is the audit record.
  The inception decision (2026-12-06) continues the 5-year backfill: names the backfill
  already held are `carried` and bought at the first open without cost.
- `static/cmp/backfill_<variant>_<M>.json`: hypothetical 5-year record (2021-11-30 on),
  monthly holdings, entries/exits, returns vs index and equal-weight universe. Shown on
  `/portfolio` separately from the live record (never linked).
- `lib/cmp_book.py`: rule + book engine. `scripts/cmp_book.py`: replays and publishes to
  Turso (`cmp_*`), run by `.github/workflows/cmp-book.yml`.

## Monthly rebalance (first weekend after month-end)
1. Bloomberg pull through Citrix (Mac), rebuild the panel (research/harness/fs_panel.py).
2. Technical states (`--tech file.json`, or from Turso).
3. For each variant: `FS_DATA=... python research/harness/cmp_backfill.py OUTDIR --variant V
   --tech tech.json --static-dir static/cmp` (OUTDIR outside the repo).
4. `python scripts/cmp_decide.py --id YYYY-MM-DD --asof YYYY-MM-DD --backfill-dir OUTDIR
   --variant <live variant>` (re-applies the rule to the LIVE holdings).
5. Commit and push the decision and static/cmp before Monday's open.

Weekly: step 4 with `--kind monitor` to refresh the scores and the warnings.
