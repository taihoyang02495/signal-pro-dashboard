# Phase 1b — Method Briefs

**Program**: Signal Pro Screening Improvement | **Date**: 2026-06-12 | **Author**: Code
Each brief follows the fixed template: *What it fixes → Mechanism → Evidence → Fit to constraints → How we'd test it → Verdict.* Verdicts are conditioned on the Phase 1a internal evidence (1,168 live flips + 38k replay observations): selection layer ≈ random (champion forward rank 6.2/12), score→forward ρ ≈ 0 — **re-tested 2026-09-14 against a fixed `score()` and confirmed**: with the sign-inverted drawdown term and the unbounded CAGR term both repaired, TEST forward rank is 6.589 vs 6.500 random, and the zero-parameter controls (Sharpe 6.559, Calmar 6.609) land there too, so the broken objective was not the cause (`results/stage0_decision.md`); equal-weight ensemble Sharpe 0.57-0.61 vs champion 0.38-0.43, strategies nearly independent (eff. N 10.4), whipsaw 27% KR / 12% TW / 5% US, KR BUYs beta-only, SELLs non-predictive.

Constraints every verdict respects: GitHub Actions ≤30 min/market; yfinance daily bars; digest interface additive-only; 1-person maintenance; production untouched until shadow mode.

---

## B1. Top-k / score-weighted ensemble (replaces winner-take-all) — **ADOPT**

**Fixes**: weakness #1 (selection bias) — the measured ≈ random champion pick.
**Mechanism**: instead of emitting the single champion's signal, aggregate the 12 strategies into a consensus exposure: `consensus_t = Σ w_s · pos_s(t)`, with w either equal (1/12) or softmax over rank. Emit BUY when consensus crosses an upper threshold θ_hi, SELL when it crosses θ_lo (θ_hi > θ_lo gives built-in hysteresis). The digest gains a `consensus` field (0-1).
**Evidence**: ensembling weak, lowly-correlated predictors beats single-model selection across forecasting domains (Timmermann, *Handbook of Economic Forecasting*, 2006, "forecast combination puzzle": simple equal weights beat optimized weights). Our own A2: equal-weight Sharpe 0.57-0.61 vs champion 0.38-0.43, and A3's eff. N = 10.4 says there is genuine diversity to pool. Majority-at-7/12 collapsed exposure to 2% — thresholds must be tuned OOS (likely θ_hi ≈ 4-5/12).
**Fit**: zero added compute (all 12 backtests already run daily); additive digest field; trivially maintainable.
**Test**: Phase 2 harness sweep over (θ_hi, θ_lo, w) on 2024-06→2025-12, validate on 2026; success = beats champion baseline on 10d index-relative hit with bootstrap CI excluding zero.
**Risk**: consensus changes signal *count* (likely fewer, higher-quality flips); monitor flips/week so Workflow G isn't starved.

## B2. Walk-forward / anchored OOS evaluation — **ADOPT (as the harness itself)**

**Fixes**: weakness #1; the inability to honestly test anything else.
**Mechanism**: every candidate rule is fitted/selected on window [T₀,T₁] and scored only on [T₁,T₂], rolled forward with an embargo gap ≥ max forward horizon (20d) to prevent label leakage.
**Evidence**: standard since Pardo (*The Evaluation and Optimization of Trading Strategies*, 2008); purging/embargo formalized in López de Prado, *Advances in Financial Machine Learning* (2018), ch. 7.
**Fit**: research-side only; production unaffected. The A2 replay machinery is already 70% of this.
**Test**: self-validating — look-ahead canary (shuffled-future data must collapse metrics to noise).
**Verdict note**: this is not a competing fix; it is the *precondition* for all others. Phase 2's core deliverable.

## B3. Signal persistence / N-day confirmation — **ADOPT**

**Fixes**: whipsaw (27% of KR flips reverse ≤3d; 16% of same-champion flips reverse ≤3d overall).
**Mechanism**: a flip is only *emitted* after the new state survives N consecutive daily closes (N=2 or 3). Internally state still flips daily; the digest just waits. Costs N days of entry latency on true signals; kills reversals shorter than N by construction.
**Evidence**: debouncing/confirmation filters are standard practice for noisy technical signals (e.g., Brock, Lakonishok & LeBaron 1992 used band filters for the same purpose). Our A1 data lets us price the trade-off exactly: KR ≤2d reversal rate 23.2% (signals killed) vs median 10d forward return given survival (to be computed in the harness).
**Fit**: ~20 lines in the emission layer; zero compute; additive (`confirmed_after` field).
**Test**: replay flips through an N-day filter; success = whipsaw −50% with <15% reduction in matured-hit-rate-weighted opportunity.
**Risk**: in fast tapes (TW April-June) a 2-day wait costs real entry price; quantify per market — N may be market-specific (KR 2-3, US 0-1).

## B4. Market regime / index-relative overlay — **ADOPT (KR-critical)**

**Fixes**: KR BUYs being beta-only (40% index-relative hit); no market-state awareness anywhere.
**Mechanism**: two independent layers, both cheap: (a) *regime gate* — market index above/below its 200dma (and/or realized-vol band) modulates which signal families are eligible (long-only momentum entries suppressed in downtrends); (b) *relative-strength qualifier* — a BUY flip must also show the stock outperforming its market index over a trailing window (e.g., 20d RS > 0) to be emitted as actionable; others demoted to "informational."
**Evidence**: trend filters on long-only entries improve precision broadly (Faber 2007, "A Quantitative Approach to Tactical Asset Allocation"); relative strength is among the oldest robust cross-sectional signals (Jegadeesh & Titman 1993; Moskowitz, Ooi & Pedersen 2012 for the time-series variant). Our A1: KR mean 10d relative return on BUYs = −1.05% — an RS qualifier directly attacks this.
**Fit**: one index fetch per market per day (already cached for the audit); additive fields (`regime`, `rs_20d`).
**Test**: harness backtest of KR BUY flips conditioned on RS>0 vs unconditional; success = KR index-relative hit from 40% to ≥50% without losing >40% of KR flip volume.
**Risk**: 2024-26 sample is mostly bull regime — the *gate* arm is under-identified (few bear periods); ship the RS qualifier first, leave the regime gate parameterized but conservative.

## B5. Score bounding + isotonic calibration — **ADOPT**

**Fixes**: score→forward ρ ≈ 0; unbounded blowups (APP 93k); cross-ticker incomparability. This IS deliverable (b).
**Mechanism**: two stages. (1) *Bound the inputs*: winsorize CAGR and cap profit-factor contributions like Calmar already is (engine `score()` currently lets CAGR×2 explode). (2) *Replace the displayed number*: fit isotonic regression (monotone, non-parametric) from features available at flip time (consensus level B1, RS B4, strategy-family, market, volatility bucket) to P(10d forward return > 0), trained walk-forward. Digest displays `confidence: 0.xx` instead of (or alongside) the raw score.
**Evidence**: isotonic calibration is the standard distribution-free choice with a few hundred+ samples (Zadrozny & Elkan 2002); Platt scaling (1999) as the small-sample fallback. Our flip dataset: 1,168 live + 2,247 replay flips — enough for coarse but honest calibration per market.
**Fit**: scikit-learn IsotonicRegression, trained offline on the Mac, coefficients/curve serialized; Actions applies a lookup. Negligible runtime.
**Test**: reliability curve on held-out 2026 flips; success = predicted-vs-realized bucket deviation <10pp and Spearman(confidence, fwd) ≥ 0.2 (baseline ≈ 0).
**Risk**: with raw score ρ≈0, calibrating *score alone* would yield a flat line — the confidence model must use the richer feature set (which makes this the little sibling of B6 meta-labeling, sharing infrastructure).

## B6. Meta-labeling (López de Prado) — **ADOPT-for-Phase-4 (the precision engine)**

**Fixes**: flip precision (deliverable (a)) directly: a secondary model decides which primary flips to trust.
**Mechanism**: keep rule-based flips as the primary signal (recall generator). Train a small gradient-boosted classifier on historical flips: features = indicator snapshot at flip (RSI, ADX, EMA distances, consensus, RS, vol bucket, market), label = positive 10d net-of-cost forward return. Output = P(win) per flip → gates ("actionable" vs "informational") and ranks the digest.
**Evidence**: López de Prado, *AFML* (2018) ch. 3 — meta-labeling explicitly designed for exactly this shape: an existing signal with decent recall and weak precision. Works on event-sized datasets (thousands, not millions). Purged/embargoed CV (ch. 7) mandatory.
**Fit**: training offline; inference is a LightGBM predict (ms) in Actions; ≤20 features all already computed in `daily_snapshots`.
**Test**: purged 5-fold CV on 3,400+ pooled flips; success = top-half-confidence flips beat bottom-half by ≥10pp on 10d hit, stable across folds; then OOS on live shadow flips.
**Verdict note**: B5's calibrated confidence and B6 share one feature pipeline — build B5's features so B6 reuses them. B6 stays in Phase 4 per the approved plan (after the harness), and "ML loses → keep rules" remains an acceptable outcome.

## B7. Champion hysteresis (margin + dwell on champion switching) — **REJECT (evidence-demoted)**

**Fixes (claimed)**: whipsaw via champion churn.
**Why rejected**: A1 measured the premise false — only 10.1% of flips occur on champion-switch days, and they reverse *less* (13.0% vs 16.2%). With B1 adopted, the champion concept itself disappears from the emission path; hysteresis lives on only as B1's two-threshold consensus (θ_hi > θ_lo), which is strictly more general. No separate implementation.

## B8. Cross-sectional momentum ranking — **TEST (Phase 3 candidate, behind B1/B4)**

**Fixes**: cross-ticker comparability; "which of today's 6 flips matters most."
**Mechanism**: daily, rank all universe tickers by J-month return (J ∈ {3,6,12} skip-1-month); a flip's digest position and its calibration features include the percentile rank. Pure ranking — no portfolio construction.
**Evidence**: Jegadeesh & Titman (1993) and the entire cross-sectional momentum literature; 52-week-high proximity as a complementary anchor (George & Hwang 2004).
**Fit**: one vectorized pass over cached prices; minutes.
**Test**: does adding XS-rank as a feature improve B5/B6 calibration AUC vs without? If yes, keep as a feature (not a new signal type).
**Verdict note**: enters as a *feature* for B5/B6 rather than a standalone mechanism — cheapest path to its value.

## B9. Deflated Sharpe ratio / White's Reality Check — **ADOPT (diagnostic only)**

**Fixes**: honest reporting of best-of-N selection effects in any future strategy addition.
**Mechanism**: report the Deflated Sharpe Ratio (Bailey & López de Prado 2014) for any strategy/ensemble we promote, using effective trials N≈10.4 from A3; White (2000) / Hansen (2005) SPA test reserved for batch comparisons in the harness.
**Fit**: a research-side formula; never in the daily pipeline.
**Verdict note**: prevents Phase 3 from re-committing the original sin when tuning θ thresholds; not a selection mechanism.

## B10. Conformal prediction — **REJECT for now**

Distribution-free prediction intervals are elegant, but B5's calibrated P(win) delivers the decision-relevant 80% at a fraction of the complexity for a 1-person system. Revisit in Phase 5 if calibration drift becomes chronic.

## B11. New indicators (ATR exits, 52w-high, volume z-score) — **DEFER to post-Gate-3**

Per the approved plan's "no new strategies before the selection layer is fixed." One exception folded forward: the *fixed RSI>78 exit shared by all 12 strategies* is a structural single point of failure (every strategy exits the same way) — an ATR-based or trailing exit study is queued as the first post-cutover experiment. 52w-high proximity and volume z-score enter only as B5/B6 *features* (see B8 pattern).

## B12. SELL-signal re-scoping — **ADOPT (decision-doc question, zero code)**

A1+A2+TW: saved-loss rates 24-49% — SELL flips do not predict declines in this regime; TW SELLs were anti-predictive (+14.3% mean 20d rise after SELL). Proposal for Gate 1: digest relabels SELL flips from implied "exit signal" to **"momentum cooling (informational)"**, and they are excluded from `actionable: true` gating unless the regime gate (B4) is bearish. Pure framing/labeling change; the data keeps flowing.

---

## Recommended portfolio (input to the decision document)

**Phase 3 (rule-based v2)**: B1 consensus ensemble + B3 persistence filter + B4 RS-qualifier/regime overlay + B5 bounded-and-calibrated confidence + B12 SELL relabel. B2 harness is the Phase 2 precondition; B9 guards the tuning.
**Phase 4**: B6 meta-labeling (sharing B5's feature pipeline), B8/B11 items as features.
**Rejected**: B7 (premise measured false), B10 (complexity/value).
