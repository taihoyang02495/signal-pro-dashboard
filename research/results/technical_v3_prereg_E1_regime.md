# Technical v3 — amendment E1: technical weight by macro regime (US daily, Yahoo)

Committed 2026-12-08 before any E1 run. TY 2026-12-08: "매크로 국면에 따라 기술 신호의 비중으로 진행하자".

## Design (fixed here)
- Technical rule: COMMON (12-1 momentum top 20% + close > MA200, exit below median or MA200). No rule search.
- Weekly excess ex_t of the COMMON book over random books (50 seeds, size/duration matched), costs included.
- Weight w_t in {0, 1}: 1 = the screen uses the technical signal, 0 = ignores it (contributes 0 vs random).
- Regimes, point in time at each month-end, applied to the following weeks:
  - PMI 4-phase as in the 3-layer screen (research/harness/fs_v2.py): ISM PMI lagged one month (release),
    level vs 50 x 3m average vs 12m average; a new phase must hold 2 month-ends.
  - US10Y 6-month change vs rolling 60-month sd, +-0.75 (rising / falling / flat), month-end market data.
- 3 variants (cumulative trials **177**):
  - **E1_lit**: on only in PMI Expansion (3-layer literature map: momentum favoured in Expansion). Nothing fitted.
  - **E1_pmi**: on in each PMI phase whose TRAIN (2010-18) mean ex > 0.
  - **E1_rate**: on in each rate state whose TRAIN mean ex > 0.
  Weights are set from TRAIN only. TEST regime results already seen today (COMMON rising -10.6%, falling +7.2%)
  are NOT used; note TRAIN showed the opposite sign (falling -18%, rising +2.4%, Mac C1 output).

## Bar (TEST 2023-01..2026-11)
CI-lo of w*ex > 0; DSR > 0.95 at 177; beat always-on COMMON by > 1 SE; CMP no-harm separate.
The 2-of-3 regime gate does not apply (the weights are regime-based by construction).

## Stated before the run
Hardest reading: TRAIN and TEST regime signs disagree, so TRAIN-fitted weights likely fail in TEST.
Few regime switches in 46 TEST months -> low power. US only (daily data); survivorship as in C1.
