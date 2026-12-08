# Technical v3 — amendment G1: MA signal for the dashboard warning (display only)

Date 2026-12-08, before any KR/TW run. TY asked: for the dashboard, which is better, price vs MA120 or MA200,
and for alignment, MA20/MA120 or MA50/MA200; pros and cons first, then design.

Status: descriptive comparison for a DISPLAY choice. Not an adoption test; the screen does not use these
signals (TY decision 2026-12-08: selection = fundamental/style, technical = display + drawdown warning).
Trials logged anyway: 4 signals x 3 markets = 12, cumulative 204 -> 216. US TEST window already seen.

Signals (warning while on): below120 (close < MA120), below200, dead20_120 (MA20 < MA120), dead50_200.
Data: daily adjusted closes (Yahoo), index members only (last completed month-end list), names validated
against Bloomberg monthly TR (corr >= 0.9, median |diff| <= 1%, >= 24 months), as C1. Survivorship-biased.

Reported per signal, per TRAIN 2010-18 / VAL 2019-22 / TEST 2023-26-11:
- share of member-days in warning; onsets per name-year
- 63-session forward return and excess vs equal-weight members, warning on vs off; worst drop from entry
- whipsaw share: onsets that clear within 63 sessions at a higher close; median episode length
- big drawdowns (close 20% below 252-session high): share warned before the -20% cross / before trough,
  lag from peak, drop already taken at first warning, further drop after warning
- timing book: hold 1/N while off, cash 0% while on, one extra day of lag, costs.py costs; Sharpe, CAGR,
  MDD vs equal weight

Decision rule (fixed now): per market and question, the signal with higher (Sharpe - EW Sharpe) in >= 2 of 3
periods; otherwise fewer whipsaws. Same choice across markets if the per-market picks agree; if they differ,
report both and let TY choose (display consistency vs per-market fit).
Runner: research/harness/tech_v3_ma_compare.py; tests/test_tech_v3_ma_compare.py.
