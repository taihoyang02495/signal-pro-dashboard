# Engine v1 → v2 — what it changes, what it earns, and why we switched anyway

Production ran `ENGINE_VERSION = "v1"` from the first commit until **2026-09-23**.
PR #28 fixed three defects in it but left them behind a flag, and nothing in the
repository ever set that flag, so the fixes had never run. This measures the
switch before making it.

## The three defects (all in v1, all fixed in v2)

1. **The drawdown term's sign was inverted.** `max_dd` is always ≤ 0, so
   `max_dd * (-0.3)` *added* to the score and added more the worse the drawdown.
   Champion selection is an argmax over that score, so the selector preferred
   deeper drawdowns. v2 uses `-0.3 * abs(max_dd)`.
2. **CAGR was unbounded.** One in-sample blow-up turned the composite into
   "highest CAGR" (an observed .TW score of 126,824). v2 clips at ±100.
3. **A one-bar look-ahead.** `backtest()` filled at the same close that produced
   the signal. v2 fills one bar later.

v2 also charges Buy & Hold a round trip (v1 charged it nothing while every
strategy paid commission) and applies per-market costs.

## Measurement 1 — how much output changes (300 tickers, 100 per market)

Same tickers, same data, same 3-year window; only the version differs.

| market | champion changes | **signal changes** | median \|Δ\| score | Δcagr | Δsharpe |
|---|---:|---:|---:|---:|---:|
| US | 26 % | **15 %** | 11.96 | 1.79 pp | 0.16 |
| KR | 27 % | **9 %** | 9.87 | 1.04 pp | 0.07 |
| TW | 28 % | **14 %** | 17.04 | 1.84 pp | 0.09 |

**38 of 300 published signals (12.7 %) flip.** This is not a silent bug fix.

Wiring the per-market costs in on top (`v2+costs`) moves almost nothing: KR
signal changes 9 → 8, TW 14 → 14. At a 3-year horizon a 0.20–0.30 % sell tax is
lost under the other three changes. It is still wired, because the alternative
is a cost table that no production path can reach.

## Measurement 2 — whether v2 picks better (1,780 out-of-sample pairs)

178 tickers × 10 monthly decision dates (2025-09-15 → 2026-06-15). At each date
the engine sees only the 3 years ending that day; it is then scored on the
realised return *after* that day — the stock's return when the published state
is long, cash (0 %) when it is flat. Paired per (ticker, date); the CI
bootstraps whole decision dates, because names move together.

| slice | v1 | v2 | v2 − v1 (95 % CI) |
|---|---:|---:|---|
| all, 10 d | +0.75 % | +0.68 % | −0.07 % [−0.19, +0.03] |
| **US, 10 d** | +0.81 % | +0.54 % | **−0.26 % [−0.37, −0.16]** |
| all, 60 d | +4.85 % | +4.60 % | −0.25 % [−0.69, +0.23] |
| **US, 60 d** | +3.80 % | +2.98 % | **−0.82 % [−1.44, −0.07]** |
| KR / TW | — | — | CI spans zero at both horizons |

On the 180 pairs where the two versions disagree, **v2 is better in 86 (48 %)** —
a coin flip. Exposure falls from 30 % to 27 % of the time long, and the window
was a rising market (always-long: +15.35 % per 60 days), which is most of the US
gap.

**v2 does not pick better. In US it measurably picks worse.**

## Decision

Switch anyway, and say plainly why: removing a look-ahead and a selector that
rewarded drawdowns is a correctness fix, not an edge. A backtest that fills on
the signal bar reports a return nobody could have taken; keeping it because it
scores better is choosing the flattering number. The honest reading of
measurement 2 is that this system's edge over cash was never in the defects —
consistent with `weekly_screen_decision.md` and `monthly_kr_decision.md`, where
the pre-registered gates said SHIP NOTHING.

What the switch is *not*: an improvement anyone should expect to see in returns.

## Cutover

- `lib/signal_pro.py`: `ENGINE_VERSION = os.environ.get("SIGNAL_PRO_ENGINE_VERSION", "v2")`.
  Setting `SIGNAL_PRO_ENGINE_VERSION=v1` rolls production back without a deploy.
- `process_ticker` now passes the ticker's market into `backtest()` and
  `buy_and_hold()`, so the v2 cost table is reachable.
- `daily_snapshots.engine_version` / `strategy_results.engine_version` are
  written per row. Rows before the cutover carry the column's `'v1'` default;
  rows from a writer that does not state a version stay NULL rather than
  claiming one. **The series changes basis on 2026-09-23** — any study spanning
  it must split on this column.
- `research/audit/replay_champion.py` pins v1: it reconstructs what the system
  did emit, and A2's committed anchors were struck under v1.

Raw measurement scripts are not committed (they run against live yfinance data
and are reproducible from this document's parameters).
