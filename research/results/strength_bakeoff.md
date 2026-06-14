# Signal Strength — consensus vs logistic bake-off + gate

Per-flip Strength score (0–100) ranking BUY flips by out-of-fold forward-hit precision. Two methods compared vs the existing **Confidence@10d** baseline (`loo_auc(market+strategy)`). Gate pre-registered in the module docstring (G1 AUC≥base+0.02 · G2 top-quartile hit≥base+8pp w/ CI · G3 no negative segment · G4 winner picked on LIVE, confirmed once on REPLAY).

## LIVE (n=533, base hit 51.0%, bull 500/bear 33)

Baseline Confidence@10d: `loo_auc(market+strategy)` = **0.564** (family 0.535). Permutation canary (shuffled label) AUC = **0.473** (must be ≈0.5 — no leakage).

Reference granularity ladder (LOO-AUC): market-only 0.347 · +family 0.535 · +strategy 0.564 · +strategy+RS 0.565 · +family+RS (M3) 0.573

- **Consensus (A)**: OOF AUC **0.535** · base 51.0% · top-quartile hit 51.9% (n=156, 95%CI [44.2%,59.6%]) → lift **+0.9%**
  - segments: market:KR -2%(n73) · market:TW -7%(n17) · market:US +2%(n98) · regime:bear +7%(n12) · regime:bull +1%(n152)
- **Logistic (B)**: OOF AUC **0.569** · base 51.0% · top-quartile hit 55.1% (n=89, 95%CI [43.8%,65.2%]) → lift **+4.0%**
  - segments: market:KR -9%(n35) · market:TW -1%(n12) · market:US -20%(n43) · regime:bear -29%(n9) · regime:bull +6%(n81)

**Gate — Consensus (A):** ❌ FAIL
  - G1 AUC 0.535 ≥ 0.564+0.02 → FAIL
  - G2 top-q lift +0.9% ≥ +8% & CI-lo 44.2% > base 51.0% → FAIL
  - G3 no strong negative segment (≤−10%, n≥15) → PASS
**Gate — Logistic (B):** ❌ FAIL
  - G1 AUC 0.569 ≥ 0.564+0.02 → FAIL
  - G2 top-q lift +4.0% ≥ +8% & CI-lo 43.8% > base 51.0% → FAIL
  - G3 no strong negative segment (≤−10%, n≥15) → FAIL ['market:US']

## Winner selection (G4)
**No method clears the gate on LIVE → SHIP NOTHING.** The Strength score adds no incremental out-of-fold lift over Confidence@10d. Recommendation: keep Confidence as the per-flip signal; do not build a Strength column.
