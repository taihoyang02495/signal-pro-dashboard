# Technical v3 — amendment F1: US momentum-indicator search (daily, Yahoo)

Committed 2026-12-08 before any F1 run. TY 2026-12-08: "미국 주식, 모멘텀 기술 지표에서만 전략을 찾아라".
This is a search the owner asked for after five below-bar results (A1, B1, C1, D1, E1). It is recorded with
post_test = 1: the US TEST window 2023-26 has been viewed five times, so a pass here is a candidate for live
paper tracking only, not "adopt".

## Candidates (9 trials; cumulative for DSR = 186). Each: daily indicator, weekly sample, cross-sectional rank.
BUY rank >= 80th pct among index members; SELL rank < 50th pct or not a member; trade next week's first open.
| rule | indicator | source |
|---|---|---|
| roc63 | 63-day rate of change | classic |
| rsi14 | Wilder RSI(14), high = strong | Wilder 1978 |
| macd_hist | (MACD 12/26 - signal 9) / price | Appel |
| stoch14 | %K(14) | Lane |
| adx14 | ADX(14) x sign(+DI - -DI) | Wilder 1978 |
| tsi | True Strength Index 25/13 | Blau |
| accel | 6-1m return minus the prior 6m return | momentum acceleration |
| resid_mom | 12-1 residual return vs equal-weight market (252d beta) / residual sd | Blitz, Huij & Martens 2011 |
| voladj_mom | 12-1 return / 126d volatility | Barroso & Santa-Clara 2015 (stock-level form) |
Not included: GICS sector-neutral 12-1 (static.csv field layout unverified; would be a separate trial).

## Choice and bar
TRAIN 2010-18: highest IR vs random (all candidates use one indicator). VAL 2019-22 shown for every candidate.
TEST once: CI-lo > 0; >= 2 of 3 rate regimes; DSR > 0.95 at 186; beat COMMON (12-1 top20 + MA200) by > 1 SE;
CMP no-harm separate. Hit ratio, payoff and expectancy reported per trade.

## Stated before the run
Hardest reading: plain momentum variants already failed (12-1, 6-1, 52w high, dual momentum, 1m reversal).
Short oscillators (RSI, stochastic) rank recent winners that tend to mean-revert at 1 week to 1 month
(Jegadeesh 1990), so they may be negative. Residual / vol-adjusted momentum mainly cut crash risk; a return edge
vs random is less likely. Survivorship as in C1 (648 of 903 names).
