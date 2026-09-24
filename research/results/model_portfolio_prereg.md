# Model portfolio — pre-registration

Registered 2026-09-24, **before any simulation code is written**, in the form
`monthly_kr_prereg.md` and `weekly_screen_decision.md` established: the rules,
the controls and the verdict conditions are fixed here first, so a result cannot
be re-litigated after it is seen.

## What this is

A **mechanical book that takes every published flip** — no discretion, no
overrides — maintained daily going forward and also run backwards over the flips
the system has already published.

It is not the operator's portfolio. The operator receives the same flips, does
research, and trades at their own discretion. Keeping the two separate is the
point: once both series exist, the discretionary book can finally be measured
against the mechanical one, and the question "does my research add anything?"
becomes answerable instead of arguable.

The model portfolio therefore has two jobs:
1. measure whether the signal itself is worth money, and
2. be the benchmark the discretionary book is judged against.

## The population

`inflection_events` in Turso: **1,402 published flips, 2026-03-30 → 2026-09-23**
(US 699, KR 399, TW 304). These are the flips the system actually emitted, not
flips recomputed today — the distinction matters, because a recomputation would
inherit today's universe and today's engine.

## Rules (locked)

| | Rule |
|---|---|
| Direction | Long only. A BUY flip opens, the opposite flip closes. A SELL flip on a name not held is ignored. |
| Slots | **10 equal-weight slots per market book.** Position size = NAV / 10 at entry. No top-ups, no rebalancing; the book is event-driven. |
| Books | One book per market in local currency (US, KR, TW), plus an equal-weight combined line. No FX modelling — mixing currencies would blur what is being measured. |
| Entry | **The next session's open** after the flip is published (`openclock.py`). Never the close that produced the signal. |
| Exit | Opposite flip, at the next open. Delisting forces a close (`portfolio_sim.py` already does this). |
| Time stop | **None.** The flip is the whole signal; a stop would mix a second effect into the measurement. |
| Slot contention | When more flips arrive than free slots, take the **largest market cap** first. Deliberately exogenous to the signal: ranking by `score` would feed the selector under test back into the book. A score-ranked arm is reported, never primary. |
| Already held | A repeat BUY flip on a held name is ignored. |
| Cash | Idle slots hold cash at 0 %. Fewer than 10 flips means an under-invested book, and that is a real property of the signal, not something to paper over. |
| Costs | `exec_costs.py`: 0.10 %/side commission, plus the sell-side tax by market (KR 0.20 %, TW 0.30 %). |
| Engine basis | Every row carries `engine_version`. Flips up to 2026-09-23 are v1-era; the live book from the cutover is v2. **Reported separately, never pooled.** |
| Ledger | Append-only. A past decision is never rewritten — the production tables have already been silently rewritten once (2026-09-21 rows, v1 values replaced by v2 on re-collection). |

## Controls

A bar that a random book also clears is not a bar. Both previous programs
(`weekly_screen_decision.md`, `monthly_kr_decision.md`) turned on exactly this,
so the controls are primary here, not decoration:

1. **RANDOM-flip book** — same number of flips on the same dates, names drawn at
   random from that date's eligible universe, 50 seeds (`portfolio_sim.py`
   already implements a RANDOM book).
2. **Equal-weight buy & hold** of the same names over the same window.
3. **Cash.**
4. **The index** per market (S&P 500 / KOSPI / TAIEX).

## Verdict conditions

Fixed now. `stats.py` supplies the block bootstrap and the paired deltas.

| | Condition | Pass |
|---|---|---|
| G1 | Model − RANDOM book, paired by decision date, 95 % CI | CI excludes 0, on the positive side |
| G2 | Model − index, per market | IR > 0.5 and positive in ≥ 2 of the 3 markets |
| G3 | Net of the pre-registered costs | Cost drag ≤ 10 %/yr; a book that only works gross is not a book |
| G4 | Slippage ×2 and a 1 % entry floor | Every CI-low still positive |
| G5 | Split the window in halves | Positive in both |
| G6 | Data conditions | Fills ≤ 2 % of that day's volume; no delisted-name look-ahead; every flip has a next-session open |

**SHIP** requires G1–G5 and clean G6. Anything else is **SHIP NOTHING**, and the
book keeps running as a measurement instrument rather than a recommendation.

## Two limits stated before the run, not after

1. **One regime.** 2026-03 → 09 was a rising market: buy & hold returned
   +15.35 % per 60 days on the measured sample. A pass here is therefore weak
   evidence and a failure is strong evidence — if a long-only flip book cannot
   beat a random book in the easiest conditions available, the conditions were
   not the problem.
2. **A v1 sample.** These 1,402 flips were selected by the engine whose scoring
   defects were fixed on 2026-09-23. The retrospective answers "did the product
   that was published make money", not "will v2 make money". A positive
   retrospective result does **not** license the v2 book; only forward record
   does.

Consequently the retrospective verdict cannot authorise capital on its own.
**Minimum forward record before any capital decision: 6 months or 150 flips,
whichever comes later**, under one engine version.

## Build order

1. `research/harness/flip_book.py` — the book above, reading `inflection_events`
   and daily bars, reusing `portfolio_sim.py` (RANDOM book, forced exits),
   `openclock.py` (next-open fills), `exec_costs.py`, `stats.py`.
2. Retrospective run over the 1,402 flips → `research/results/flip_book.md`
   and a per-run row in `flip_book_ledger.csv`, exactly as the KR bake-off does.
3. Live daily maintenance: a `model_portfolio` table (positions, NAV, decisions)
   written by the same code path, so the forward record and the retrospective
   are produced by one implementation rather than two that drift.

Amendments to this file are recorded with a date and a reason, before the run
they affect — never after seeing its output.
