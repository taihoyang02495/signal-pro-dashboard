# Fundamental + style-factor screen — pre-registration

**Committed 2026-12-06, before any data is pulled and before any code.** The
design was agreed with TY in a 2026-12-06 interview; the full design document
(Korean) is the project's "Signal Pro 3-레이어 스크리닝 설계서". Everything in
"Fixed now" below is final. A later change to a fixed item is a new
pre-registration, not an amendment.

## Question

Does a monthly-rebalanced, long-only, per-market book built from sector-neutral
fundamental and style-factor z-scores (optionally tilted by a US 10Y rate regime,
optionally timed by BUY flips) beat a random book of the same size, net of
costs, over a 3-month (one-quarter) horizon, in US, KR and TW?

## Priors (stated so they can be wrong)

- Most likely outcome: **adopt nothing.** A2, Stage 0 and the weekly screen all
  landed at random.
- Factor timing on macro variables has weak published support (AQR 2017;
  Ilmanen et al.). The regime tilt is expected to add nothing over static weights.
- Published quality premia are long-short (QMJ US 1957–2016: 0.29%/month,
  t=3.62); a long-only top-N book should capture less.
- A 10-name equal-weight book has roughly ±9.5%/yr of luck vs random
  (30% idio vol / √10; estimate).

## Data

Bloomberg via Citrix (bloomberg-citrix route), month-end, 2010-01 → 2026-11.
Universe = historical index members at each month-end: S&P 500, KOSPI 200,
and for Taiwan the top 150 TAIEX (TWSE Index) members by market cap at each
month-end (approximates TWSE 50 + Mid-Cap 100, whose member history Bloomberg
does not serve on this route; amended 2026-12-06, see log). Excluded:
preferreds, ADRs, listings < 1 year (first price date, since EQY_INIT_PO_DT is
often missing).
Fundamentals (ROE, BPS etc.) enter only after their announcement date; where
no announcement date is available, period end + 60 days (quarters) or + 90 days
(fiscal years). Financials skip EBIT / EBITDA / gross-profit metrics (no
consensus or not applicable).
Returns in local currency, total return. Entry at the next session's open.

## Fixed now

| item | value |
|---|---|
| Splits | TRAIN 2010-01–2018-12 · VALIDATION 2019-01–2022-12 · TEST 2023-01–2026-11 |
| TEST | looked at **once**, after the adoption bar is written into this file |
| Null | ≥ 1,000 random books, same dates, same N, same costs |
| Significance | 95th percentile of the null; multiple testing via Deflated Sharpe Ratio (Bailey & López de Prado 2014) on the logged number of trials |
| Regime condition | positive vs random in ≥ 2 of 3 rate regimes (rising / falling / flat) |
| Selection rule | within statistical error, the simpler candidate wins (equal weight, literature default) |
| Liquidity | USD 100mn per market; position ≤ what exits in 20 sessions at 15% ADV (ADV = 30-day average traded value). Applied at every rebalance as an investability filter: a name whose N-book position could not exit is skipped and the next rank fills |
| Costs | `research/harness/costs.py` commission + tax; slippage US 10bp / KR·TW 15bp per side, plus square-root market impact on order size vs ADV; also run at ×2 slippage |
| z-score | winsorize, z, sector re-standardize within market × GICS sector, clip ±3; a factor is dropped for a stock if ≥ half its metrics are missing |
| Live stop rule | 12-month cumulative return below random AND in the bottom 10% of the random distribution → stop and review |
| TEST failure | conclusion is "adopt nothing"; no retry on this history; shadow-only from then |

## Candidates (TEST set — no additions)

5 layer combinations × 2 entry modes × 3 book sizes = 30:
- layers: fundamental only · style static · style + regime tilt ·
  fundamental + style static · fundamental + style + regime tilt
- entry: (a) rank only · (b) rank + BUY flip timing
- N: 10 / 20 / 30

## Chosen in TRAIN or VALIDATION (coarse grids, 3–4 values each)

Exit buffer (1.5/2/3×N) · layer weights (1/3 each as baseline) · per-market
shrinkage to common weights (100/50/0%) · winsorize (1/99, 2.5/97.5, 5/95) ·
min sector size (5/10/15; smaller sectors use market-wide z) · metric weights
(equal vs IC) · revision windows (1/3/6m) and revision speed / acceleration /
breadth / dispersion-scaled / target-price variants · momentum (6–1, 12–1) ·
vol window (6/12m) · rate-change window (1/3/6/12m) and weight (50/70/100%,
TY prior 50%) · flat-regime band (±0.25/0.5/0.75 sd) · tilt size (0 always
included) · scoring (winsorized z / rank z / 2022 0–3 buckets as baseline) ·
weighting (equal vs z-proportional, cap 1.5/2/3×) · SELL-flip exit (hold to
rebalance vs exit next open). The adoption bar (random + X %p/yr) is set in
VALIDATION and written here before TEST.

## Factors

Value · Growth · Profitability (ROE, ROE−COE, EVA, GP/A) · Safety (ROE range/sd,
FCF sd, leverage) · Earnings Revision · Momentum · Low Vol · Dividend. Size
excluded. Candidate add-ons: accruals, net share issuance, payout, consensus
target-price upside.

## Amendment log

- 2026-12-06 (before any research data): Bloomberg pilot pull (30 names, field
  and history check; return series pulled for those 30 but not analysed)
  showed FTSE TW50 and MSCI Taiwan member history = "Field Not Applicable".
  Taiwan universe changed to TAIEX top 150 by market cap at each month-end
  (owner's choice). Liquidity rule changed from 5 to 10 sessions at 15% ADV
  (owner's choice); at current ADV, names failing at a 10-name book:
  KOSPI 200 37% (54% at 5 sessions), TAIEX top 150 9% (20%). Announcement-date
  lag and financials metric rule added to prevent look-ahead and empty fields.
- 2026-12-06 (still before any research data): owner changed the liquidity
  rule to 20 sessions at 15% ADV to make it nearly non-binding. At current ADV,
  names failing at a 10 / 20 / 30-name book: KOSPI 200 25% / 13% / 7%,
  TAIEX top 150 1% / 1% / 0%.
- 2026-12-06 (data pulled; written while TRAIN runs, before VALIDATION or TEST is
  looked at). What the first full pull can and cannot support, and how the code
  (research/harness/fs_panel.py, fs_screen.py, fs_run.py) handles it:
  1. **Entry timing.** Only month-end data were pulled, so books trade at the
     month-end close used for scoring, not the next session's open. This flatters
     results by the one-session gap; the ×2 slippage run is the partial check.
  2. **BUY-flip entry (mode b) and SELL-flip exit are not tested.** They need daily
     prices for every historical member (2010+); this pull has none. Only entry
     mode (a), rank only, is run. The candidate set in this pass is therefore
     5 layer combinations × 3 book sizes = 15 per market.
  3. **Random null is turnover-matched.** Redrawing random scores each month turns
     ~80% of a book over and costs ~20%/yr in KR at USD 100mn (measured on KR TRAIN),
     a null no real book faces. Each random book instead replaces, each month, the
     same number of names the strategy replaced (names leaving the investable set
     first), same N, same dates, same investable filter, same costs.
  4. **ROE−COE and EVA are omitted.** COE needs beta and an equity risk premium
     that were not pulled; with one COE per market they equal ROE after sector z.
  5. **Not run in this pass (equal weights and common parameters stand, per the
     "simpler wins" rule):** IC-weighted metrics, z-proportional position weights,
     market-specific weights, the TP-upside / accruals / issuance add-ons.
  6. **Sector** = current GICS sector (BDP); names Bloomberg gives no sector for
     (mostly delisted, ~16% of US rows) use market-wide z.
  7. **Fundamentals lag**: no announcement dates were pulled, so the fallback applies
     (period end + 60 days; + 90 days for December period ends).
  8. **Delisting**: a missing next-month total return counts as 0 (cash); 0.5–0.7%
     of US/TW rows.
  9. **Impact**: square-root law, cost = 0.5 × daily vol × √(order / ADV), daily vol
     from 12-month monthly vol; ADV = monthly TURNOVER / exchange sessions.
  10. **Layers**: fundamental = Growth, Profitability, Safety, Revision; style =
     Value, Momentum, Low Vol, Dividend (regime tilt applies to style only).

## Adoption bar (written after VALIDATION, before TEST is run) — 2026-12-06

TRAIN choices (research/results/fs/train_choices.json, 57 trials logged): z-score,
winsorize 2.5/97.5, min sector 10 (rank-z was +0.0004 IC, inside the "simpler wins"
margin), exit buffer 1.5×N (+1.2%p/yr over 2×N in TRAIN), revision window 1 month,
momentum 12–1, vol 12m, regime = US 10Y 6-month change beyond ±0.75 sd, tilt size 1.0.
VALIDATION (val_results.json): 45 books; none reached Deflated Sharpe ≥ 0.95
(highest 0.37, KR style N=20). The regime tilt did not beat static style in KR or
US in VALIDATION.

**Candidates that go to TEST for adoption** (VALIDATION percentile vs null ≥ 0.90):
US F/10 · KR S/10, S/20, S/30, FS/10, FS_tilt/10 · TW F/30, S/20, FS_tilt/30.
All 45 books are still run and reported in TEST; only these nine can be adopted.

**Bar (all must hold in TEST, 2023-01 → 2026-10, 46 months):**
1. Excess CAGR over the median turnover-matched random book ≥ X, where X is the
   VALIDATION 95th-percentile spread of the random books for that book size:
   **X = 8.6%p/yr (N=10), 5.9%p/yr (N=20), 4.7%p/yr (N=30)**. Equivalently, above
   the 95th percentile of 1,000 random books.
2. Deflated Sharpe ≥ 0.95 on the excess series, counting every trial so far
   (57 TRAIN + 45 VALIDATION + 45 TEST = 147).
3. Excess still ≥ 0 at ×2 slippage.
4. Regimes: TEST holds 36 flat, 9 rising and 1 falling month, so "≥ 2 of 3" cannot
   be judged on TEST alone. Rule: excess > 0 in every regime with ≥ 6 TEST months
   (flat, rising), and in ≥ 2 of 3 regimes over VALIDATION + TEST combined.
A candidate that fails any item is not adopted. If none passes: "adopt nothing",
per the TEST-failure rule above.
