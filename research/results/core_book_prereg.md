# Core paper book: pre-registration

Written 2026-12-31, before any name is chosen, any thesis is written or any claim is scored.

**Paper only.** This book does not move money and does not change the live model
portfolio, its scores or its weights. It follows a rule that failed: buying lasting high
ROE missed its bar (quality_core_result.md, 185 cumulative trials in the 3-layer
workstream). This book therefore tests judgement, not that rule.

## Question

Do written, probability-weighted judgements about companies carry information beyond a
simple base rate? The test is on forecasts. Returns are reported but do not decide.

## Book

- Up to 10 names from the US, Korea and Taiwan, chosen by the owner. Fewer is allowed.
- A name enters only with a complete thesis (core-stock-thesis skill): moat evidence,
  ROE against cost of equity, intrinsic value range, bull/base/bear probabilities,
  numbered sell conditions and 3 to 4 scored claims. Verdict must be QUALIFIED BUY.
- Entry: first open of the local market after the thesis file is final. Each name takes a
  fixed 10% slot in USD. Empty slots sit in cash at 0%, shown separately.
- New names may enter until 2027-06-30. No averaging in, no resizing.
- Exit: next local open after a written sell condition is met. Rank, daily price moves and
  the macro regime are not exit reasons. A fall of 25% from entry forces a full review
  within 5 sessions, not a sale. An exit without a met condition is allowed, but is logged as
  "discretionary exit" and counted.
- Sell conditions can be added, never loosened or removed.
- Costs from research/harness/costs.py. Local total return, and USD for the whole book.

## Claims

- Every thesis adds 3 to 4 claims a quarter to the prediction ledger (workstream
  `core-thesis`), each with a resolve-by date and a source that settles it.
- Each claim also records a **reference probability**, written first: the historical base
  rate, or the consensus-implied probability, with its source. It goes in the ledger's note
  as `ref=0.55; <source>`. A claim without one is not scored.
- At most 20% of claims may have a probability above 0.90 or below 0.10.
- Once logged, a claim is not edited. A changed view is a new row that names the old id. The
  first probability is the one scored for the bar.
- Names judged HOLD-IN-REVIEW or REJECT also get claims, scored apart and not in the bar.

## Window and bar

Window: 12 months from the first entry. Claims count if they resolve inside it.

Pass needs all three:

1. At least 100 resolved claims, from at least 7 companies.
2. Mean Brier score better than the reference probabilities, with the lower end of a 90%
   interval above zero. Interval: bootstrap that resamples companies, 10,000 draws, seed 1.
3. Mean Brier score below 0.25, the score of saying 50% every time.

If fewer than 100 claims resolve, the result is "not enough evidence", not a pass.

Stop: at 100 or more claims with a mean Brier above 0.25, the book closes. Nothing is
decided before 100 claims.

A pass means the judgement deserves a larger test. It is not a case for real money.

## What the test can and cannot see

Simulation of the bar with 10 companies and 14 claims each (1,500 runs; the inputs are
assumptions, not data):

| Forecaster | Passes condition 2 |
| --- | --- |
| No skill, only noise around the base rate | 1% |
| Some skill, some noise | 51% |
| Good skill, little noise | 76% |
| Perfect knowledge of the true odds | 71% |

So a pass is hard to get by luck, but a skilled forecaster still misses about one time in
three. A miss is weak evidence against skill.

Returns are weaker still. A 10-name book has about 9.5 percentage points a year of
stock-specific noise (estimate: 30% per name, equal weight), so a true edge of 5 points
would need about 14 years to reach t = 2.

## Reported beside it, not used to decide

- Each name against its local index from the same entry date.
- 1,000 random books with the same markets, entry dates and slot count.
- The live weekly model portfolio, its monthly shadow and the index.
- HOLD-IN-REVIEW and REJECT names from the date of the verdict.
- Discretionary exits: what the name did afterwards.

## Trials

One design, no variants, and no historical data used. It adds one trial to the 3-layer
workstream when the window ends (185 becomes 186, plus anything run in between). Deflated
Sharpe will be reported for the returns with that count.
