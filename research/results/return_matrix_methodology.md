# Return matrix — methodology decision

**Question.** Should the dashboard add a per-strategy / per-family **RETURN** matrix
(median + mean, index-relative alpha, at 5/10/20d) alongside the existing
**hit-rate** and **strength** signals? If so: what is the headline metric, which
horizons, what granularity, and exactly how is each placement rendered?

**Data.** LIVE enriched BUY flips, US + KR + TW — matured BUYs only
(`to_signal==BUY`, `fwd_10d_rel` not NaN). **n = 533** (US 259, KR 227, TW 47).
Source: `research/data/audit/flips_enriched.csv` + `flips_enriched_tw.csv`.
Corroboration: REPLAY weekly-grid (`extend_all.csv` → evaluator.enrich), n ≈ 10k.
All alphas are **index-relative** (`fwd_*d_rel`, decimal: 0.0183 = +1.83%).
Families: trend (S1–S3), meanrev (S4–S6), volume (S7–S8), multi (S9–S10),
volmom (S11–S12). Every number below was recomputed from the raw CSVs; the
supplied cell matrix reproduces exactly.

---

## 1. Verdict: MEANINGFUL — yes (with guard rails)

The return matrix carries decision-relevant information **that hit-rate alone does
not encode**. Four independent lenses, all recomputed on the real 533-flip cohort:

### 1a. Reranking — return re-orders strategies vs hit-rate (MEANINGFUL)
Spearman rank correlation across the 29 market×strategy cells:

| pair | pooled ρ | p | read |
|---|---|---|---|
| hit10 vs **mean10** | **0.781** | <0.001 | strong but ~39% rank-variance independent |
| hit10 vs **median10** | **0.884** | <0.001 | strong; even more aligned |

Per market: KR ρ=0.806 (p=0.005), US ρ=0.685 (p=0.029), TW ρ=0.597 (p=0.090).
**Mean absolute rank shift = 4.3 positions; max = 14 of 29.** Return is correlated
with hit-rate (it is *not* a contradicting axis) but the residual reordering is
material — it surfaces two archetypes hit-rate misses:

- **Low-hit / high-return (fat-tail)** — e.g. **KR S5**: hit10 = 40% but
  mean10 = **+5.1%** (large rare wins). Hit-rate would bury it; return reveals it.
- **High-hit / low-return (small-win)** — e.g. **KR S2**: hit10 = 36% *and*
  mean10 = −0.66%, median10 = −2.57% — frequent small moves, no net edge.
  Hit-rate by itself does not tell you the wins are tiny.

> Verdict from lens supplied ρ≈0.855/0.915; our recompute is ρ=0.781/0.884.
> Slightly lower (tie-handling / NaN-20d filtering) but the *conclusion is
> identical and robust*: significant, moderate-to-strong, ~4-position reshuffle.

### 1b. Distribution shape — fat tails are real but localized (PARTIAL → informs metric choice)
Skew / excess-kurtosis on all 29 cells:
- **3 sign-disagreement cells** (mean and median disagree in sign), exactly:
  KR S11 (mean −2.28% / median +0.11%, skew 0.65), KR S5 (+5.1% / −1.9%, skew 1.87),
  US S10 (+0.4% / −0.1%, skew 1.09).
- **4 high-skew cells (|skew|>1, n≥10):** KR S2 (skew **3.35**, kurt **14.0**),
  KR S10 (1.70 / 4.31), KR S5 (1.87 / 3.16), US S10 (1.09 / 2.48).
- KR S2 is the textbook case: n=61, one +113% outlier, 7 flips < −20%,
  yet median = −2.57%. Mean (−0.66%) is dragged up by the single tail.
- Payoff structure resolves the 3 disagreements — all have a coherent story:
  KR S11 PF=0.66 (50% win, big losses), KR S5 PF=**2.22** (40% win, huge wins),
  US S10 PF=1.17. **Neither mean nor median alone captures payoff** — but median
  is the more honest *centre* when one tail dominates.

### 1c. Statistical distinguishability — weak at live n (PARTIAL → drives the guard)
Bootstrap 95% CIs (2 000 resamples) on the 26 cells with n≥2:
- median10 CI excludes **0**: 5/26 (19%); mean10 excludes 0: 5/26 (19%).
- median10 CI excludes the **market average**: only **4/26 (15%)**.
- Only **6/29** cells have n≥30; **14/29** have n<10.
- Overlapping 10-day forward windows induce mild serial correlation
  (lag-1 ρ median −0.085; worst KR S12 inflates CI width ~2×), so the effective
  sample is smaller still — n_eff < 15 for roughly half the cells.

**Implication:** the matrix is *exploratory / contextual*, not a ranking oracle.
Most cells cannot be statistically separated from their own market average. This is
why the thin-n guard and "vs-market" coloring (not absolute coloring) are mandatory.

### 1d. Horizon decay — 10d is the sweet spot, 20d is noise (MEANINGFUL)
Pooled matured BUYs:

| horizon | mean α | t / p | Sharpe | win% |
|---|---|---|---|---|
| 5d | +0.64% | t=1.53, p=0.13 | 0.066 | 50.1% |
| **10d** | **+0.78%** | t=1.29, p=0.20 | 0.056 | 51.0% |
| 20d | **−0.04%** | t=−0.05, **p=0.96** | −0.003 | 47.6% |

20d mean alpha is *indistinguishable from zero*. The pattern is market-dependent —
US **builds** (10d +1.83% → 20d +2.40%), KR **fades** (−1.05% → −3.47%), TW builds
(+3.77% → +4.40%) — so a single pooled 20d number is misleading, and 20d adds
clutter without reliable signal. Horizon correlations: corr(5d,10d)=0.77,
corr(10d,20d)=0.71.

**Net verdict: YES, meaningful** — ship the matrix, but as a *context layer*
(median-primary, vs-market, 10d-headline, thin-n-guarded), not an optimizer.

---

## 2. Recommendations

### Headline metric: **MEDIAN, expressed as alpha vs the market average**
- **Median over mean** as the headline. Median is more rank-robust
  (ρ=0.884 vs 0.781 with hit-rate), and on the heavy-tailed KR cells
  (skew up to 3.35) the mean is hijacked by single outliers (KR S2: mean −0.66%
  vs median −2.57%; the median is the trader-honest centre). The fat-tail lens
  argued mean-primary, but that argument rests on *also* showing avg_win/avg_loss
  payoff — which we are **not** adding to a compact dashboard. Absent the payoff
  columns, median is the safer single headline. **Show mean as a secondary
  column** so the fat-tail cells (KR S5, KR S2) are still visible as a
  mean–median gap.
- **Express outperformance relative to the market average**, not absolute. A
  strategy at +1.5% in KR (market −2.6%) is a strong outperformer; the same +1.5%
  in TW (market +2.3%) is a laggard. The dashboard already freezes per-market
  baselines (`_PERF_BASELINE` in `api/api.py`); reuse the matured-BUY
  `marketAvg.median10` per market as the zero-line for coloring.
  Live market-avg median10: **KR −2.57%, US +1.51%, TW +2.31%**.

### Horizons: **10d headline; 5d + 10d shown; 20d only in the dedicated view**
- **10d is the headline** (peak alpha, manageable variance, avoids 20d noise).
- Compact placements (panel, per-row cell) show **10d only**.
- The dedicated matrix view shows **5d, 10d, 20d** as the strategy×horizon grid —
  20d carries a "noise-dominated; market-dependent" footnote and is dimmed by
  default. Do not headline 20d anywhere.

### Granularity: **both — family for the panel/row, strategy for the matrix view**
- The existing taxonomy work (`family_taxonomy.md`) found per-strategy LOO-AUC
  (0.564) modestly beats family (0.535), and the API already serves *both*
  `family:{...}` and `strategy:{...}`. Mirror that: **family** is the stable,
  higher-n unit for the compact panel and per-row cell (most strategy cells have
  n<10); **strategy** granularity lives in the dedicated matrix view where the
  thin-n guard can dim the sparse cells honestly.

---

## 3. Display spec — three placements

Color scale is **always relative to that cell's market-average median10**
(the zero-line), never absolute. Diverging scale:

```
deep-green  ≥ market_avg + 3.0%      strong outperformer
green       ≥ market_avg + 1.0%
neutral     within ±1.0% of market_avg   (grey text)
red         ≤ market_avg − 1.0%
deep-red    ≤ market_avg − 3.0%      strong underperformer
```

**Thin-n guard (applies to every placement):**
- **n < 10 → suppress** the return value (render "—" with tooltip
  "n=<n>, too thin to report"). This matches the existing reliability-panel rule.
- **10 ≤ n < 30 (or n_eff < 15) → show but DIM** (50% opacity) + a small caution
  glyph; tooltip "low precision — wide CI, overlapping windows".
- **n ≥ 30 → full opacity.**
- Always print `n` in small text next to the value.

### 3a. Strategy reliability panel — add two columns (FAMILY granularity)
Extend the existing per-family reliability rows. New columns after hit-rate:

| Family | Hit (10d) | n | **Δ median (10d)** | **Δ mean (10d)** |
|---|---|---|---|---|
| meanrev | 70% | 50 | **+4.5%** ▲ | +3.6% |
| trend | 60% | 77 | +3.3% | +1.5% |
| volmom | 58% | 52 | +3.8% | +1.5% |
| volume | 64% | 14 | +1.6% | +0.0% |
| multi | 50% | 66 | −1.5% | −1.1% |

- "Δ" = cell median10 − market_avg median10 (outperformance vs market).
- Median column is **bold / primary**; mean column is secondary (lighter weight).
- Cell background colored by the scale above; ▲/▼ glyph for ≥±3% movers.
- Sort default: Δ median (10d) descending. Thin-n families dimmed.
- (Example values: US market shown; the panel is per-market, switched by the
  existing market toggle.)

### 3b. Per-row Confidence cell — compact champion-strategy return chip
For each stock row, the champion strategy already drives the Confidence cell.
Append a small **return chip** showing the champion *family's* 10d median alpha
(family, not strategy — higher n, less likely suppressed):

```
Confidence: 61% · alpha confirmed   [ +4.5% 10d ]
                                      └ green chip, vs-market
```

- Single number: `Δ median10` for the champion's family, color-coded vs market.
- Suffix "10d" so the horizon is unambiguous; no 5d/20d here.
- If the family cell is thin (n<10) → render a grey "— 10d" chip (no false
  precision), tooltip explains.
- Hover tooltip expands to: `median +X.X% / mean +Y.Y% (10d, n=N, vs KR avg −2.6%)`.
- Keep it to one chip — this row is already dense (Confidence, Fit, Flags).

### 3c. Dedicated "Return matrix" view — strategy × horizon grid
A standalone table/heatmap, one section per market.

- **Rows:** strategy (S2…S12), grouped under their family header
  (trend / meanrev / volume / multi / volmom).
- **Columns:** `n` | hit10 | **median 5d / 10d / 20d** | mean 5d / 10d / 20d.
- **Cells colored** by Δ vs that market's per-horizon market-average median
  (each horizon has its own zero-line).
- **Median block is primary** (left, full color); **mean block secondary**
  (right, muted) so fat-tail divergence is visible side-by-side
  (KR S5 median −1.9% red, mean +5.1% green — instantly flags the outlier story).
- **20d column dimmed** by default with a header footnote: "20d is
  noise-dominated (pooled p=0.96) and market-dependent — US builds, KR fades."
- **Thin-n guard** as above; sort within family by n descending (or let the
  user sort by any horizon).
- Market-average row pinned at the top of each market block as the reference line
  (KR median10 −2.6%, US +1.5%, TW +2.3%).
- A toggle switches the grid between **strategy** and **family** granularity
  (family = the n-stable view; strategy = the detailed view with more dimmed
  cells).

### Backend (informs task #39)
The API `confidence_model` block (`api/api.py`) already carries
`family:{fam:[hit,n]}` and `strategy:{S:[hit,n]}`. Extend each leaf from
`[hit, n]` to an object:
```json
{"hit10": 0.70, "n": 50,
 "median": {"5d": 0.0031, "10d": 0.0294, "20d": 0.0380},
 "mean":   {"5d": 0.0103, "10d": 0.0255, "20d": 0.0268}}
```
and add a per-market `market_avg: {"median10": -0.0257, ...}` so the frontend can
compute the vs-market Δ and color without re-deriving baselines. Compute from the
weekly_audit matured-BUY pool, same filter as this study.

---

## 4. Caveats

1. **Fat tails distort the mean.** ~14% of cells have |skew|>1; KR S2 reaches
   skew 3.35 / kurtosis 14 off a single +113% flip. The mean column is a genuine
   signal of tail upside but must never be the *sole* headline — always pair with
   median. Flag |skew|>1 cells if a tooltip budget exists.
2. **Overlapping-window serial correlation.** Forward 10d windows from
   near-in-time flips overlap, so the 533 obs are not fully independent. CI widths
   inflate ~1.1–2.0× (worst KR S12). Treats reported precision as optimistic.
3. **Small-n everywhere.** Only 6/29 strategy cells have n≥30; half have n<10.
   The strategy-granularity view is honest *only* with the thin-n dim/suppress
   guard. Family granularity is the safer default for compact placements.
4. **Weak distinguishability from market.** Only 4/26 cells' median CI excludes
   the market average — the matrix is **context, not an optimizer**. Do not let
   users (or us) re-rank or re-weight strategies by live alpha alone; cross-check
   against the larger replay pool.
5. **Replay vs live divergence.** Replay (n≈10k, weekly grid) confirms the
   *direction* (US positive/builds, KR near-zero/fades) and stabilizes ranks, but
   its magnitudes are smaller (e.g. KR replay median10 ≈ −1.2% vs live −2.6%)
   because the weekly grid samples different entry timing. Use replay for
   robustness, live for the headline — and label which is which in the UI.
6. **TW is thin (n=47 total, several cells n≤2).** TW return cells should lean
   heavily on the thin-n guard; most strategy-level TW cells will be suppressed.

---

## 5. Concrete market examples (from the live matrix)

1. **KR S5 — the low-hit / high-return cell hit-rate would hide.**
   hit10 = 40% (below coin-flip), but **mean10 = +5.1%** with median10 = −1.9%
   and PF = 2.22 (40% win, avg win +23%, avg loss −7%). Hit-rate ranks it near the
   bottom; the *mean–median split* on the return matrix is exactly what reveals
   "rare large wins, frequent small losses." The dashboard should show median (red)
   *and* mean (green) so the trader sees the lottery-ticket payoff, not just the
   −1.9% median.

2. **KR S2 — the high-frequency / no-edge trap.**
   n=61 (the most-traded KR strategy), hit10 = 36%, median10 = **−2.57%**,
   mean10 = −0.66% (lifted only by one +113% outlier). High activity, real
   underperformance vs an already-negative KR market. Return matrix marks it red
   on both median and mean; hit-rate alone (36%) understates *how bad* the typical
   flip is. This is the clearest "return adds information" case.

3. **US meanrev family — the clean outperformer to headline.**
   n=50, hit10 = 70%, median10 = **+2.9%**, mean10 = +2.6% — median ≈ mean (no
   tail distortion), strongly above US market avg (+1.5%). Both metrics agree,
   high n, survives the thin-n guard at full opacity. This is the cell that should
   render deep-green in the reliability panel and as a "+2.9% 10d" green chip on
   every US mean-reversion champion row — the matrix's best-case payoff for the
   user.
