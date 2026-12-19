# IC monitor: pre-registration (phase 1 of the signal-to-insight plan)

Written 2026-12-19, before any IC in this file was computed. Approved scope: TY 2026-12-19
("나머지는 다 기본으로 진행"), plan doc https://claude.ai/artifact/Xqyj5bJPVZBoUGRuDmSTRz.

## Purpose
Score every stored signal with one measure, every week, so that the project knows which
signals carry information *now*. The monitor measures. It never changes a rank, a weight, a
warning or a trade. A signal's status only decides how the later insight cards label it.

## Signals (lib/signal_registry.py)
| id | source table | column | expected sign |
| --- | --- | --- | --- |
| fs_score | fund_scores | score_raw (CMP composite) | + |
| fs_revision, fs_growth, fs_quality, fs_value, fs_momentum, fs_lowvol | fund_scores | factor z | + |
| tr_dist120 | trend_states | close / SMA120 - 1 | + |
| tr_gap20_120 | trend_states | SMA20 / SMA120 - 1 | + |
| tr_mom12_1 | trend_states | 12-1 month momentum | + |

10 signals x 3 markets (US, KR, TW) x 2 horizons = 60 tests per run.
Not measurable yet (no stored history): KR/TW flows, news, valuation. Listed in the registry
with that reason.

## Measure
- Rank IC: Spearman correlation across names on one signal date between the signal and the
  forward return. Dates with fewer than 20 names are skipped.
- Signal date to entry: entry = close of the first session strictly after the signal's data
  date (fund rows are dated the Saturday after Friday's data; trend rows are dated the
  session). No same-day fill.
- Horizons: 20 sessions (main) and 60 sessions (auxiliary).
- Non-overlapping sample: weekly signal dates are thinned to every 4th date for 20 sessions
  and every 12th for 60, so each IC in the mean is independent of the next.
- Per (signal, market, horizon): n dates, mean IC, sd, t = mean / (sd / sqrt n), two-sided
  normal p, 95% CI = mean +- 1.96 sd / sqrt n.

## Two periods, never pooled
- **reference**: rebuilt weekly fund rows (source 'rebuilt', 2021-11..2026-11) with forward
  returns from Bloomberg monthly TOT_RETURN_INDEX_GROSS_DVDS (bbg_values): the row on the
  last Saturday of month M, return month-end M to M+1 (20) and M+3 (60). This period was
  already seen by the 3-layer research: it is in-sample and shown as "참고" only.
  Trend signals have no reference period (trend_states starts 2026-12-08).
- **live**: rows stored point-in-time (fund 'live' from 2026-12-12, trend from 2026-12-08),
  forward returns from daily_bars closes.

## Status (fixed now)
- **alive (살아 있음)**: live n >= 12 non-overlapping dates AND live CI low > 0 AND the live
  p-value passes Benjamini-Hochberg at q = 10% across all live tests of that run.
- **watch (관찰)**: not alive, and either reference t >= 2.0 with positive mean, or live n < 12
  with live mean > 0.
- **none (정보 없음)**: everything else.
At 20 sessions and every 4th week, live n reaches 12 around 2027-11. Until then no signal
can be "alive"; that is intended.

## Also reported (display only)
- Overlap: mean cross-sectional rank correlation between signal pairs on common dates.
- Decay: mean IC at 20 vs 60 sessions.

## Trials
The monitor runs a fixed set; each weekly run is the same 60 tests on more data, not new
trials. Adding a signal = one new trial row in retro/trials.csv (workstream 'ic_monitor').

## What would make this wrong
- Bloomberg TRI not in bbg_values for some names: reference n shrinks; the run prints it.
- daily_bars closes are Yahoo closes as collected (no dividend adjustment check): live IC
  at 20 sessions is barely affected; stated, not tested.
- Universe drift: fund rows cover the index universe, trend rows the collector universe
  (US 250 / KR 150 / TW 100 + extras). ICs are within each table's own names.
