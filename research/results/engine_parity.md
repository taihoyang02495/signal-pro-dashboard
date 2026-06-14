# Engine parity — three signal_pro.py mirrors

Loaded: root, dashboard, vercel. Tickers examined: 30 (US+KR cached).

## realized_vol_percentile (the S11/S12 driver) — dashboard vs root/vercel
- per-ticker max |Δ rvol_pct| (dashboard−root): median 0.0020, max 0.0040 over 30 tickers
- **0.50/0.90 threshold-side disagreement: 0/63480 (0.000%)** ← these are the bars that flip S11/S12

## backtest score parity (champion driver) — EMA20/50 signal
- per-ticker |Δ score| (dashboard−root): median 0.0000, max 0.0000 over 30 tickers

## Verdict
**Immaterial numerically** — threshold-side disagreement and score deltas are tiny; the mirrors agree on signals/champion in practice → sync the three byte-identical + add a CI guard (cheaper than full consolidation). The drift is a maintainability risk regardless.
