# Phase 3 — B1 θ-sweep report

Grid: 72 configs scored on TRAIN (<2026-01-01); volume floor 40% of champion BUY count per market; ONE winner pre-registered, evaluated once on TEST (≥2026-01-22).

**Champion TRAIN baseline**: rel-hit@10d {'KR': '43.7%', 'US': '50.3%'}, n={'KR': 451, 'US': 1347}

**TRAIN winner**: θ_hi=0.45, θ_lo=0.4, weights=rank — mean rel-hit 48.4% (US 51.7% n=957, KR 45.0% n=322), exposure Sharpe 0.31

## Single-shot TEST verdict (consensus winner vs champion, BUY rel-hit @10d)

- **KR**: Δ = +1.0%  95% CI [-12.7%, +15.3%]  (n 61 vs 129) — not significant
- **US**: Δ = -2.0%  95% CI [-11.2%, +7.5%]  (n 177 vs 246) — not significant

Multiplicity note (B9): the winner was selected among 72 TRAIN configs; the TEST evaluation is single-shot and therefore unbiased for the selected config. Top-10 TRAIN grid in p3_theta_sweep.csv for stability inspection.

Top-10 TRAIN configs (stability check — a ridge, not a spike, is what robustness looks like):

 theta_hi  theta_lo weights  mean_rel_hit   sharpe
     0.45      0.40    rank      0.483776 0.308551
     0.40      0.35   equal      0.478775 0.294915
     0.40      0.40   equal      0.478775 0.294915
     0.50      0.40    rank      0.478056 0.297284
     0.35      0.25   equal      0.477665 0.336639
     0.35      0.30   equal      0.477665 0.336639
     0.40      0.25   equal      0.477665 0.336639
     0.40      0.30   equal      0.477665 0.336639
     0.30      0.10   equal      0.476629 0.467338
     0.30      0.15   equal      0.476629 0.467338
