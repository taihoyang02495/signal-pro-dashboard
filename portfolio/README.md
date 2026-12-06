# Checklist model portfolio (cmp)

Rule (cmp-v1, TY 2026-12-06; design doc "Signal Pro 체크리스트 모델 포트폴리오 설계 (v2)"):
US / KR / TW, 20 names each, equal weight, monthly. Composite = mean of the
fundamental and style layers (sector-neutral z, research/harness/fs_screen.py with
the TRAIN parameters). Hold while rank <= 30; fill empty slots from the top 30,
Signal Pro BUY-state names first, then by rank. Fill at the next session open.

## Files
- `decisions/<id>.json`: one per decision, never edited. `kind`:
  `inception` / `rebalance` (trade) or `monitor` (weekly scores only; the book ignores it).
  Commit it BEFORE its `effective_session` opens; the commit time is the audit record.
- `lib/cmp_book.py`: rule + book engine. `scripts/cmp_book.py`: replays and publishes to
  Turso (`cmp_*`), run by `.github/workflows/cmp-book.yml`. Page: `/portfolio`.

## Monthly rebalance (first weekend after month-end)
1. Bloomberg pull through Citrix (Mac), rebuild the panel (research/harness/fs_panel.py).
2. `FS_DATA=... python research/harness/fs_live.py YYYY-MM-DD OUTDIR` (OUTDIR outside the repo).
3. `python scripts/cmp_decide.py --id YYYY-MM-DD --asof YYYY-MM-DD --checklist-dir OUTDIR`
   (technical states from Turso; or `--tech file.json`).
4. Commit and push `portfolio/decisions/YYYY-MM-DD.json` before Monday's open.

Weekly: same with `--kind monitor` to refresh the scores and the warnings.
