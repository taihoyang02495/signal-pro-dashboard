# Strategy candidate bake-off — gates a (edge), d (regime), e (deflated Sharpe)

Per-ticker candidates ['S13', 'S14', 'S15', 'S16', 'S17', 'S18', 'S19', 'S20'] over the full replay universe (US+KR+TW, 2022–2026). Forward 10d index-relative. TEST = flips ≥ 2026-01-22. Pre-registered gate: TEST hit>0.50 (CI-lo>0.50), n≥30, holds in BOTH regimes (bear not worse), DSR>0, survives BH q=0.10. canary≈0.5 ⇒ no leakage.

| cand | n | TEST hit (CI) | bull hit | bear hit | mean rel | Sharpe | DSR | canary |
|---|---|---|---|---|---|---|---|---|
| S13 | 1876 | 46% [37%,54%] | 51%(n942) | 52%(n715) | +0.30% | +0.04 | 0.75 | 0.51 |
| S14 | 8398 | 46% [39%,53%] | — | 51%(n8398) | +0.61% | +0.08 | 1.00 | 0.50 |
| S15 | 4153 | 36% [29%,44%] | 48%(n3056) | 49%(n1097) | +0.16% | +0.02 | 0.33 | 0.51 |
| S16 | 3681 | 44% [37%,50%] | 50%(n2419) | 50%(n832) | +0.64% | +0.07 | 0.99 | 0.51 |
| S17 | 12589 | 43% [41%,46%] | 48%(n9494) | 51%(n3095) | +0.26% | +0.03 | 0.52 | 0.51 |
| S18 | 3675 | 40% [36%,44%] | 46%(n2534) | 50%(n829) | +0.85% | +0.07 | 0.99 | 0.50 |
| S19 | 18296 | 42% [40%,45%] | 48%(n11294) | 50%(n4113) | +0.34% | +0.04 | 0.95 | 0.50 |
| S20 | 2468 | 32% [25%,39%] | 46%(n1468) | 48%(n716) | +0.72% | +0.06 | 0.92 | 0.48 |

## Per-candidate verdict (gates a + d + e)
- **S13**: shelve (a ✗ · regime ✓(bull 51%/bear 52%) · DSR 0.75)
- **S14**: shelve (a ✗ · regime ✗(bull nan%/bear 51%) · DSR 1.00)
- **S15**: shelve (a ✗ · regime ✗(bull 48%/bear 49%) · DSR 0.33)
- **S16**: shelve (a ✗ · regime ✓(bull 50%/bear 50%) · DSR 0.99)
- **S17**: shelve (a ✗ · regime ✗(bull 48%/bear 51%) · DSR 0.52)
- **S18**: shelve (a ✗ · regime ✗(bull 46%/bear 50%) · DSR 0.99)
- **S19**: shelve (a ✗ · regime ✗(bull 48%/bear 50%) · DSR 0.95)
- **S20**: shelve (a ✗ · regime ✗(bull 46%/bear 48%) · DSR 0.92)

## Cross-sectional candidates (gate a + d)

| cand | n | TEST hit (CI) | bull hit | bear hit | mean rel | Sharpe | canary |
|---|---|---|---|---|---|---|---|
| S21 | 46087 | 52% [50%,53%] | 52%(n30819) | 54%(n15268) | +1.39% | +0.12 | 0.50 |
| S22 | 22270 | 50% [47%,53%] | 50%(n12461) | 52%(n9809) | +0.16% | +0.03 | 0.50 |

---

## Synthesis — verdict across all four gaps

**No candidate clears the strict promotion gate.** Canaries all ≈0.50 (no leakage) — results are real.

- **Per-ticker (S13–S20: bear, mechanism, seasonality):** all shelve. TEST index-relative hit 32–46% (~coin-flip, **below the live 59% champion baseline**); high-frequency, low-selectivity entries. The bear-targeted ones (S13/S14) reach only ~51–52% in bear — no edge. Gate (c) incremental-champion is moot (nothing passed (a)); a per-ticker candidate that became champion via in-sample Sharpe but emits ~50%-forward flips would *hurt* the 59% incumbent.
- **Cross-sectional S22 (low-vol):** shelve (50%, coin-flip).
- **Cross-sectional S21 (top-decile 12-1 momentum):** the **lone directional lead** — 52% bull / **54% bear**, mean +1.39% index-relative, the only candidate that is *stronger in bear* and genuinely orthogonal (no EMA200 gate; relative not absolute). BUT: edge is **weak** (TEST CI-lo at exactly 50% — does not clear >0.50), it's a **known factor** partly captured by S2/S12, and it is **cross-sectional** → it does NOT fit the engine's per-ticker champion architecture (can't be an "Sx" that competes via per-ticker backtest Sharpe). Promotion would be a different integration (a universe-rank *overlay/tilt*), not an additive S13.

**Bottom line:** the daily-OHLCV *per-ticker* strategy space is saturated — consistent with the program's Gate-1 verdict ("alpha is in the existing entry logic; new strategies deferred"). The 12's shared EMA200 gate is a real blind spot, but the curated bear/mechanism/seasonality entries that fill it have no standalone edge. The only forward-looking thread is **S21 cross-sectional momentum as a regime-robust OVERLAY** (separate, larger investigation — not an engine S13). Shelve all for promotion.
