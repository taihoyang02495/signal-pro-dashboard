# Technical v3, monthly (amendment A1) — results, run 2 (2026-12-08)

**Below bar in all three markets: adopt nothing.** Cumulative trials 152 (DSR basis); TEST opened once.
Source: Mac INVESTMENTS/signal-pro/tech_v3_results/summary.json (run 2; run 1 crashed on loading, no results).
Excess = annualised vs size/duration-matched random books from the same members (50 seeds), after costs.

| market | chosen on TRAIN | TRAIN ex / IR | VAL ex / IR | TEST ex (CI) / IR / DSR | COMMON TEST ex / IR | gates |
|---|---|---|---|---|---|---|
| US | mom12_1 top20 ma10m (= COMMON) | +0.1% / 0.01 | -3.1% / -0.33 | +2.7% (-2.7, +12.1) / 0.29 / 0.02 | same | CI x, regimes ok, DSR x, beat COMMON x |
| KR | mom12_3 top20 ma2m vol (~13 names) | +11.7% / 0.66 | +9.5% / 0.44 | +1.2% (-28.5, +34.4) / 0.04 / 0.005 | +8.2% / 0.46 (VAL -2.4%) | all x |
| TW | hi52 top20 ma6m | +8.2% / 1.09 | +0.5% / 0.06 | +9.7% (-6.5, +25.7) / 0.67 / 0.08 | +12.5% / 0.61 (VAL +6.6%) | CI x, regimes ok, DSR x, beat COMMON x |

Gate 5 (CMP no-harm) not run. Regime splits of 46 TEST months are small samples.
Limits: month-end data only (20d MA, weekly timing, TW limit-up untested); delisted names earn 0 the month after.

## B1 (US-only candidates, 10 trials, cumulative 162) — 2026-12-08
**Below bar: adopt nothing.** TEST window was already seen for US (not clean out-of-sample).
TRAIN best rev1+ma10m IR 0.33 (CI-lo -1.4%); chosen (fewest indicators within 1 SE) mom12_1 no trend filter:
TRAIN +0.9% IR 0.18 | VAL -3.0% IR -0.38 (below all 50 random books) | TEST +3.1% (CI -1.0, +10.6) IR 0.41 DSR 0.035.
52w high, 6-1 momentum and MA distance were all ~0 or negative in TRAIN. Books hold ~115-176 names (enter top 20%, exit below median).
Source: Mac signal-pro/tech_v3_results/summary_B1.json.

## C1 (US daily Yahoo, 8 rules, cumulative 170) — 2026-12-08
**Below bar: adopt nothing.** Coverage 648 validated of 903 ever-members (avg 423 of 502 in panel; survivorship-biased).
TRAIN excess vs random -0.6..+1.2%/yr for all 8 (best pullback IR 0.24); chosen gcross (2 indicators within 1 SE).
gcross: TRAIN 0.0% | VAL -5.0% (all 8 rules negative in VAL, -3.5..-9.2%) | TEST -1.9% (CI -5.8, +2.3), IR -0.37, below all 50 random books.
Hit ratio after costs 37-47% per trade (29-37% vs equal-weight members); payoff 2.3-3.4x. No high-hit-ratio rule.
COMMON daily (12-1 top20 + MA200): TRAIN -0.7%, VAL -5.3%, TEST +1.5%.
Source: Mac signal-pro/tech_v3_results/C1/summary_C1.json.

## D1 (monthly rotation by past-2m win rate / return, US daily Yahoo) — 2026-12-08
**Below bar: adopt nothing.** Cumulative trials 174 (172 + 2 from an independent cross-check implementation on the Mac).
D1_hit (TY's rule): 6.5 switches/yr; TRAIN -1.8% | VAL -8.1% | TEST -0.4% (CI -6.1, +10.2), IR -0.05, DSR 0.002.
D1_ret: TRAIN -1.0% | VAL -9.5% (CI -18.3, -1.3: significantly worse than random) | TEST -4.1%.
Comparators TEST: COMMON +1.5%, MIX (all 9, no switching) -2.5%.
Why: rank of a rule over the past 2 months vs the next month correlates +0.05 (hit) / -0.06 (return); the chosen
rule landed in the next month's top half 43% / 40% of the time (no persistence); switching adds cost.
Source: Mac signal-pro/tech_v3_results/C1/summary_D1.json.

## E1 (COMMON on/off by macro regime, US daily Yahoo) — 2026-12-08
**Below bar: adopt nothing.** Cumulative trials 177.
TRAIN regime means (COMMON ex): PMI Expansion -1.8%, Slowdown +2.0%, Contraction -2.3% (Recovery absent -> off);
rate rising +2.2%, flat -0.3%, falling -16.7%.
TEST excess (CI): always-on +1.5% (-3.8, +12.1); E1_lit (Expansion only) -0.6% (-4.5, +6.6), on 17%;
E1_pmi (Slowdown only) -1.3% (-2.1, 0.0), on 2%; E1_rate (rising only) -2.9% (-4.2, +2.0), on 21%. DSR <= 0.001.
Regime/technical relation flips sign between periods (rate falling: TRAIN worst, TEST best).
Current regime (week of 2026-11-27): PMI Expansion, rate rising.

## F1 (US momentum-indicator search, 9 indicators, Yahoo) — 2026-12-08
**Below bar: adopt nothing.** Cumulative trials 186; owner-requested search after five below-bar runs (post_test).
TRAIN excess: roc63 +0.5%, accel +0.3%, resid_mom 0.0%, voladj_mom 0.0%, tsi -1.1%, rsi14 -1.9%, adx14 -2.0%,
stoch14 -2.5%, macd_hist -3.1% (short oscillators: high turnover, costs). VAL: only macd_hist positive (+1.6%).
Chosen roc63: TRAIN +0.5% | VAL -2.7% | TEST -2.0% (CI -7.2, +4.1), below 96% of random books.
Absolute hit ratio up to 61% (voladj / resid) but excess 0%: wins follow the market; trades beating equal-weight
members 32-45% for all nine.

## F2 (US trend-only rules, selection + timing, Yahoo) — 2026-12-08
**Below bar on both questions: adopt nothing.** Cumulative trials 204.
Selection vs random: TRAIN best 0.0% (mkt_filter, structurally ~0); all 9 negative in VAL; TEST -0.3%.
Timing vs equal-weight buy-and-hold (cash 0%): every rule had lower TRAIN Sharpe than EW (0.91).
Chosen gc50_200 (50/200 golden cross): TEST 4.9%/yr vs 13.6%, Sharpe 0.79 vs 0.97 (diff CI-lo -0.49),
MDD -8.0% vs -17.5%, ~47% invested. Drawdown halves, return falls more: a risk-preference choice, not an edge.
Not tested: holding T-bills instead of 0% cash.

## G1 (MA signal for the dashboard warning, display only; US/KR/TW daily Yahoo) — 2026-12-08
Descriptive, no adoption gate. Trials +12, cumulative 216. Coverage validated US 648/903 (423/502 per day),
KR 339/386 (187/200), TW 313/360 (140/150). Prereg rule (timing book Sharpe - EW in >= 2 of 3 periods):
position -> **close vs MA200** (US, KR 3/3; TW 2/3); alignment -> **MA50/MA200** (US, KR 3/3; TW 2/3).
Every warning book lost to equal weight on return (US TEST 2.7-6.8% vs 14.6%; KR 4.9-12.3 vs 16.2; TW 14.0-19.4 vs 25.7),
MDD roughly halved (US -9..-11 vs -18). Whipsaw (clears higher within 63 sessions) TEST 87-89% MA120/MA200,
56-60% 20/120, 32-39% 50/200. 50/200 misses 16-34% of -20% drawdowns (TW TEST 34%) and warns after ~17-21% drop.
63-session worst drop, warning on vs off: ~equal in all markets. Base rate (US, any member-day): 31% chance of a
further 10%+ drop within 63 sessions; at warning onset 32-33% -> no information. KR/TW TEST: warned names lagged
EW by 1-4% over 63 sessions (TRAIN/VAL 0.3-1.9%; US ~0).
Caveat: the Sharpe rule structurally favours the slower (less invested-out) signal.
Source: Mac signal-pro/tech_v3_results/summary_G1.json.
**Owner decision 2026-12-08 10:59 SGT (below bar vs the prereg pick):** TY chose close vs MA120 + MA20/MA120 alignment
for display (prereg rule picked MA200 + 50/200). Reason given: earlier warning (warned before trough 94-99% vs 89-97%;
87-96% vs 66-84%). MA200 and 50/200 are stored and tracked monthly beside it with the base rate; any rule change
from live results needs a new pre-registration. Display only: no score, rank, weight or entry use.
