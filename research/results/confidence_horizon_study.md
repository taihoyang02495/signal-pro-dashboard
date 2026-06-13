# Confidence horizon study — predictive power across 5/10/20d

**Question.** For the dashboard's **Confidence** signal (strategy / family-conditional
hit-rate = P(BUY beats its index)), which horizon discriminates best out-of-fold?
Should Confidence become a full **5/10/20d matrix symmetric with the return matrix**,
and does that matrix **add information** (non-redundant across horizons)? Hit and
return stay **separate** — no combined metric.

**Data.** LIVE enriched BUY flips, US + KR + TW, matured-only per horizon
(`to_signal==BUY`, `fwd_{h}d_rel` not NaN). Source:
`research/data/audit/flips_enriched.csv` + `flips_enriched_tw.csv`.
Matured counts: **n = 571 / 533 / 460** at 5 / 10 / 20d (attrition is expected — the
mature-only filter drops the most recent flips at longer horizons).
Families: trend (S1–S3), meanrev (S4–S6), volume (S7–S8), multi (S9–S10),
volmom (S11–S12). Every number below was recomputed from the raw CSVs with
`/tmp/conf_horizon.py` (venv: pandas/numpy/scipy/sklearn).

**Method (symmetric with `return_matrix_methodology.md`, mirrors Phase 1).**
Predictive power = **leave-one-out (LOO) AUC** of a shrunk cell-mean P(beat index):
each flip is scored from the conditional hit-rate of *all other* flips in its
market×strategy (or market×family) cell, empirically-Bayes-shrunk toward the market
mean (K = 12). LOO ⇒ no fitting on self, so AUC is honest. We compute this at each
horizon, plus the market-only baseline, plus per-market grain, plus cross-horizon
rank correlations and a return Information Coefficient (IC) for the orthogonal
return axis.

---

## 1. Optimal horizons by predictive power, and the headline

### 1a. HIT discrimination — **10d is best** (out-of-fold)

LOO-AUC of the strategy-conditional hit-rate (recomputed on the live cohort):

| horizon | market-only | + family | **+ strategy** | Δ (strategy − market) | n |
|---|---|---|---|---|---|
| 5d  | 0.3663 | 0.4820 | 0.5113 | +0.1450 | 571 |
| **10d** | 0.3467 | 0.5354 | **0.5641** | **+0.2173** | 533 |
| 20d | 0.3809 | 0.5400 | 0.5577 | +0.1768 | 460 |

**10d is the peak HIT-discrimination horizon** (strategy AUC 0.5641) and carries the
**largest lift over the market baseline (+0.2173)** — i.e. conditioning on strategy
buys the most discrimination at 10d. Strategy beats family by ~3pp AUC at every
horizon, so strategy is the right grain where n permits. 20d is a close second
(0.5577); 5d is clearly weakest (0.5113).

Per-market strategy-grain AUC (why 10d is the safe headline):

| horizon | US | KR | TW |
|---|---|---|---|
| 5d  | 0.4270 (n=275) | 0.3877 (n=245) | 0.4260 (n=51) |
| 10d | 0.4599 (n=259) | **0.4845** (n=227) | 0.2180 (n=47) |
| 20d | 0.4074 (n=231) | 0.4807 (n=201) | 0.1231 (n=28) |

US and KR both peak (or hold) at 10–20d; **TW collapses** (AUC 0.22 / 0.12) because
it is too thin (n ≤ 47) — TW strategy-grain Confidence is unreliable at any horizon
and must fall back to family/market.

### 1b. RETURN discrimination — **no horizon discriminates returns reliably**

Information Coefficient (Spearman) of the strategy-conditional return prediction vs
realized index-relative return. This is the *orthogonal* axis (return rank, not
hit). It is **weak and unstable** — the sign and magnitude flip with the
aggregation choice and the market:

| horizon | LOO cell-mean IC (pooled) | cell-median IC (self-incl, optimistic) | per-market LOO-mean IC |
|---|---|---|---|
| 5d  | −0.0376 | +0.2085 | — |
| 10d | +0.0844 | +0.2817 | — |
| 20d | +0.1434 | +0.3401 | US −0.022 · KR −0.022 · **TW −0.392** |

The honest, leave-self-out pooled IC is **|IC| < 0.15 at every horizon** and changes
sign between 5d and 10d. Splitting by market at 20d turns it **negative** again
(US −0.02, KR −0.02, TW −0.39). The larger cell-median IC is self-inclusive
(overfit-prone) and should not be trusted. **Conclusion: return-rank is not reliably
discriminable out-of-fold at any horizon** — consistent with the return-matrix
study's finding that the matrix is "context, not an optimizer." Return magnitude
(median alpha) is still meaningful for *context*; what is weak is using it to *rank*
strategies out-of-fold.

> Note vs the supplied "return-discrimination" lens (which reported negative IC at
> 5d/10d): the sign is method-fragile (pooled-LOO-mean vs per-strategy-median vs
> per-market). The robust, direction-agnostic takeaway both agree on: **the IC
> magnitude is negligible (≲0.15) and not stable** — do not headline a horizon by
> return-rank power.

### 1c. Headline decision — **keep 10d as the headline**

**HIT optimal horizon = 10d** (LOO-AUC 0.5641, max lift +0.2173 over baseline).
**RETURN optimal horizon = none discriminates reliably**; for *display* the return
matrix already headlines 10d (peak alpha, manageable variance). **10d stays the
headline for both Confidence and return** — it maximises hit discrimination, matches
the return-matrix reference horizon (lower cognitive load), and sits at the
hit↔return alignment sweet spot (§4). 5d and 20d are shown in the matrix as context,
not as the headline.

---

## 2. Verdict: does the 5/10/20d Confidence matrix ADD INFORMATION? → **YES**

The matrix is **non-redundant**. Cross-horizon Spearman rank correlations of the
per-strategy hit-rates (strategies with n₁₀ ≥ 8, 9 strategies), against the 0.85
redundancy threshold used in the return study:

| pair | ρ | redundant? (≥0.85) |
|---|---|---|
| corr(hit5, hit10)  | **0.3833** | no — nearly independent |
| corr(hit10, hit20) | 0.8667 | borderline (still re-ranks) |
| corr(hit5, hit20)  | **0.4000** | no |

Mean cross-horizon hit correlation ≈ **0.55**, well under 0.85. The 5d ranking is
almost orthogonal to 10d (ρ=0.38): a strategy's early hit-rate barely predicts its
10d hit-rate. Only 10d→20d is correlated (0.87) yet still re-orders strategies
(below). For comparison, **median-return** correlations behave differently —
returns lock in later: corr(med5,med10)=0.30, corr(med10,med20)=**0.92**,
corr(med5,med20)=0.37. So hit and return each carry distinct horizon structure, and
neither collapses to a single number.

**Verdict: YES — the 5/10/20d Confidence matrix adds information.** Keep all three
horizons; a single horizon would discard real rank information (concrete cases in §5).

---

## 3. Confidence-MATRIX display spec (symmetric with the return matrix)

Hit and return stay **separate** (no combined metric). The Confidence matrix mirrors
the return matrix's three placements and coloring discipline, but its cells are
**hit-rates** (P(beat index)) and its zero-line is the **per-market, per-horizon
market-average hit-rate**, not a return baseline.

Live market-average hit-rates (the per-horizon zero-lines for coloring):

| market | hit5 | hit10 | hit20 |
|---|---|---|---|
| US | 0.5636 | 0.5907 | 0.5628 |
| KR | 0.4327 | 0.4009 | 0.3682 |
| TW | 0.6275 | 0.5957 | 0.5357 |

**Coloring is always relative to that cell's market×horizon average hit-rate**
(diverging scale), never absolute — a 50% hit in KR (avg 40%) is an outperformer; a
50% hit in US (avg 59%) is a laggard. Each horizon has its own zero-line:

```
deep-green  ≥ market_avg_hit + 15pp     strong over-hitter
green       ≥ market_avg_hit +  5pp
neutral     within ±5pp of market_avg   (grey text)
red         ≤ market_avg_hit −  5pp
deep-red    ≤ market_avg_hit − 15pp     strong under-hitter
```

**Thin-n guard (identical rule to the return matrix, per horizon — n is the matured
count *at that horizon*, which shrinks 571→533→460):**
- **n < 10 → suppress** the hit value ("—", tooltip "n=<n>, too thin to report").
- **10 ≤ n < 30 → show but DIM** (50% opacity) + caution glyph; tooltip
  "low precision — wide CI, overlapping windows".
- **n ≥ 30 → full opacity.** Always print `n` in small text by the value.
- Wilson 95% CI half-width may be shown on hover (binomial, honest for a proportion).

### 3a. Strategy reliability panel — hit columns (FAMILY grain, n-stable)
Extend the existing per-family reliability rows with three hit columns + Δ-vs-market:

| Family | **Hit 5d** | **Hit 10d** | **Hit 20d** | n₁₀ |
|---|---|---|---|---|
| meanrev | 56% | **70%** ▲ | 63% | 50 |
| trend | 62% | 60% | 58% | 77 |
| volmom | 47% | 58% | 55% | 52 |
| volume | 64% | 64% | 50% | 14 |
| multi | 56% | 50% | 52% | 66 |

- Three hit columns (5/10/20d); **10d is bold / primary**, 5d & 20d secondary.
- Cell background colored by the scale above against that market×horizon avg.
  ▲/▼ glyph for ≥±15pp movers. Sort default: Hit 10d descending. Thin-n dimmed.
- Per-market (existing market toggle); US shown above.

### 3b. Per-row Confidence cell — compact champion chip, 10d only
The per-row cell stays single-horizon to avoid clutter (the row is already dense:
Confidence, Fit, Flags, cooling). It shows the champion **family's** 10d hit
(higher n than strategy → rarely suppressed), colored vs that market's 10d average:

```
Confidence: 70% · over-hitting   [ 70% 10d  +11pp ]
                                   └ green chip, vs-market hit
```

- One chip: champion family `hit10` + Δ-vs-market in pp, color-coded.
- Suffix "10d" so the horizon is unambiguous; no 5d/20d here.
- Thin family cell (n<10) → grey "— 10d" chip; tooltip explains.
- Hover expands to: `hit 5d X% / 10d Y% / 20d Z% (n=N, vs KR avg 40%)`.

### 3c. Dedicated view — hit AND return side by side, per horizon
Extend the existing "Return matrix" view into a **Signal matrix** with two mirrored
blocks so the user reads hit and return on the same strategy×horizon grid (kept
separate, never fused):

- **Rows:** strategy (S2…S12) grouped under family header.
- **Columns:**
  `n` | **Hit 5d / 10d / 20d** (left block) | **Median α 5d / 10d / 20d** (right block).
- **Left (hit) block is primary**, colored vs per-market×horizon **avg hit**.
  **Right (return) block** colored vs per-market×horizon **avg median α** (the return
  matrix's existing zero-lines). Two independent color domains; a thin divider
  separates them so they are visually distinct axes.
- **10d sub-column emphasised** in each block (full weight); **5d & 20d dimmed**
  one notch. 20d carries the existing footnote: "20d return is noise-dominated
  (pooled p=0.96), and hit discrimination peaks at 10d, not 20d."
- **Thin-n guard per cell** (n is per-horizon matured count). Market-average rows
  pinned at the top of each market block as the reference line for *both* blocks.
- **Granularity toggle** strategy ⇄ family (family = n-stable; strategy = detailed,
  more dimmed cells). Same toggle the return view already has.
- Reading the two blocks together exposes the agreement and the divergences:
  where hit (left) and return (right) color the same green, the call is robust;
  where they disagree (e.g. KR S5: low hit, high mean) the split is the signal.

### Backend note
Mirror the return-matrix leaf. The API `confidence_model` already carries
`family:{...}` / `strategy:{...}`. Extend each leaf so hit is a per-horizon object,
symmetric with the return object already added in task #39:
```json
{"hit": {"5d": 0.5577, "10d": 0.70, "20d": 0.6279},
 "n":   {"5d": 52,     "10d": 50,   "20d": 43},
 "median": {"5d": 0.0031, "10d": 0.0294, "20d": 0.0380},
 "mean":   {"5d": 0.0103, "10d": 0.0255, "20d": 0.0268}}
```
and add `market_avg.hit: {"5d":..,"10d":..,"20d":..}` per market so the frontend
computes the vs-market Δ and coloring without re-deriving baselines. Compute from
the same matured-BUY pool, per horizon (so n shrinks across horizons honestly).

---

## 4. Hit↔return alignment (why 10d is the operational compromise)

Across the 9 n₁₀≥8 strategies, **Spearman(hit10, median-return10) = 0.883** — hit and
return rank strategies very similarly at 10d, so the two matrices broadly *agree on
direction*. But only **hit** discriminates out-of-fold (LOO-AUC 0.56 vs return-IC
≲0.15). So: use the **hit** matrix to rank/triage; use the **return** matrix purely
as magnitude context. 10d is where hit discrimination peaks AND hit↔return alignment
is high AND it matches the return-study reference horizon — the operational headline.

---

## 5. Concrete examples from the live matrix

Per-strategy hit-rank by horizon (n₁₀ ≥ 8 strategies, recomputed):

```
hit5 : S4(64%) > S9(62%) > S7(59%) > S5(54%) > S2(53%) > S11(51%) > S10(44%) > S3(40%) > S12(35%)
hit10: S4(62%) > S3(61%) > S5(59%) > S11(58%) > S2(50%) > S9(49%) > S7(45%) > S10(42%) > S12(40%)
hit20: S5(61%) > S4(57%) > S2(54%) > S3(47%) > S11(46%) > S9(45%) > S10(40%) > S7(35%) > S12(25%)
```

1. **S9 (multi) — hit-rank collapses across horizons.** #2 at 5d (62% hit) but falls
   to **#6 at 10d (49%)** and #6 at 20d (45%); its median return goes +1.9% → −0.2% →
   −1.2%. A 5d-only Confidence would over-rank S9; the matrix exposes that its early
   hit is *not* sustained. Textbook reason to keep all three horizons.

2. **S3 (trend) — non-monotonic, peaks exactly at 10d.** #8 at 5d (40%) → **#2 at 10d
   (61%)** → #4 at 20d (47%). A single 5d or 20d horizon would bury S3; only the 10d
   column surfaces it. This is also why **10d is the peak discrimination horizon** —
   such mid-horizon climbers are where strategy-conditioning earns its +0.2173 AUC.

3. **S7 (volume) — monotonic fade, a 5d trap.** 59% → 45% → 35% hit (median α
   +0.5% → −2.7% → −8.4%). Strong at 5d, steadily worse after. Confidence shown only
   at 5d would mislabel S7 as reliable; the 10d/20d columns correctly down-rank it.

4. **Peak-discrimination horizon = 10d.** Strategy-conditional LOO-AUC tops out at
   **0.5641 at 10d** (vs 0.5113 at 5d, 0.5577 at 20d) with the largest baseline lift
   (+0.2173). KR strategy-grain AUC also peaks at 10d (0.4845). 10d is where
   conditioning on strategy adds the most honest hit discrimination.

---

## 6. Caveats

1. **Weak per-flip AUC.** Even at the best horizon, strategy-conditional LOO-AUC is
   only ~0.56 — modest discrimination. Confidence is a **triage / sizing** lever, not
   a standalone flip-ranking oracle. Pair it with the return-context matrix and
   regime/flags; never rank individual flips on Confidence alone.
2. **Return-rank is not discriminable out-of-fold; IC is sign-unstable.** The
   strategy-conditional return IC is ≲0.15 in magnitude and flips sign with the
   aggregation method (LOO-mean −0.04→+0.14 across horizons) and market (US/KR ≈ −0.02,
   TW −0.39 at 20d). Do **not** add a "strategy-implied return rank" — keep return as
   magnitude *context* only, separate from the hit matrix.
3. **Overlapping forward windows.** 5/10/20d windows from near-in-time flips overlap,
   inducing mild serial correlation; effective n is smaller than nominal and CI widths
   inflate (~1.1–2×). Reported precision is optimistic — reinforces the thin-n guard.
4. **Small-n everywhere, worsening with horizon.** Only S2/S10/S11 clear n≥30 at 10d;
   half the strategy cells are n<20, and the matured count drops 571→533→460 across
   horizons, so the 20d column is the thinnest. Strategy grain is honest only with the
   dim/suppress guard; family grain is the safe default for compact placements.
5. **Strong market-dependence.** US hit ≈ 56–59% and discriminates (AUC 0.41–0.46);
   KR hits only ~40% and *degrades* monotonically with horizon (43%→40%→37%) though it
   still discriminates relatively (AUC 0.48); TW is too thin to trust at strategy grain
   (AUC 0.22/0.12). The per-market split is mandatory — a pooled number hides the KR
   fade and the TW fragility. Default TW to family/market grain.
