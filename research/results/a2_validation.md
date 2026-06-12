# A2 validation — replay vs live daily_snapshots
- overlapping (ticker, day) observations: 2066
- champion agreement: 90.6%
- binary signal-state agreement: 89.4%

Per-ticker state agreement (lowest 8):
  - 010120.KS: 54.3%
  - 004800.KS: 70.8%
  - 267260.KS: 75.3%
  - 105560.KS: 77.8%
  - 271560.KS: 79.0%
  - 001040.KS: 81.5%
  - GOOG: 84.3%
  - 033780.KS: 85.2%

## Per-market split (acceptance verdict)

| Market | champion agreement | binary state agreement | n |
|---|---|---|---|
| US | 90.6% | **95.2%** | 1,062 |
| KR | 90.5% | **83.2%** | 1,004 |

**Verdict**: US extension TRUSTED (95% state agreement). KR extension trusted
WITH CAVEATS — disagreements concentrate in a few KOSPI names (010120.KS 54%,
004800.KS 71%), consistent with yfinance KR data revisions and borderline
champion-score ties; KR replay conclusions will be cross-checked against the
A1 live audit before use in the decision document.

Smoke-case reproduction: DELL replay flips BUY→SELL exactly on 2026-05-29,
champion S11 VolManaged Mom, score 289.83 vs digest 289.8 — exact match.
