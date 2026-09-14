# Stage 0 — was the selection layer's randomness an artifact of a broken score?

**Answer: no. The defects are real, but they were not the cause.**

The program's central structural finding is that champion selection is ≈ random:
realized forward rank 6.2 of 12 against a 6.5 random baseline. That argmax runs
on `lib.signal_pro.score()`, which has two verified defects — a sign-inverted
drawdown term (the selector *prefers* deeper drawdowns) and an unbounded CAGR
term (one in-sample blow-up turns the composite into "highest CAGR"). So the
finding had never been measured against a coherent objective.

It has now. It survives.

---

## Result

Grid: 53,925 rows · 484 tickers · weekly cursors 2024-06-14 → 2026-09-11 ·
US 239 / KR 145 / TW 100 · forward-return coverage 99.1%.
TRAIN < 2026-01-01 (n=7,974 windows) · TEST ≥ 2026-01-22 (n=2,420).

| variant | TRAIN rank | TEST rank | TEST rho | TEST top-3 |
|---|---:|---:|---:|---:|
| V0_shipped (the defective objective) | 6.385 | **6.514** | 0.0149 | 16.8% |
| V1_dd_fixed (drawdown sign only) | 6.387 | **6.597** | 0.0069 | 15.7% |
| **V2_dd_cagr (both fixes — primary)** | 6.384 | **6.589** | 0.0075 | 15.8% |
| V3_sharpe (zero-parameter control) | 6.429 | **6.559** | 0.0024 | 14.3% |
| V4_calmar (zero-parameter control) | 6.513 | **6.609** | −0.0035 | 11.4% |

Random = 6.500. Every variant lands there. Fixing the objective moves the
number by less than its own noise: 6.589 − 6.500 ≈ 1.3 naive standard errors,
and the naive SE is optimistic here because the windows overlap (see Caveats).

## Why the controls settle it

`V3_sharpe` and `V4_calmar` are single, clean, zero-parameter objectives with
neither defect. The pre-registration said, before any of this was run:

> if a clean single-metric objective ALSO lands at ~6.5, the composite's
> brokenness is not the explanation and the structural finding stands on its
> own.

They land at 6.559 and 6.609. That inference was registered in advance, so it
is available to be drawn now.

## TRAIN vs TEST

V2 is 6.384 in TRAIN — mildly better than random — and 6.589 in TEST. The
in-sample edge does not survive out of sample. This is the repository's own
recurring pattern ("tuning wins TRAIN and dies TEST") appearing once more, and
it is the reason the split exists.

## Verdict under the pre-registered rule

**AMBIGUOUS.**

The rule's three outcomes are: *objective was the problem* (TEST rank ≤ 5.70 and
rho ≥ 0.15 and CI-lo > 0 in ≥ 2 of 3 markets); *structural, confirmed* (rank in
[6.00, 6.50] and no market with CI-lo > 0); *ambiguous* otherwise. V2's 6.589
sits just above the structural band, so the rule returns AMBIGUOUS.

**The band was mis-specified, and it is not being widened after the fact.** Its
upper edge is 6.50 — the random value itself — so an outcome that is random or
marginally worse than random falls outside it by construction, which is half of
the very outcome the band was meant to capture. It should have been an interval
around 6.5, or a test against it. That is recorded here as a lesson for the next
pre-registration, not applied retroactively to this one.

So: the formal verdict is AMBIGUOUS, and the substantive reading — every
variant at random, including two clean controls, under a pre-registered control
condition that was satisfied — is that **the structural finding stands**.

## The bug fixes ship regardless

`score()` v2, the `lag` parameter, per-market costs and the evaluator's
`entry_lag` are correctness fixes. They are not contingent on improving a
metric, and this verdict does not touch them.

---

## Two defects found in the measurement apparatus

Both were in the code that produces this answer, and both would have produced a
confident wrong one. They are recorded because the program's failure mode is not
bad data, it is instruments that look like they work.

**1. `realized_rank` was measuring score persistence, not skill.** It claimed in
its docstring to mirror `replay_analysis.q1_snooping` — the function that
produced the 6.2 baseline — but ranked the 12 strategies by their *score at the
next cursor* rather than by the return each would actually have earned. Cursors
are 5 trading days apart while the backtest window is three years, so
consecutive rankings share ~99% of their input and the ordering barely moves.

On the real grid the defective statistic reported:

| | mean rank | rho | top-3 |
|---|---:|---:|---:|
| V2, TEST, ranked by next-cursor score | **1.719** | **0.9644** | 88.9% |
| V2, TEST, ranked by realized return | 6.589 | 0.0075 | 15.8% |

Against a pre-registered threshold of "rank ≤ 5.70 and rho ≥ 0.15", the first
row clears both by an enormous margin. The report would have declared
**"the selection layer is not random"** with rho 0.96 and redirected the
program. A synthetic fixture built before the run — scores frozen per ticker,
positions random, i.e. a selector with exactly zero skill — predicted 1.716.

**2. Every confidence interval was NaN.** `score_ab` read `compare()`'s interval
as `d["lo"]` / `d["hi"]`; the function returns it as a `d["ci"]` tuple. The
third pre-registered condition is stated in terms of CI-lo, so it could never be
met — and the report printed *"OBJECTIVE WAS THE PROBLEM (pending the
>=2-of-3-market CI condition)"*, which reads as a result while resting on two of
three conditions. This is the Stage 2 Gate 1 defect — an unevaluable condition
presented as though it had been evaluated — recurring in a different place.

Both are now pinned by `tests/test_score_ab.py`, which checks the separation
above, a null (noise must give ~6.5), a positive control (a planted signal must
be found), `compare()`'s return contract, and that a verdict needs all three
conditions rather than two.

---

## Caveats

- **Overlapping windows.** Each observation is a 13-cursor forward window
  sampled every 4th cursor, so consecutive windows share ~69% of their span, and
  names within a market move together. The effective sample is well below
  n=2,420 and the naive standard error is optimistic. The construction is kept
  because it is what produced the 6.2 baseline; changing it would break the
  comparison it exists to make.
- **Survivorship.** The universe is currently-listed names, so delisted losers
  are absent throughout.
- **`entry_lag=1`** is used here (transact at the next close). Published
  baselines were struck at 0.
- **The 6.2 figure is context, not the comparator.** It came from a grid that no
  longer exists, over a different window and without TW. `V0_shipped` on this
  grid — 6.514 TEST — is the like-for-like baseline.

## What this closes, and what it does not

It closes the question of whether the selection layer deserves another attempt
at a better composite objective. It does not: two clean objectives and two
bug-fixed ones all land at random, so the returns to further work on the
*scoring formula* are measured, and they are zero.

It is also the strongest available justification for the cross-sectional
direction (Stage 1), which is what the pre-registration said it would be — with
the caveat that Stage 1 itself already reported SHIP NOTHING on its own gate.
Being right about where the edge is *not* is not the same as finding it.

Reproduce locally in seconds — the run's artifact carries both inputs:

```
tar xzf prices_replay.tar.gz -C research/data
gunzip -c extend_all.csv.gz > research/data/replay/extend_all.csv
python3 research/harness/score_ab.py --entry-lag 1
```
