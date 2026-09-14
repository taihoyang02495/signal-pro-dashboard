# Stage 2 — exit diversification: decision

**Status: CLOSED.** No further runs on this data.

Two conclusions, both supported by evidence already collected:

| arm | decision |
|---|---|
| **E1** — remove the shared `RSI > 78` exit | **SHIP** (pending a shadow period) |
| **E2 / E3 / E4** — Chandelier trailing stop | **DO NOT SHIP** |

---

## Read this first: the evidence was looked at five times

The house protocol is pre-register → run **once** on TEST → report. That is not
what happened. Stage 2 was run five times over overlapping windows (runs 3–7),
because each run surfaced another pre-registered gate that had never been
implemented — Gate 3 (regime) and Gate 7 (drift) did not exist in code until
runs 5 and 6 respectively.

Run 3 was the clean single shot. Runs 4–7 are additional looks at substantially
the same data. **Every extra look inflates the chance that something survived by
selection rather than by merit**, and the numbers below should be read with that
discount applied. This is stated up front because a reader six months from now
cannot recover it from the reports alone.

It does not invalidate the conclusions — the E1 result is consistent across
every window, market and regime measured, which is not the signature of a
selection artifact — but it does mean **no further re-slicing of this history
can strengthen the case.** Only forward data can.

---

## E1 — remove the shared `RSI > 78` exit

**What it is:** 11 of the 12 production strategies exit on the identical
condition `RSI > 78`. Only S5 does not. E1 deletes that term and changes nothing
else; entry rules are untouched.

**Why it was suspected:** eleven strategies exiting on one condition means they
fail together precisely when diversification is supposed to help.
`research/methods/BRIEFS.md` B11 flagged it as "a structural single point of
failure" and queued a study that was never run.

### Evidence

| check | source | result |
|---|---|---|
| Full window, 3 markets | run 5 | beats E0 in **3/3**, all CI-lo > 0 |
| OOS single shot (TEST ≥ 2026-01-22) | runs 3, 5 | beats E0 in **3/3** |
| Bear regime, 3 markets | run 5 | **3/3** not worse (US 292 / KR 472 / TW 282 bear days) |
| Bear window, isolated (2021-10..2023-01) | run 7 | +0.00007 vs E0, CI [+0.00005, +0.00008] |
| **Recovery after that bear** | run 7 | **+0.00071 vs E0, CI [+0.00040, +0.00107]** |
| Turnover | all | **0.72–0.83x** E0 — trades *less* |
| Drift (Gate 7) | run 6 | 100.0000% bar and transition match, zero divergent pairs |

### Why this is the strongest result in the program

It wins in **every regime measured** — bull, bear, and the recovery out of a
bear — which is the pattern a real effect makes and a fitted one usually does
not. It **reduces** turnover, so the gain is not bought with extra trading cost.
And it is a **subtraction**: removing a condition cannot introduce a new failure
mode, unlike adding a stop.

### Caveats that remain

- **DSR was never > 0.5 for E1** in any market. Its per-run effect size is
  small; what carries it is consistency across cells, not magnitude in any one.
- Survivorship: the universe is currently-listed names, so 2022 delistings are
  absent. This flatters any exit study.
- Gate 6 (Benjamini-Hochberg across arms) is still unimplemented.

### Recommended path

Ship behind the existing shadow mechanism (`shadow_inflections`,
`scripts/shadow_emit.py`), not directly. Accumulate ≥6 weeks of forward
emissions and compare before touching live strategy definitions. This is the
only remaining evidence that is not a re-look at history.

---

## E2 / E3 / E4 — Chandelier trailing stop: DO NOT SHIP

**What it is:** track the highest high since entry; exit when price falls
`3 × ATR(22)` below it. E2 uses it alone, E3 swaps it for the RSI exit, E4 adds
it to the production exit. Constants are Le Beau's published defaults, not
fitted here.

**The case for it looked strong.** Across the full window it cut max drawdown by
37–41% in all three markets (US −19.4% → −11.4%, KR −29.4% → −18.4%,
TW −21.6% → −12.8%), cleared Gates 1/2/3/4, and posted the program's first
DSR > 0.5 figures.

### What killed it

Run 7 isolated the KR bear (2021-10..2023-01) and, critically, evaluated the
**recovery that followed** as its own out-of-sample slice:

| arm | during the bear | in the recovery | recovery CI |
|---|---:|---:|---|
| E1 | +0.00007 | **+0.00071** | [+0.00040, +0.00107] |
| E2 | +0.00012 | **−0.00013** | [−0.00048, +0.00020] |
| E3 | +0.00010 | **−0.00039** | [−0.00067, −0.00013] |
| E4 | +0.00006 | **−0.00059** | [−0.00082, −0.00039] |

**The sign flips.** E3 and E4 have confidence intervals entirely below zero in
the recovery — not noise. The mechanism is understood: a trailing stop is
whipsaw-sensitive, so it is shaken out on the volatile turn off a bottom and
then misses the advance. It buys drawdown protection and pays for it in
recovery.

A tool whose sign depends on regime needs a regime call to deploy. This program
has one (`regime_tag`, 200d SMA), but conditioning the exit on it would be a new
fitted decision on data already used five times. That is not supportable here.

### What would change this

Not more history. A forward shadow period covering at least one full
drawdown-and-recovery cycle, with the regime conditioning pre-registered before
it starts.

---

## Structural fixes made after this study

Three defects in the process itself, fixed so the next study does not repeat
them:

1. **Gate 1 could report "fail" when it was merely unevaluable.** It requires
   ">= 2 of 3 markets"; a single-market run cannot assess that. Run 7's
   SHIP NOTHING was produced by the *shape of the invocation*, not the evidence.
   Now labelled `UNEVALUABLE (1 market)`.
2. **Results did not accumulate.** Each run overwrote the report, so "have we
   measured this?" had no cheap answer — which is how a re-derivation of run 5's
   data was proposed as new work. Now appended to
   `research/results/stage2_ledger.csv`, keyed by run so repeated looks stay
   visible rather than silently merged.
3. **Gates were specified but not implemented.** Gates 3 and 7 existed only in
   a docstring while runs reported ADVANCE. Both are now code; Gate 6 is still
   outstanding and is flagged as such rather than assumed.

---

## Gate status at close

| gate | state |
|---|---|
| 1 EDGE | ✅ E1 3/3 markets, OOS included |
| 2 TURNOVER | ✅ all arms |
| 3 REGIME | ✅ implemented run 5; E1 passes, E2 passes *in bear* but reverses after |
| 4 DRAWDOWN | ✅ |
| 5 DSR | ⚠️ E2 US-only; **never met for E1** |
| 6 BH | ❌ not implemented |
| 7 ANCHOR | ✅ implemented run 6, zero drift |

Runs: 3 (OOS single shot), 4 (full window), 5 (OOS separated + Gate 3),
6 (Gate 7), 7 (KR bear + recovery). Ledger:
`research/results/stage2_ledger.csv`.
