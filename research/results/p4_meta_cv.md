# Phase 4 — meta-labeling purged-CV results

Dataset: 533 live BUY flips (US/KR/TW), label = 10d index-relative > 0 (51.0% base rate).
Model: HistGradientBoosting, 17 features, purged sequential 5-fold CV, 28-day embargo.

 fold  n_test   auc  top_hit  bot_hit  spread
    1     109 0.539    0.727    0.685   0.042
    2     114 0.374    0.386    0.614  -0.228
    3     119 0.455    0.467    0.576  -0.110
    4     116 0.543    0.397    0.397   0.000
    5     111 0.491    0.429    0.491  -0.062

**Pooled out-of-fold: top-half 44.9% vs bottom-half 57.1% → spread -12.2%** (target ≥ +10pp; folds with positive spread: 1/5)

By market (pooled OOF, top vs bottom half within market):
- KR: top 33.3% vs bottom 46.9% (n=227)
- TW: top 45.8% vs bottom 73.9% (n=47)
- US: top 51.5% vs bottom 66.7% (n=259)
