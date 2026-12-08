# Signals DB phase 2: which fundamental/style changes to show (pre-registration)

Written 2026-12-08, before any of the data below was looked at. Owner request (TY,
2026-12-08): the Signals DB timeline shows the changes captured by fundamental and
style-factor scores beside the technical transitions; thresholds are set by research,
not chosen by hand.

## Hardest reading first

This is a display rule, not a trading rule. The scores these changes come from failed
their pre-registered bar (3-layer TEST: adopt nothing; weekly cadence is live below
bar). The technical counterpart (G1) found state changes carry about no forward
information. The expected result here is the same: no change type tells anything about
the next 20 sessions, and the thresholds end up as "rare, large change" cut-offs. The
page must then say so on every row, as phase 1 does.

## What is tested

Universe and scores: exactly the live weekly checklist path
(`research/harness/cmp_weekly.py`, rule cmp-v2.1): Bloomberg monthly panel as of each
weekly decision date, momentum and low volatility from daily closes, regime-weighted
composite; rank = 13-week average score among investable names. Names without a
validated Yahoo series are dropped (as `v2_research/weekly_bt.py`). Weekly decision
dates = last session of each week.

Change types, comparing a name's checklist row with its row one week earlier:

| id | change | threshold |
|---|---|---|
| A | rank band: top 20 / 21-30 / outside 30 (or unranked) | none: the CMP rule's own bands |
| B | composite score before smoothing (`score_raw`), week-over-week | k |
| C1-C6 | factor z, week-over-week: revision, growth, quality, value, momentum, lowvol | k |
| R | market regime state (PMI phase, rate state) or style weights | none: always shown |

k grid (per type and market): the 90th, 95th and 99th percentile of |change| over
TRAIN. Direction: up = better band or positive change.

Trials: A 1 + (B + C1..C6) 7 x 3 k = 22 per market. R is shown without a test. New
workstream `signaldb`; cumulative 22 after this run. Deflated Sharpe does not apply
(no return series is traded); multiple testing is handled by Benjamini-Hochberg below.

## Outcome and test

Outcome: excess return over the next 20 sessions from the decision-date close, against
the equal-weighted investable universe of that date (same horizon as the phase 1
technical hit table). Hit: up change and excess > 0, or down change and excess < 0.
Base rate: the share of all (name, date) rows in the same dates with excess > 0 (up)
or < 0 (down).

Overlap: weekly dates with a 20-session outcome overlap. The test uses every fourth
weekly date (offset 0, about one outcome window apart); offsets 1-3 are the robustness
check and must show the same sign of (hit rate - base).

Test per cell (type x k x direction x market): exact two-sided binomial p against the
base rate; Benjamini-Hochberg at q = 10% across all cells of one market and split
(same q as phase 1).

Splits: TRAIN 2011-01-01..2018-12-31, VAL 2019-01-01..2022-12-31, TEST
2023-01-01..2026-11-30. TEST was already used to design the scores themselves
(lessons.md item 1), so it is in-sample for the scores; it is reported once and not
used for any choice here.

## Decision rule (fixed now)

Per change type and market:

1. A k is informative when its TRAIN cell survives BH, VAL has the same sign with
   one-sided p < 0.10, and offsets 1-3 agree in sign.
2. If one or more k are informative, use the one with the largest |VAL hit - base|.
   Rows of that type get the verdict from the phase 1 rule (higher / lower than base).
3. If none is informative, use the TRAIN 95th percentile, and label the rows
   "큰 변화 (예측 신호 아님)".
4. Rank band (A) and regime (R) rows are always shown; A gets the same test and label
   rule without a k.

Also reported: changes per week per market in the default scope (CMP holdings + top 30
non-held) at the chosen k. TY reads this as a morning scan, so a count above ~10 per
market per week is flagged to him; it does not change k without a new pre-registration.

## Output

`research/results/signaldb_fs_thresholds.json` (per market and type: k, informative
flag, TRAIN/VAL/TEST hit, base, n, p) read by `lib/signaldb_fs.py`, plus
`research/results/signaldb_fs_result.md`. Runner:
`research/harness/signaldb_fs_eval.py`, on the Mac (panel and daily closes are not in
the repo).

## Not tested

Size of changes in the detail panel (factor heatmap, rank path, contribution bars): these
show levels and history, with no threshold.
