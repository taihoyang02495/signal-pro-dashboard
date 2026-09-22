# Weekly technical screen — pre-registration

**Committed before any code.** Everything below is fixed in advance: the cost
arithmetic, the priors, the gate text. A later change to the gate is a new
pre-registration, not an amendment.

## The user's bar, and what it implies

The success bar is **net trade win rate ≥ 60% AND annualized portfolio Sharpe
≥ 1.5**, max drawdown ≤ 20%, long-only, ≤ 10 concurrent names on $1M, hold
1–2 weeks with a signal-based exit, entry at the next OPEN, across US/KR/TW.

What 60% net means per trade, assuming a 30% annualized single-name vol and
normal-ish returns (P(win) = Φ(μ/σ) → μ = 0.253σ):

| hold | single-name sd | net/trade implied by 60% win | net/yr (fully invested) | trade-level Sharpe | gross/trade needed (US all-in RT) |
|---:|---:|---:|---:|---:|---:|
| 5d | 4.2% | 1.07% | 54% | 1.80 | 1.47% |
| 10d | 6.0% | 1.51% | 38% | 1.27 | 1.91% |

The 60% clause is the stronger of the two conditions. Ten-name diversification
lifts the portfolio Sharpe above the trade-level figure, but the per-trade
mean is what the win rate pins, and ~1–1.5% net per week is 3–5× anything
documented for long-only large-cap weekly effects.

## Cost hurdle by market and hold

Commission + tax from `research/harness/costs.py` (verified 2026-06-12);
slippage per side is a conservative large-cap default (US 10bp, KR/TW 15bp)
that the bake-off runs at ×1, ×2 and ×4 because opening-auction participation
cannot be measured from daily bars.

| market | hold | round trips/yr | commission+tax RT | slippage RT (×1) | all-in RT | annual drag (×1) | annual drag (×2 slip) |
|---|---:|---:|---:|---:|---:|---:|---:|
| US | 5d | 50 | 20bp | 20bp | 40bp | 20% | 30% |
| US | 10d | 25 | 20bp | 20bp | 40bp | 10% | 15% |
| KR | 5d | 50 | 40bp | 30bp | 70bp | 35% | 50% |
| KR | 10d | 25 | 40bp | 30bp | 70bp | 18% | 25% |
| TW | 5d | 50 | 50bp | 30bp | 80bp | 40% | 55% |
| TW | 10d | 25 | 50bp | 30bp | 80bp | 20% | 28% |

At 5-day holds, KR and TW pay 35–40% a year in friction before any slippage
sensitivity. No documented large-cap weekly effect clears that.

## Priors — what this repository already measured, at the OPTIMISTIC clock

Every number below was struck at `entry_lag=0` (fill at the signal's own
close), which for a counter-trend signal is the ceiling: it captures the
bid-ask bounce / closing-print reversal (Kaul–Nimalendran 1990; Conrad–
Gultekin–Kaul 1997). Moving to an open fill can only lower them.

| candidate | what it was | TEST 10d index-relative hit |
|---|---|---:|
| S13 | ungated loser buy: Cl < bb_lo & RSI < 25, bear-permitted | 46% [37, 54] |
| S17 | 3-day reversal, per-ticker percentile, Cl > e200 gate, max hold 5 | 43% [41, 46] |
| S20 | volume shock (Vo > 3×va20 & \|move\| > 5% up), buy next day | **32%** [25, 39] — worst of 22 |
| meanrev family | S4/S5/S6/S9-mr, live n=76 | 61% live → **47% on replay n=746** (= base) |

Source: `research/results/candidate_bakeoff.md`, `confidence_granularity.md:35`,
`family_taxonomy.md:41-42`. The honest prior for a 1-week reversal screen in
this universe starts from 43–46%, not from the literature's small-cap numbers.

Literature-consistent expectation for this exact object (long-only, top
250/150/100 by cap, weekly cross-sectional reversal, open fills, net of cost):
net win rate 51–55%, per-trade net mean 0–0.3%, index-relative Sharpe ~0–0.5,
absolute Sharpe 0.3–0.8 mostly from beta in a bull window; KR/TW plausibly
net negative. **The prior that the bar is met on merit is well under 10%.**

## The trap this pre-registration exists to prevent

An 8-month bull TEST window can show an ABSOLUTE net win rate of 58–62% and an
absolute Sharpe above 1.5 from market drift plus survivorship alone. Live US
BUYs showed 63% gross at 10d against 59% index-relative; KR 55% gross against
40% relative. A pass on the absolute bar over that window is expected to be
beta. Therefore the gate requires the absolute numbers AND a paired excess
over a RANDOM eligible book and over the index on the same dates.

## Known measurement limits (stated, not fixed)

- **Cache end date is unknown.** `replay_champion.py --mode prices` never
  tops up an existing CSV; every series ends on its first-fetch date. The
  report prints max(date) per market and refuses a TEST verdict if it is more
  than 10 trading days stale.
- **Growth-into-universe survivorship.** The universe is today's top-N seed
  list applied to 2018–2026. A point-in-time top-200/100/60-by-dv60 universe
  is reported alongside; the delta is the flatter.
- **Opening-auction participation** cannot be measured from daily ADV; the
  ×4 slippage row and the 0.5%-of-ADV floor row are the proxy. The only real
  measurement is the user's own fills (`fill_price_user`).
- **No earnings dates, no KR/TW flow data** with free history. Neither is in
  the backtest. Entries whose signal week contains a |1-day move| > 8% are
  flagged, not excluded.
- **TEST cannot confirm the bar.** SE of an annualized Sharpe over ~0.63 years
  is ~1.25; separating 60% from 55% needs ~600 trades (~2 years of a 10-slot
  book). 12 weeks of shadow catches a disaster (< 40%) or a home run (> 75%).

## Pre-registered gate

Evaluated on the primary arm **R** (1-week cross-sectional index-adjusted
reversal, ranked ascending within (date, market)), exit E-signal (hold ≥ 5 and
percentile < 0.50 at a close → next open; hold == 10 → 11th open), exclusions
on (MAX21 top decile; position ≤ 2% of 20d ADV; data-quality), bear hedge on,
slippage ×1, $1M / 10 slots. TRAIN 2018-06-01..2025-12-31, TEST ≥ 2026-01-22
with a 5-bar embargo. TEST is looked at once; the run id goes in the report.

**User's bar (reported as-is):**
- B1 net trade win rate ≥ 60% (Wilson CI alongside)
- B2 annualized Sharpe of the daily open-to-open series ≥ 1.5 (block-bootstrap
  CI alongside; CI-lo > 0 is NOT required — unpassable at this TEST length)
- B3 max drawdown ≤ 20% on TEST and on the full window, hedge on

**Edge conditions (beta, chance and instrument error ruled out):**
- E1 paired block delta vs the RANDOM eligible book, CI-lo > 0
- E2 paired block delta vs the index open-to-open series, CI-lo > 0
- E3 realized TEST Sharpe above the 95th percentile of 200 within-cross-section
  score permutations run through the full simulator
- E4 edge survives the microstructure controls: entry at Open t+2 (skip a day)
  and formation return on (High+Low)/2 midpoints — if it vanishes under either,
  it is bid-ask bounce
- E5 E1–E3 still hold at slippage ×2 and liquidity floor 1% of ADV
- E6 within-cross-section permutation canary collapses simulated win rate to
  ≤ 53% and Sharpe to ≤ 0.3
- E7 DSR > 0.5 with sr_var across the 9 (arm × market) TEST Sharpes, daily
  series only; primary survives Benjamini–Hochberg q = 0.10 over the 9
- E8 TRAIN bear-regime (index < 200d SMA) net mean daily return ≥ 0 where
  bear days ≥ 20; TEST bear clause is N/A if TEST bear days < 20 (printed)
- E9 capacity: ≥ 95% of fills at participation ≤ 2% of ADV20; ≥ 30 eligible
  names per market on ≥ 90% of dates (TW may fail this — reported, not padded)
- E10 open_quality per market and per index < 5% bad bars; price cache max(date)
  within 10 trading days of the run

**Verdict (one word):**
- `ADVANCE` — B1–B3 met at the point estimate AND all of E1–E10
- `EDGE BELOW BAR` — all of E1–E10, B not met. A distinct, honest outcome;
  shadow proceeds.
- `SHIP NOTHING` — any of E1–E10 fails. The power curve labels it "no edge
  at ≥ X%/trade" or "underpowered".

Arms V (volume shock, descending) and RV (reversal among the low-turnover half)
run alongside for reporting and multiplicity; they are not the primary.

## Live shadow gate (the scorecard is the only judge; evaluated only at checkpoints)

- **L1** at the later of week 8–12 or n ≥ 40 closed trades — kill switch only:
  stop if win-rate CI-hi < 50%, realized DD > 10%, or primary-minus-RANDOM
  paired delta CI-hi < 0. Any capital decision here is the user's explicit
  choice, not a pre-registered outcome.
- **L2** at week 26 or n ≥ 120: win CI-lo > 50%, Sharpe point > 1.0, DD < 15%,
  beats RANDOM (CI-lo > 0). Modelled slippage within 2× of ≥ 20 user fills.
- **L3** at week 52 or n ≥ 200: win point ≥ 60% with CI-lo ≥ 52%, Sharpe point
  ≥ 1.5 with block CI-lo > 0.5, DD ≤ 20%, beats RANDOM. **Only here** is the
  60%/1.5 bar declared met, and only at the point-estimate level.
