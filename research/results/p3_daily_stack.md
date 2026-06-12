# Phase 3 — daily B3 sweep + stacked v2 TEST shot

## 1. B3 persistence sweep (TRAIN, consensus θ*=0.45/0.40 rank)

| Market | N | BUY rel-hit@10d | whipsaw≤3d | n BUY |
|---|---|---|---|---|
| KR | 0 | 39.7% | 27.6% | 204 |
| US | 0 | 48.2% | 20.2% | 452 |
| KR | 1 | 38.4% | 14.0% | 164 |
| US | 1 | 47.2% | 11.5% | 400 |
| KR | 2 | 37.9% | 5.6% | 140 |
| US | 2 | 47.9% | 5.0% | 363 |
| KR | 3 | 34.7% | 0.0% | 124 |
| US | 3 | 45.2% | 0.0% | 332 |

**Chosen N\*** (max rel-hit subject to whipsaw target): {'KR': 2, 'US': 3}

## 2. STACKED v2 vs champion — single-shot TEST verdict

| Market | stream | BUY rel-hit@10d | whipsaw≤3d | n BUY |
|---|---|---|---|---|
| KR | champion | 29.3% | 49.9% | 232 |
| US | champion | 49.8% | 43.9% | 436 |
| KR | v2 stack | 16.7% | 0.0% | 18 |
| US | v2 stack | 49.5% | 0.0% | 95 |

- **KR**: Δ rel-hit@10d = -12.6%  95% CI [-29.7%, +7.5%]  (n 18 vs 232) — not significant
- **US**: Δ rel-hit@10d = -0.3%  95% CI [-11.5%, +10.8%]  (n 95 vs 436) — not significant

Volume guardrail: v2 BUY emissions vs champion: KR: 19/262, US: 103/504
