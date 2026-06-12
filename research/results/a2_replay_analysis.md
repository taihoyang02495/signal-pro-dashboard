# A2 replay analysis — 2-year reconstruction of the current mechanism

38k weekly cursor observations, 387 tickers, 2024-06 → 2026-06 (US + KR). Engine and score() unmodified.

## 1. Data-snooping test — does the in-sample score predict forward strategy performance?

Within each (ticker, cursor), Spearman correlation between the 12 strategies' in-sample scores and their realized NEXT-QUARTER returns (n=8373 non-overlapping windows):

- **Mean ρ = 0.064** (US 0.054, KR 0.092)
- Champion's realized rank among the 12: **mean 6.2** (random = 6.5); in realized top-3: 21.4%; in realized bottom-3: 15.3%

## 2. Selector comparison — is best-of-12 selection worth anything?

| Market | Selector | Ann. return | Ann. Sharpe | Avg exposure | n weeks×tickers |
|---|---|---|---|---|---|
| KR | champion | +13.5% | 0.43 | 22% | 13536 |
| KR | equal | +8.1% | 0.61 | 12% | 13536 |
| KR | majority | +1.6% | 0.15 | 2% | 13536 |
| KR | always_s2 | +23.4% | 0.61 | 34% | 13536 |
| KR | buyhold | +74.9% | 0.95 | 100% | 13536 |
| US | champion | +7.4% | 0.38 | 29% | 24354 |
| US | equal | +5.0% | 0.57 | 19% | 24354 |
| US | majority | +0.8% | 0.17 | 2% | 24354 |
| US | always_s2 | +13.7% | 0.51 | 56% | 24354 |
| US | buyhold | +29.1% | 0.74 | 100% | 24354 |

(Selector return = exposure × next-week stock return, costless; compares signal quality, not tradeable P&L.)

## 3. Replay-flip hit rates (multi-regime extension of A1)

| Market | h | BUY hit | BUY mean | n | SELL saved | SELL mean | n |
|---|---|---|---|---|---|---|---|
| KR | 5d | 54.0% | +0.93% | 609 | 49.8% | +0.73% | 610 |
| KR | 10d | 52.2% | +1.77% | 605 | 48.9% | +1.55% | 599 |
| KR | 20d | 55.4% | +4.08% | 590 | 48.7% | +4.42% | 589 |
| US | 5d | 54.9% | +0.62% | 1653 | 47.3% | +0.27% | 1686 |
| US | 10d | 56.7% | +0.96% | 1642 | 44.4% | +0.90% | 1661 |
| US | 20d | 56.8% | +1.81% | 1605 | 43.4% | +1.64% | 1649 |

- KR score→10d-forward Spearman on replay BUY flips: ρ=-0.011 (n=605)
- US score→10d-forward Spearman on replay BUY flips: ρ=-0.017 (n=1642)

## 4. (A3) Strategy correlation + champion turnover

- Effective number of independent strategies (eigenvalue participation ratio): **10.4** of 12
- Weekly champion turnover: **13.4%** of (ticker, week) pairs change champion
- Highly correlated pairs (signal-state corr > 0.8): []

Full matrix: `a3_strategy_correlation.csv`.
