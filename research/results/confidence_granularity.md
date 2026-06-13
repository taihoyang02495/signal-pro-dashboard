# Phase 1 — Confidence granularity validation

Out-of-fold (leave-one-out) AUC of shrunk cell-mean P(win) vs actual. If M1/M2/M3 beat M0 (market-only), the granularity is validated and worth shipping. Marginal tables show the raw differentiators.

### LIVE flips (primary) (n=533 BUY flips, base hit 51%)

By champion family:
| family | hit | n |
|---|---|---|
| meanrev | 61% | 76 |
| multi | 44% | 165 |
| trend | 51% | 154 |
| volmom | 54% | 112 |
| volume | 50% | 26 |

By RS sign:
| RS | hit | n |
|---|---|---|
| <=0 | 48% | 285 |
| >0 | 55% | 236 |

LOO-AUC (higher = better ranking of forward outcomes):
| model | AUC |
|---|---|
| M0 market-only | 0.347 |
| M1 +family | 0.535 |
| M2 +RS | 0.478 |
| M3 +family +RS | 0.573 |

### REPLAY flips (corroboration, reconstructed) (n=4856 BUY flips, base hit 47%)

By champion family:
| family | hit | n |
|---|---|---|
| meanrev | 47% | 746 |
| multi | 46% | 1514 |
| trend | 47% | 1733 |
| volmom | 52% | 703 |
| volume | 41% | 160 |

By RS sign:
| RS | hit | n |
|---|---|---|
| <=0 | 45% | 2182 |
| >0 | 49% | 2674 |

LOO-AUC (higher = better ranking of forward outcomes):
| model | AUC |
|---|---|
| M0 market-only | 0.285 |
| M1 +family | 0.465 |
| M2 +RS | 0.422 |
| M3 +family +RS | 0.526 |

