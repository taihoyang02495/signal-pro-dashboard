# Family taxonomy — is the 5-family grouping optimal?

Same leave-one-out AUC as Phase 1. Compares the current construction-based families to per-strategy, behavioral stance, and a (overfit) quality-tier ceiling.

### LIVE flips (primary) (n=533)

| grouping | LOO-AUC | # groups |
|---|---|---|
| market-only | 0.347 | 1 |
| + family (current) | 0.535 | 5 |
| + strategy (12) | 0.564 | 10 |
| + stance (4) | 0.520 | 4 |
| + qual-tier (3, ceiling) | 0.536 | 3 |

Per-strategy hit (within-family spread):
| family | strategy | hit | n |
|---|---|---|---|
| meanrev | S4 | 62% | 32 |
| meanrev | S5 | 59% | 44 |
| multi | S10 | 42% | 112 |
| multi | S9 | 49% | 53 |
| trend | S2 | 50% | 136 |
| trend | S3 | 61% | 18 |
| volmom | S11 | 58% | 92 |
| volmom | S12 | 40% | 20 |
| volume | S7 | 45% | 22 |

### REPLAY flips (corroboration) (n=4856)

| grouping | LOO-AUC | # groups |
|---|---|---|
| market-only | 0.285 | 1 |
| + family (current) | 0.465 | 5 |
| + strategy (12) | 0.495 | 12 |
| + stance (4) | 0.437 | 4 |
| + qual-tier (3, ceiling) | 0.440 | 3 |

Per-strategy hit (within-family spread):
| family | strategy | hit | n |
|---|---|---|---|
| meanrev | S4 | 46% | 400 |
| meanrev | S5 | 47% | 335 |
| meanrev | S6 | 55% | 11 |
| multi | S10 | 46% | 1017 |
| multi | S9 | 44% | 497 |
| trend | S2 | 46% | 1608 |
| trend | S3 | 52% | 124 |
| volmom | S11 | 50% | 415 |
| volmom | S12 | 57% | 288 |
| volume | S7 | 37% | 141 |
| volume | S8 | 74% | 19 |

