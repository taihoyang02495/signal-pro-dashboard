# Technical v3 — amendment D1: monthly strategy rotation (US daily, Yahoo)

Committed 2026-12-08 before any D1 run. TY 2026-12-08: "one rule cannot win across market cycles; the strategy
should change. Each month use the strategy with the highest win rate over the past 2 months, and keep switching."

## Rule (fixed here)
- Pool: the 8 C1 rules (ma20_120, gcross, hi52, donchian, dual_mom, ma_vol, pullback, mom_hi52) + COMMON (12-1 top20 + MA200).
  Each pool rule runs continuously as its own book (C1 definitions, US S&P 500 validated Yahoo universe).
- At each month's last weekly close, score every pool rule on the past 61 days; from the next week hold the
  top-scoring rule's current book for the month. Keep the current rule on ties or when no rule has a score.
- **D1-hit (TY's rule, primary):** score = share of that rule's trades closed in the window with return > 0 after costs;
  needs >= 10 closed trades. **D1-ret:** score = the rule's book return in the window. 2 trials -> cumulative **172**.
- Only information realised by the decision close is used (trade results count from the week their exit price is known).
- Switching costs are charged through turnover.

## Comparators and bar
Random books (size/duration matched, 50 seeds), COMMON, and MIX (equal blend of all 9 pool books, no switching).
No parameter is fitted, so TRAIN / VAL / TEST are all reported; the verdict is on TEST:
CI-lo > 0 vs random; >= 2 of 3 rate regimes; DSR > 0.95 at 172 trials; beat COMMON and MIX by > 1 SE; CMP no-harm separate.

## Prior evidence, stated before the run
- Against: per-ticker "champion strategy" selection (A2 / Stage 0) was no better than random; all pool rules were ~0 in
  TRAIN and negative in VAL (C1), so rotating among them may only rotate noise; 2 months is a short window.
- For: strategy/factor momentum at 1-12 month horizons is documented (Gupta & Kelly 2019; Arnott et al. 2019).
- Same biases as C1: survivorship (648 of 903 names), TEST window already seen for US.
