# Investor-flow history (KR, TW)

Inputs for the per-market technical signal redesign (2026-12-06 thread).
Data are NOT committed: `.github/workflows/flows-backfill.yml` writes
gzip CSVs as Actions artifacts (30 days).

- KR: Naver mobile API (`scripts/flows/naver_kr_flows.py`), daily foreign /
  institution / individual net quantity per stock. Unofficial; robots.txt
  disallows automated access. TY chose it knowingly (2026-12-06). Low rate.
- TW: TWSE T86 (`scripts/flows/twse_t86_flows.py`), public, from 2012-05-02.
- `kr_universe.txt`: KR codes to fetch (union of historical KOSPI 200
  members in the Bloomberg panel). One 6-digit code per line.

Trigger: edit `research/flows/RUN` on the research branch (the agent token
cannot dispatch), or workflow_dispatch.
> Note 2026-12-08: flows-backfill.yml was removed to save Actions minutes; the KR/TW flow history now lives on the Mac (INVESTMENTS/signal-pro/flows/). Restore the workflow from git history (commit a463892) if it is needed again.
