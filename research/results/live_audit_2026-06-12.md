# Live flip audit — generated 2026-06-12

Source: local Signal Pro Batch SQLite (/Users/taehoyang/ClaudeTY/Signal Pro Batch/data/signals.db)
Window: 2026-01-12 → 2026-06-11 | 1046 flips (541 BUY, 505 SELL) | markets: US + KR (TW cloud-only, out of scope this run)

Hit definition — BUY: forward return > 0; SELL: forward return < 0 ('saved loss'). `net` deducts round-trip friction (US 0.20%, KR 0.43%). `rel` is minus the market index over the same window.

## 1. BUY-flip hit rates by market × horizon

| Market | h | gross hit | net hit | index-rel hit | mean fwd | mean rel | n |
|---|---|---|---|---|---|---|---|
| KR | 1d | 51.2% | 47.2% | 43.1% | +0.48% | -0.13% | 248 |
| KR | 5d | 58.0% | 55.1% | 43.3% | +2.96% | +0.35% | 245 |
| KR | 10d | 55.5% | 54.6% | 40.1% | +5.63% | -1.05% | 227 |
| KR | 20d | 55.2% | 53.2% | 36.8% | +6.56% | -3.47% | 201 |
| US | 1d | 58.8% | 55.7% | 58.5% | +0.59% | +0.39% | 289 |
| US | 5d | 56.4% | 54.2% | 56.4% | +1.26% | +1.01% | 275 |
| US | 10d | 63.3% | 61.8% | 59.1% | +2.58% | +1.83% | 259 |
| US | 20d | 60.6% | 60.2% | 56.3% | +4.04% | +2.40% | 231 |

## 2. SELL-flip 'saved loss' rates (price fell after SELL)

| Market | h | saved-loss rate | mean fwd | n |
|---|---|---|---|---|
| KR | 1d | 42.6% | +0.90% | 244 |
| KR | 5d | 44.2% | +2.34% | 240 |
| KR | 10d | 42.9% | +3.97% | 233 |
| KR | 20d | 46.0% | +5.47% | 215 |
| US | 1d | 48.4% | +0.08% | 258 |
| US | 5d | 47.0% | +0.39% | 251 |
| US | 10d | 45.8% | +1.24% | 238 |
| US | 20d | 45.0% | +4.30% | 218 |

## 3. BUY 10-day hit rate by strategy

| Strategy | gross hit | mean fwd | n |
|---|---|---|---|
| S10 Four-Factor | 60.4% | +3.40% | 101 |
| S11 VolManaged Mom | 64.6% | +4.03% | 82 |
| S12 Acad Mom+VolScale | 60.0% | +3.56% | 20 |
| S2 Dual Momentum | 58.1% | +4.46% | 129 |
| S3 EMA Stack+Volume | 62.5% | +7.36% | 16 |
| S4 RSI+Bollinger Oversold | 64.5% | +3.15% | 31 |
| S5 WillR+StochRSI | 55.3% | +4.28% | 38 |
| S7 OBV+MACD | 50.0% | -0.21% | 20 |
| S9 Regime Switch | 54.3% | +3.75% | 46 |

## 4. Score → forward return (calibration baseline)

**KR** — Spearman ρ(score, 10d fwd) = 0.027 (p=0.689, n=227)

| Score quintile | mean score | 10d hit | mean 10d fwd | n |
|---|---|---|---|---|
| Q1 | 59 | 58.7% | +4.27% | 46 |
| Q2 | 110 | 60.4% | +5.84% | 48 |
| Q3 | 134 | 40.5% | +4.71% | 42 |
| Q4 | 170 | 62.2% | +6.40% | 45 |
| Q5 | 248 | 54.3% | +6.86% | 46 |

**US** — Spearman ρ(score, 10d fwd) = 0.083 (p=0.185, n=259)

| Score quintile | mean score | 10d hit | mean 10d fwd | n |
|---|---|---|---|---|
| Q1 | 72 | 61.5% | +1.71% | 52 |
| Q2 | 109 | 63.5% | +2.89% | 52 |
| Q3 | 132 | 58.8% | +0.96% | 51 |
| Q4 | 155 | 65.4% | +2.07% | 52 |
| Q5 | 3583 | 67.3% | +5.24% | 52 |

## 5. Whipsaw (flip reversed within k trading days)

| Market | ≤1d | ≤2d | ≤3d | ≤5d | n flips |
|---|---|---|---|---|---|
| KR | 17.9% | 23.2% | 27.2% | 33.5% | 492 |
| US | 1.4% | 3.2% | 4.9% | 11.2% | 554 |

**Whipsaw cause attribution** (flips with champion data, n=987):
- Flip emitted on a champion-switch day: 100 (10.1%); of those, reversed ≤3d: 13.0%
- Flip from genuine signal change (same champion): 887 (89.9%); reversed ≤3d: 16.2%

## 6. Data quality

- DB close vs yfinance adjusted close: median mismatch 0.40%, >2% in 23.0% of flips (dividend adjustments; flagged rows carry both prices).
- Flips without a matured/computable 10d forward window: 8.5% (recent flips + delisted/missing yfinance data).
