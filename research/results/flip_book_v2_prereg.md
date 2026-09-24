# Model portfolio v2 — pre-registration

Registered 2026-09-24, after `flip_book.md` returned `SHIP NOTHING` on the v1
design. This is a **new** registration, not a re-run: the v1 rules, its gate and
its verdict stand as recorded.

The v1 book failed for reasons that were about the book, not the signal. Per
flip, the published signal beat size-matched random picks in all three markets
(US +4.64 % vs +2.75 %, KR +1.14 % vs −2.75 %, TW +11.84 % vs +7.28 %). The book
that traded those flips still lost to its index everywhere. Three measured
causes, each fixed below.

## What went wrong, with the numbers

| | v1 | measured |
|---|---|---|
| **Capacity** | 10 slots | Demand under a working exit rule is 37 concurrent positions (median) and 60 at the 95th percentile in US. Ten slots rejected 326 of 372 US entries, so the tiebreak — market cap — chose the book, not the signal (taken median cap $135 bn vs $63 bn skipped). |
| **Exit** | opposite flip event | **Only 131 of 372 US entries ever received one.** Of the 241 that did not: 81 names dropped out of the tracked universe (median 49 days after entry) and **81 were sitting in a published `SELL` state with no flip event recorded** — a transition is only written when the collector sees two consecutive sessions, so a missed day changes the state silently. An event-driven book holds names the system itself says to be out of. |
| **Benchmark** | fully invested index | A part-time long book was registered against a full-time index in a tape that returned +21 % (US), +34 % (KR), +48 % (TW). That comparison cannot isolate selection skill, and it was fixed in advance, which is why it had to be honoured. |

## Rules (locked)

| | Rule |
|---|---|
| Entry | BUY flip as published, filled at the **next session's open**. Unchanged. |
| **Exit** | The **published state**, not the event: the first later session whose snapshot is not a long state → next open. Plus (a) **no snapshot for 5 consecutive sessions → exit**: a name the system stopped covering cannot be held on a signal that no longer exists; (b) delisting → forced close. |
| **Capacity** | **60 slots per market**, position size NAV/60. Sixty is the measured 95th percentile of concurrent demand in the widest market; it binds above that and nowhere else. |
| Tiebreak | When demand exceeds capacity: **random, fixed seed**. Exogenous by construction. `earliest flip first` is reported as a variant. |
| Sizing | Equal weight. **Inverse 20-day volatility is reported only** — a literature default, not a fitted parameter, and it is not the primary. |
| Books | One per market, local currency, as in v1. |
| Costs | `exec_costs.py`, unchanged. |
| Ledger | Append-only, `engine_version` on every row. |

## Controls

1. **Size-matched RANDOM book** — same entry dates, same count, each name
   replaced from its own market-cap decile, held the same number of sessions.
   Exposure-matched by construction. 50 seeds. This is what G1 must beat.
2. **Exposure-matched index** — the index held at the model's own daily invested
   fraction, cash otherwise. This is what G2 must beat.
3. Raw index and equal-weight buy & hold: **context only, no gate attached**.

## Gate

| | Condition | Pass |
|---|---|---|
| G1 | Model − RANDOM, paired by date, block bootstrap | 95 % CI excludes 0, positive |
| G2 | Model − exposure-matched index | IR > 0.5 |
| G3 | Cost drag | ≤ 10 %/yr |
| G4 | Slippage ×2, 1 % entry floor | Every CI-low still positive |
| G5 | Both halves of the window | Positive in both |
| G6 | Data conditions | Fills ≤ 2 % ADV; **coverage-gap exits < 25 % of all exits** — above that the book is being driven by universe churn, not by signals |
| G7 | Distribution | Median trade > 0, **or** the mean survives trimming the best 5 % of trades. KR's v1 mean was +1.14 % while its median lost 1.04 % and only 42 % of trades won; an edge that lives in five names is not tradeable by a human. |

Across the three markets, G1 p-values are corrected with Benjamini-Hochberg at
q = 0.10. This is the fourth registration in this family (weekly screen, monthly
KR, engine v1→v2, this one) and the family is not free.

**SHIP** requires G1–G5 and G7, with clean G6. Anything else is `SHIP NOTHING`.

## Two phases, and only one of them can pass

**Phase 0 — design and power, on the 1,402 v1-era flips. Reported only.**
That population has now been used once, and its half-split point estimates have
been seen. It can show whether the machinery works, what turnover and capacity
look like, and whether the effect is large enough to be detectable. **It cannot
pass or fail this gate.** Any number from it is labelled Phase 0 in the report.

**Phase 1 — the verdict, on the forward record.** v2-engine flips from
2026-09-25 onward, evaluated **once**, at the stopping rule: **6 months or 150
flips per market, whichever comes later.** Operational monitoring in between is
expected; changing a rule in between voids the phase. If the stopping rule is
reached in a single market only, that market is judged and the others keep
running.

## What each outcome means

- **Pass** → the signal survives a fair test on data nobody has seen. That
  licenses capital sizing as a separate question, not more studies.
- **Fail** → stop trading the flips. The book keeps running as the benchmark the
  discretionary portfolio is measured against, which is worth having either way.
- **Either way**, `SHIP NOTHING` remains the default until Phase 1 concludes.
  Nothing in Phase 0 changes that.

## Limits stated in advance

1. Phase 1 will still be one regime unless the window covers a drawdown. A pass
   in a rising tape is weaker than a pass across both; if no market falls 10 %
   during the window, the report must say the regime was not tested.
2. The coverage-gap rule is new and untested in production. It can only be
   measured forward.
3. The signal population is produced by the universe builder, so a change to the
   universe changes the population. Universe changes during Phase 1 are recorded
   as amendments, before they take effect.
