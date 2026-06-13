# Step 2 — meta-labeling across regimes (causal walk-forward CV)

Replay-only, regime-diverse: 4133 BUY flips ({'bull': 3751, 'bear': 382}), 15 features, STRICTLY-CAUSAL anchored walk-forward CV (train only on data before each test block minus a 28d embargo — fixes the leak the verification panel found). Tests whether confidence top-half beats bottom-half OOS in EACH regime.

Mean fold AUC: 0.512 (5 folds)

| Slice | top-vs-bottom spread | n |
|---|---|---|
| pooled | +2.2% | 3443 |
| **bull** | +4.3% | 3141 |
| **bear** | -19.2% | 302 |

Target: ≥ +10pp and POSITIVE IN BOTH regimes (generalizes). Negative/regime-flipping spread → still doesn't generalize → keep rules. Caveat: replay flips reconstructed; features/labels clean.
