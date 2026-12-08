# CMP weekly vs monthly rebalance — result

**Weekly FAILED the pre-registered no-harm bar: 0 of 3 markets pass (weekly net CAGR below monthly in all 6 market-period cells).** Every difference is inside ±1 standard error, so by the pre-registered rule this is also "no evidence of a difference"; simpler (monthly) wins within error.

Pre-registration: research/results/cmp_weekly_prereg.md (commit e5f9b1e, before the run). One trial; 3-layer cumulative trials 152. In-sample for every design choice except cadence (TEST 2023-26 already opened for cmp-v2). Run 2026-12-08, research/harness/v2_research/weekly_bt.py.

| Market | Period | Weekly net | Monthly net | Weekly gross | Monthly gross | Cost/yr W / M | One-way turnover/yr W / M | MDD W / M | Diff t |
|---|---|---|---|---|---|---|---|---|---|
| US | 5y | 13.3% | 14.4% | 15.5% | 16.6% | 1.9% / 1.9% | 2.30 / 2.29 | -19.8% / -15.0% | -0.33 |
| US | 2011-26 | 12.1% | 13.4% | 14.2% | 15.5% | 1.9% / 1.9% | 2.19 / 2.11 | -32.2% / -24.3% | -0.45 |
| KR | 5y | 5.0% | 7.8% | 11.6% | 14.1% | 6.1% / 5.7% | 2.19 / 2.07 | -41.1% / -36.9% | -0.90 |
| KR | 2011-26 | -0.6% | 0.6% | 5.3% | 6.3% | 5.7% / 5.6% | 2.05 / 1.98 | -59.9% / -53.5% | -0.82 |
| TW | 5y | 13.5% | 16.1% | 18.0% | 20.5% | 3.9% / 3.8% | 2.06 / 2.01 | -45.5% / -39.4% | -0.62 |
| TW | 2011-26 | 14.8% | 15.2% | 19.7% | 20.0% | 4.2% / 4.1% | 1.98 / 1.90 | -45.5% / -42.8% | -0.30 |

Reading:
- Cost is not the reason. With a 13-week average score, weekly turnover and cost are within ~5% of monthly. The gap is in gross return: weekly re-ranking trades on short-lived score moves (inference; not tested separately).
- Weekly drawdowns are deeper in all six cells.
- Not verified: weekly consensus history (revision and other Bloomberg metrics are monthly, carried within the month); names without a validated Yahoo series are excluded from both books (US 5y 557/610 names, KR 247/256, TW 230/240), so levels differ from the cmp_backfill numbers; fills at the decision-date close for both cadences.

Owner decision is pending (weekly live below bar with monthly shadow, or monthly trading with weekly score display).
