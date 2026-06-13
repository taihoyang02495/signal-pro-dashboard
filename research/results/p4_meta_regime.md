# Step 2 — meta-labeling across regimes

Replay-only, regime-diverse: 4133 BUY flips ({'bull': 3751, 'bear': 382}), 15 features, purged sequential CV. Tests whether confidence top-half beats bottom-half OOS in EACH regime.

Mean fold AUC: 0.532 (5 folds)

| Slice | top-vs-bottom spread | n |
|---|---|---|
| pooled | +6.2% | 4133 |
| **bull** | +6.3% | 3751 |
| **bear** | -2.1% | 382 |

Target: ≥ +10pp and POSITIVE IN BOTH regimes (generalizes). Negative/regime-flipping spread → still doesn't generalize → keep rules. Caveat: replay flips reconstructed; features/labels clean.
