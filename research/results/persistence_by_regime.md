# Step 1 — persistence value by regime (does B3 help in bear?)

Suppressible = same-ticker opposite flip within the window (weekly: ≤8 cal days ≈ next cursor; daily: ≤4 cal days ≈ 3 trading days). 'helps' = kept-BUY 10d-rel-hit > suppressed-BUY (dropping the fast-reversal flips improves precision). Anchor: bull cells should reproduce the live tracker (suppressed > kept → 'costs').

### WEEKLY extend_all (primary — has KR+US bear)

| Market | Regime | n flips | suppress% | suppressed-BUY hit | kept-BUY hit | Δ(kept−sup) 95% CI | persistence verdict |
|---|---|---|---|---|---|---|---|
| KR | bear | 303 | 25% | 45% (n=38) | 48% (n=115) | [-14%, +20%] | helps (ns) |
| KR | bull | 925 | 29% | 40% (n=132) | 39% (n=320) | [-11%, +8%] | costs (ns) |
| US | bear | 342 | 40% | 29% (n=66) | 47% (n=97) | [+3%, +33%] | HELPS (sig) |
| US | bull | 3027 | 30% | 49% (n=443) | 53% (n=1036) | [-2%, +9%] | helps (ns) |

### DAILY daily_all (US cross-check — proper fast-reversal; KR all-bull)

| Market | Regime | n flips | suppress% | suppressed-BUY hit | kept-BUY hit | Δ(kept−sup) 95% CI | persistence verdict |
|---|---|---|---|---|---|---|---|
| KR | bull | 1211 | 36% | 36% (n=212) | 35% (n=371) | [-9%, +7%] | costs (ns) |
| US | bear | 121 | 32% | 33% (n=21) | 49% (n=45) | [-10%, +41%] | helps (ns) |
| US | bull | 2608 | 36% | 43% (n=442) | 56% (n=795) | [+8%, +19%] | HELPS (sig) |

**Reading**: if bull cells say 'costs' (matching live) and bear cells flip to 'helps', the regime-conditional thesis holds — persistence should engage in bear, not bull. Weekly granularity blurs the exact N; the US daily cross-check validates the weekly proxy where both exist. Daily-replay whipsaw is artifact-inflated (specs 04) but the suppressed-vs-kept SELECTION comparison is robust to that (both buckets share the artifact).
