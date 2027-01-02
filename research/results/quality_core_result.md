# Quality-core test: result

**Paper only, same TEST window. The bar FAILED (1 of 3 markets, 2 needed): no paper book, adopt
nothing.** 33 trials, 3-layer cumulative 185; Deflated Sharpe US 0.13, KR 0.07, TW 0.23.
Pre-registration: quality_core_prereg.md (commit 144e871, before the run). Run 2026-12-31,
research/harness/quality_core.py; numbers in fs/quality_core_results.json. Source: Bloomberg
monthly panel to 2026-11-30.

## Beliefs against the data

| Belief | US (2011-11 on) | KR (2014-11 on) | TW (2012-03 on) | Reading |
|---|---|---|---|---|
| Lasting ROE beats the universe, 12m | 0.0%p, t 0.0 | -2.4%p, t -1.4 | +0.7%p, t 0.4 | not supported |
| Same, 36m | +1.5%p, t 1.0 | **-6.0%p, t -3.0** | +4.2%p, t 0.8 | not supported; KR is the reverse |
| Cyclical winners, 36m | **-5.9%p, t -4.5** | +2.9%p, t 0.7 | +1.7%p, t 0.6 | US lagged |
| Lasting ROE, share of universe falls / rises | 0.95 / 0.97 | 0.77 / 0.82 | 0.89 / 0.98 | smaller falls in all three, small in US |
| Cheap minus dear within lasting ROE, 12m | -0.2%p, t -0.1 | +2.3%p, t 0.9 | -0.1%p, t 0.0 | not supported |
| Upgraded minus downgraded EPS, 1m | 0.0%p, t 0.0 | +0.6%p, t 1.5 | **+0.9%p, t 3.1** | supported in TW |

Bold = passes Benjamini-Hochberg at 10% across 24 tests.

## Candidate book (20 lasting-ROE names, sold only when the ROE record breaks)

| | US | KR | TW |
|---|---|---|---|
| Net CAGR, full period | 13.3% | 8.3% | 12.9% |
| Median random book | 13.2% | 8.2% | 12.1% |
| Index total return | 14.6% | 12.5% | 15.8% |
| Sub-periods above random | 1 of 3 | 2 of 3 | 2 of 3 |
| Max drawdown, book / index | -30.2% / -23.9% | -29.3% / -40.2% | -26.4% / -25.8% |
| Bar | fail | pass | fail |
| Turnover, one way per year | 11% | 25% | 17% |
| Cost per year | 0.1% | 0.6% | 0.3% |
| Median holding, months | 48 | 27 | 20 |

## What the numbers do not say
- The 36-month tests hold only 9 to 12 years of start dates, about 3 to 4 windows that do not
  overlap. Their t values overstate what is known.
- Low power in US: the hurdle (US 10Y + 5%p) is easy, 62% of names clear it, so C is close to the
  universe. It was not tuned after the run.
- ROE persistence is the result of a moat. Intangibles, switching costs, cost advantage, scale and
  network effects were not measured. Leverage lifts ROE too (US median 2.9x in C, 2.7x in the rest).
- One hurdle for three markets; no country risk premium, no beta.
- Index members only, so quality that never entered an index is absent. A missing last return after
  delisting counts as zero.
- Prior expectations: downside protection in US (0.65), belief 1 significant somewhere (0.35: only
  with the wrong sign), bar met (0.35: no).

## Consequence
The quality status is shown on /portfolio as a description of what is owned. It does not enter the
rank. A different definition of quality is a new pre-registration with fresh forward data.
