# Live flip audit — generated 2026-06-12

Window: 2026-04-17 → 2026-06-10 | 122 flips (58 BUY, 64 SELL) | markets: TW

Hit definition — BUY: forward return > 0; SELL: forward return < 0 ('saved loss'). `net` deducts round-trip friction (US 0.20%, KR 0.43%). `rel` is minus the market index over the same window.

## 1. BUY-flip hit rates by market × horizon

| Market | h | gross hit | net hit | index-rel hit | mean fwd | mean rel | n |
|---|---|---|---|---|---|---|---|
| TW | 1d | 53.4% | 48.3% | 48.3% | +0.78% | +0.12% | 58 |
| TW | 5d | 70.6% | 68.6% | 62.7% | +5.15% | +3.25% | 51 |
| TW | 10d | 76.6% | 74.5% | 59.6% | +8.53% | +3.77% | 47 |
| TW | 20d | 78.6% | 78.6% | 53.6% | +13.25% | +4.40% | 28 |

## 2. SELL-flip 'saved loss' rates (price fell after SELL)

| Market | h | saved-loss rate | mean fwd | n |
|---|---|---|---|---|
| TW | 1d | 46.9% | +0.56% | 64 |
| TW | 5d | 55.7% | +0.07% | 61 |
| TW | 10d | 38.1% | +6.43% | 42 |
| TW | 20d | 24.2% | +14.32% | 33 |

## 3. BUY 10-day hit rate by strategy

| Strategy | gross hit | mean fwd | n |
|---|---|---|---|
| S10 Four-Factor | 81.8% | +10.82% | 11 |
| S11 VolManaged Mom | 80.0% | +4.67% | 10 |
| S2 Dual Momentum | 100.0% | +11.94% | 7 |
| S5 WillR+StochRSI | 66.7% | +12.39% | 6 |
| S9 Regime Switch | 57.1% | +5.76% | 7 |

## 4. Score → forward return (calibration baseline)

**TW** — Spearman ρ(score, 10d fwd) = 0.238 (p=0.107, n=47)

| Score quintile | mean score | 10d hit | mean 10d fwd | n |
|---|---|---|---|---|
| Q1 | 69 | 50.0% | +1.68% | 10 |
| Q2 | 98 | 77.8% | +7.08% | 9 |
| Q3 | 123 | 100.0% | +16.71% | 9 |
| Q4 | 154 | 77.8% | +9.25% | 9 |
| Q5 | 219 | 80.0% | +8.68% | 10 |

## 5. Whipsaw (flip reversed within k trading days)

| Market | ≤1d | ≤2d | ≤3d | ≤5d | n flips |
|---|---|---|---|---|---|
| TW | 3.3% | 8.2% | 12.3% | 18.0% | 122 |

**Whipsaw cause attribution** (flips with champion data, n=94):
- Flip emitted on a champion-switch day: 15 (16.0%); of those, reversed ≤3d: 20.0%
- Flip from genuine signal change (same champion): 79 (84.0%); reversed ≤3d: 13.9%

## 6. Data quality

- DB close vs yfinance adjusted close: median mismatch 0.00%, >2% in 28.7% of flips (dividend adjustments; flagged rows carry both prices).
- Flips without a matured/computable 10d forward window: 27.0% (recent flips + delisted/missing yfinance data).
