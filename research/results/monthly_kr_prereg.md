# Monthly KR cross-sectional book — pre-registration

**Committed before any code of this program.** Gate text, constants, universe
rule, data-timing statements and the power calculation below are fixed. A
change to any of them is a new pre-registration, not an amendment. Verdicts
are read against this file, not against what the code prints.

## Why this program exists

The weekly technical screen (`weekly_screen_decision.md`) returned
`SHIP NOTHING`: the primary arm met the absolute bar and so did a RANDOM
book on the same dates. Price and volume are information everyone has, and
liquid large caps at a one-week horizon are the most crowded place to look.
This program changes all three things the last one held fixed: the
INFORMATION (KR investor flows, point-in-time value, size), the HORIZON
(monthly rebalance, 1-3 month hold) and the COST (turnover ~30-40%/month
instead of ~100%/week — friction falls from ~15-18%/yr to ~3%/yr).

It also removes survivorship: `pykrx` exposes KRX's delisted-ticker table,
so the backtest universe includes names that later died. This repository
has never had that before.

## Universe (fixed)

Per rebalance decision date (last KRX session of each month): names in the
previous month-end's **top 300 by KRX market cap ∪ KOSPI200 ∪ KOSDAQ150**,
KOSPI and KOSDAQ boards, per KRX's own listing table on that date — delisted
names included up to their delisting. Then the exclusions: liquidity (slot
notional ≤ 2% of 20-day KRW ADV), lottery (top within-date decile of 21-day
max daily return), data (open present; no halt — ≥ 3 zero-volume days in
the last 21 excluded). Rail: ≥ 100 eligible names on ≥ 90% of decision
dates. If the rail is not met on the first look at the data, the universe
may be widened to top 400 **before** any factor is computed, and that
change is recorded here; after that, never.

## Book (fixed)

25 names, equal weight at the decision-date equity / 25, long-only, no
hedge, KR only. Decision at the close of the last session of the month;
fills at the OPEN of the first session of the next month (the user's
reservation orders), through `openclock.fill_price` (locked / limit / bad
opens unfillable), slippage per side = `exec_costs.slippage_side` at
$1M / 25 slots (~₩54M per name; ADV floor ≈ ₩2.7bn/day), commission + tax
RT/2 per side. Hold cap 3 rebalances; a name still in the target set is
**kept, not churned**. Sensitivities reported, not gated: top_n ∈ {20, 30},
hold cap ∈ {1, 2, none}, slippage ×2, floor 1% ADV, size-neutral ranks.

## Signals (fixed; every constant is a literature default, none is fitted)

Within-date percentile ranks, higher = buy.

| leg | definition | prior (KR literature) |
|---|---|---|
| **FLOW** | mean of ranks: foreign net buy / market cap summed over 20d and 60d; institutional (기관합계) net buy / market cap over 60d | positive; foreign net buying is the most-cited KR short-horizon predictor, with herding persistence |
| **VALUE** | mean of ranks: B/P = BPS / close; E/P = EPS / close (sign kept — losses rank lowest); dividend yield = DPS / close | positive and strong in Korea |
| **LOWVOL** | rank of −(252-day realized volatility) | positive and strong in Korea (low-vol / low-beta) |
| MOM | rank of 12-1 month return (`s21_raw`) | **weak or negative in Korea** — reported only, never in the composite |
| **COMPOSITE** | mean of FLOW, VALUE, LOWVOL ranks, re-ranked | the primary arm |

Windows: 20d / 60d flows (1 and 3 months); 252d volatility (one year rather
than the literature's three, because the data begins in 2017 — stated, not
tuned); 12-1 momentum. `volume_shock` is closed as a leg (negative in every
market last program). Quality (ROE, accruals) and earnings drift require
DART filing dates and are a **second pre-registration**; adding a leg to the
composite is a new registration.

## Data-timing statements (why this is point-in-time)

- Flows, market cap, shares: the value KRX published for trading day t.
  Never restated.
- **KRX EPS / BPS / PER / PBR / DIV**: the value actually displayed on
  KRX's screen on trading day t — based on the latest confirmed annual
  report, updated as a step function (usually April-May), never
  recomputed backwards. No look-ahead; at most ~15 months stale.
  "Annual-basis, stale-but-PIT." The spike (A0-iv) confirms the step.
- Universe membership is taken from the previous month-end, so no name is
  selected on information from its own selection month.

## Evaluation (fixed)

**Primary: 2018-06 → 2025-12 walk-forward.** ~91 monthly decision dates cut
into k = 8 sequential, anchored folds (`rebalance_folds`, embargo 63
calendar days = the max hold). The composite has no fitted parameter, so all
~91 rebalances are out of sample; the folds measure **consistency across
time blocks**. The simulator runs once over the whole span and the daily
series is cut by fold (no forced liquidation at fold edges — that is how
the book would actually be run).

**Controls on the same dates:** a RANDOM eligible book, 50 seeds, compared
against its **mean** daily series and its distribution of IRs; the KOSPI
open-to-open series; 200 within-date score permutations through the full
simulator.

**Statistics:** daily open-to-open series, circular block bootstrap with
block = 21 (the hold), `effective_blocks = n / 21` printed on every CI.
Paired deltas resample the aligned difference. IR = annualised mean / std of
(book − benchmark).

**Gate (all on the pooled out-of-fold daily series):**
- **W1** COMPOSITE − RANDOM_mean paired block delta, CI-lo > 0
- **W2** COMPOSITE − KOSPI o2o paired block delta, CI-lo > 0
- **W3** IR vs KOSPI > 0.5 pooled AND fold IR > 0 in ≥ 6 of 8 folds
- **W4** COMPOSITE IR above the 95th percentile of the 50 RANDOM IRs AND
  above the 95th percentile of the 200 permutation IRs (this replaces the
  old E6 canary, which failed on any up-window; a relative bar absorbs the
  window's drift)
- **W5** W1 and W2 still hold at slippage ×2 and at a 1%-of-ADV floor
- **W6** mean turnover per rebalance ≤ 0.40 AND cost drag ≤ 5%/yr
- **W7** DSR > 0.5 with arms = every pooled-level trial (the five arms'
  base books and the primary's six variants; *amended, see A1 below —
  originally "every (arm × fold) cell"*); the primary survives
  Benjamini-Hochberg q = 0.10 over the (arm × fold) cells' bootstrap
  p-values plus its own permutation p
- **W8** on pooled bear days (KOSPI < 200-day SMA) the book's EXCESS over
  KOSPI has mean ≥ 0 (absolute ≥ 0 is not required of a long-only,
  unhedged book); CI printed
- **W9** ≥ 95% of fills at participation ≤ 2% ADV; ≥ 100 eligible on
  ≥ 90% of decision dates; **at least one delisted name appears in the
  trade history and the forced/delisted exit path executed** — the
  survivorship-removal evidence
- **W10** `kr_ohlcv` bad opens < 5%; flow and fundamental coverage ≥ 95%
  of (decision date × universe); on the TEST look, cache ≤ 10 trading days
  stale
- **TEST (2026-01-22 → now, ~8 rebalances)**: printed in full with CIs;
  **not a pass condition**. Its only role: if COMPOSITE − RANDOM has CI-hi
  < 0 there, the report carries an `OOS CONTRADICTION` flag.

**Verdict (one phrase):**
- `ADVANCE TO SHADOW` — W1–W10 all pass
- `EDGE UNCONFIRMED` — W4–W10 pass, W1–W3 point estimates > 0 but a CI
  includes 0 or fold consistency < 6/8. Paper shadow only; no capital
  decision. This is the most likely first outcome for a real edge of
  literature size.
- `SHIP NOTHING` — any of W4–W10 fails, or W1 / W2 point estimate ≤ 0.

## Power (stated before the run)

Pooled ≈ 1,900 daily observations / block 21 ≈ 90 effective blocks. The
standard error of an annualised IR is ≈ 1/√7.6 ≈ 0.36, so CI-lo > 0
requires a realised IR ≳ 0.6. A 25-name long-only KR book has tracking
error to KOSPI of roughly 8–12%/yr, so the **detectable excess return is
≈ 5–7%/yr**; versus the RANDOM mean (larger tracking error) ≈ 7–9%/yr.
An IR of 0.3 (≈ 3%/yr) is not detectable and will be reported as "no edge
at ≥ 6%/yr", never as "no edge". The 8-rebalance TEST window has SE ≈ 1.2
and responds only to IR > 2. Fold consistency 6/8 passes with probability
≈ 60–70% at a true IR of 0.5 (per-fold SE ≈ 1.0) — **W3 is the strictest
clause and can fail a genuine edge**; that case lands in `EDGE UNCONFIRMED`
and the 12-month shadow decides.

Literature-size expectations for this composite in Korea are IR 0.4–0.8.
**A real, literature-sized edge passes this gate roughly half the time.**
The structural gain that does not depend on alpha is the 3-4× cut in
friction relative to the weekly design.

## Shadow (after `ADVANCE TO SHADOW` or `EDGE UNCONFIRMED`)

Monthly list on the last KR session, fills recorded at the next open,
scorecard monthly against KOSPI and a regenerated 50-seed RANDOM.
**L1 (3 months)** kill-only: DD > 15%. **L2 (6 months)**: IR > 0 vs both,
modelled slippage within 2× of the user's fills. **L3 (12 months)**: IR > 0.5
point estimate, ≥ 7 of 12 months above the RANDOM median, DD ≤ 20%. No
CI-lo > 0 clause at 12 months — it would be unpassable and would be
pretending.

## Amendments (each dated; none after a real-data run)

**A1 — 2026-09-15, before any real-data run** (the KR backfill had not yet
produced a dataset; the only runs were the synthetic null and positive
controls). W7's deflation set was specified as "every (arm × fold) cell".
Those cells hold ~1/8 of the pooled sample, so their dispersion is ~√8
wider than that of the pooled statistic being judged; the expected maximum
built from them deflated a planted IR of +4.7 (W1–W5 all passing) to DSR
0.000 on the positive control. A deflation set must consist of statistics
of the same kind and sample size as the one judged. W7 now deflates over
the eleven pooled-level trials (five arms' base books, six primary
variants); the (arm × fold) cells remain in the BH set unchanged. No
threshold moved. Anything found after a real-data run is a new
pre-registration, not an amendment.

**A2 — 2026-09-16, data fact recorded before any real-data run, no rule
change.** KRX publishes EPS = 0 and PER = 0 for loss-making companies and
BPS = PBR = 0 where book value is negative or not computed (real 2018
cross-sections: EPS = 0 on 18% of universe rows, BPS = 0 on 3%, no
negative EPS anywhere). The E/P and B/P legs therefore cannot separate a
loss from break-even: every such name takes the value 0 and sits, tied,
below every positive-earnings name — which is what "losses at the bottom"
already prescribed, now with ties rather than an ordering among losses.
DPS = 0 (28%) is a genuine zero. Investor-flow rows absent from a KRX
investor table (0.2–0.4% of universe rows for foreign/institution) are
read as zero net purchase, as the panel code already did.
