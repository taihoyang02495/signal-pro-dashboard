# Strong-signal methodologies — four-method bake-off

Each method scored vs **Confidence@10d** on BOTH an absolute (top-quartile precision) and a relative (cross-sectional rank-IC + top−bottom spread) metric, out-of-fold. Gate pre-registered in the docstring. `canary` = AUC on shuffled labels (≈0.5 ⇒ no leakage).

## LIVE (n=533)  baseline Confidence loo_auc(market+strategy)=**0.564**, cross-sectional spread=**-2.93%** (n_days 84)

### live (n=533, base hit 51.0%)

- **Confidence (chit_10)** · ABS: AUC 0.564, top-q hit 49.0% (lift -2.1%, CI[40.7%,57.2%], n145) · REL: rank-IC -0.232 (CI[-0.356,-0.113]), spread -2.93% (CI[-5.41%,-0.48%], 84d)  · canary 0.52 · **baseline** (—)
- **M2 rank: RS** · ABS: AUC 0.536, top-q hit 55.1% (lift +4.1%, CI[48.3%,61.5%], n236) · REL: rank-IC -0.015 (CI[-0.160,+0.145]), spread +1.20% (CI[-1.19%,+3.67%], 52d)  · canary 0.48 · **shelve** (ABS ✗(lift +4.1%, AUC 0.536); REL ✗(spread +1.20% CI-lo -1.19%, IC-lo -0.160))
- **M2 rank: champion_score** · ABS: AUC 0.489, top-q hit 50.0% (lift -1.0%, CI[41.8%,59.0%], n134) · REL: rank-IC +0.016 (CI[-0.106,+0.148]), spread +2.90% (CI[-0.07%,+5.91%], 85d)  · canary 0.48 · **shelve** (ABS ✗(lift -1.0%, AUC 0.489); REL ✗(spread +2.90% CI-lo -0.07%, IC-lo -0.106))
- **M3 selective: logistic OOF** · ABS: AUC 0.549, top-q hit 50.7% (lift -0.3%, CI[41.8%,59.0%], n134) · REL: rank-IC +0.088 (CI[-0.069,+0.245]), spread +0.76% (CI[-2.21%,+3.87%], 53d)  · canary 0.52 · **shelve** (ABS ✗(lift -0.3%, AUC 0.549); REL ✗(spread +0.76% CI-lo -2.21%, IC-lo -0.069))
- **M4a SNR: champion_score** · ABS: AUC 0.489, top-q hit 50.0% (lift -1.0%, CI[41.8%,59.0%], n134) · REL: rank-IC +0.016 (CI[-0.106,+0.148]), spread +2.90% (CI[-0.07%,+5.91%], 85d)  · canary 0.48 · **shelve** (ABS ✗(lift -1.0%, AUC 0.489); REL ✗(spread +2.90% CI-lo -0.07%, IC-lo -0.106))
- **M4a SNR: ADX** · ABS: AUC 0.553, top-q hit 53.7% (lift +2.7%, CI[45.5%,61.9%], n134) · REL: rank-IC +0.043 (CI[-0.091,+0.176]), spread +1.78% (CI[-1.28%,+5.13%], 85d)  · canary 0.51 · **shelve** (ABS ✗(lift +2.7%, AUC 0.553); REL ✗(spread +1.78% CI-lo -1.28%, IC-lo -0.091))

## REPLAY (extend_all) — M1 consensus & M4b score-momentum
baseline loo_auc(market+strategy)=**0.452**, spread **-1.54%** (n_days 182)

### replay (n=2247, base hit 47.9%)

- **Confidence (chit_10)** · ABS: AUC 0.452, top-q hit 22.5% (lift -25.4%, CI[19.5%,25.6%], n698) · REL: rank-IC -0.128 (CI[-0.187,-0.070]), spread -1.54% (CI[-2.71%,-0.32%], 182d)  · canary 0.48 · **baseline** (—)
- **M1 consensus: n_long** · ABS: AUC 0.495, top-q hit 48.0% (lift +0.2%, CI[45.1%,51.2%], n970) · REL: rank-IC -0.039 (CI[-0.097,+0.020]), spread +0.05% (CI[-1.04%,+1.15%], 183d)  · canary 0.50 · **shelve** (ABS ✗(lift +0.2%, AUC 0.495); REL ✗(spread +0.05% CI-lo -1.04%, IC-lo -0.097))
- **M4b sequential: score_mom** · ABS: AUC 0.509, top-q hit 49.6% (lift +1.8%, CI[45.6%,53.9%], n562) · REL: rank-IC +0.002 (CI[-0.052,+0.057]), spread -0.32% (CI[-1.47%,+0.83%], 183d)  · canary 0.49 · **shelve** (ABS ✗(lift +1.8%, AUC 0.509); REL ✗(spread -0.32% CI-lo -1.47%, IC-lo -0.052))

Consensus monotonicity (hit by n_long):
| n_long | hit | n |
|---|---|---|
| 1 | 50.0% | 326 |
| 2 | 46.8% | 453 |
| 3 | 47.2% | 498 |
| 4 | 50.1% | 411 |
| 5 | 45.9% | 283 |
| 6 | 47.6% | 170 |
| 7 | 42.1% | 76 |
| 8 | 54.2% | 24 |
