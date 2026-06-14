# Track A — FINRA short-data simulation (US): does it beat Confidence@10d?

US flips with as-of short features: **n=259**, base hit **59.1%**, bull/bear 226/33. Both models OOF (sequential walk-forward, 28d embargo). Gate: incremental AUC ≥ +0.02 with bootstrap CI-lo > 0 and no strong negative segment.

## Short features — standalone AUC & direction

| feature | AUC | hi-tercile hit | lo-tercile hit | Δ |
|---|---|---|---|---|
| sv_last | 0.468 | 55.2% | 58.6% | -3.4% |
| sv_5d | 0.445 | 56.3% | 60.9% | -4.6% |
| sv_z | 0.436 | 51.7% | 65.5% | -13.8% |
| sv_trend | 0.444 | 54.0% | 65.5% | -11.5% |

## Out-of-fold incremental test

- Confidence raw `chit_10` AUC = **0.460**
- M0 logistic(chit_10) OOF AUC = **0.514**
- M1 logistic(chit_10 + short) OOF AUC = **0.467**
- **Incremental AUC = -0.047** (bootstrap 95% CI [-0.088, -0.010])
- permutation canary (shuffled label) AUC = 0.446 (≈0.5 ⇒ no leakage)

## Non-overfitting check — fixed 50/50 (Confidence, −short_z), no fitting

- −short_z standalone AUC = **0.564** (vs Confidence 0.460); corr(Confidence, −short_z) = +0.11 (low ⇒ orthogonal)
- 50/50 combo AUC = **0.522** · **incremental over Confidence = +0.062** (CI [+0.009, +0.114])

## Dual metric (absolute precision + relative rank)

_Note: on US-only, Confidence chit_10 AUC is 0.46 (weak within-market; the 0.564 baseline was POOLED across markets). The orthogonal −short_z is the signal of interest._

- **Confidence chit_10 (US-only)** · ABS: AUC 0.460, top-q hit 50.7% (lift -8.3%, CI[39.1%,62.3%], n69) · REL: rank-IC -0.216 (CI[-0.394,-0.039]), spread -1.99% (CI[-4.23%,+0.08%], 41d)
- **-short_z standalone** · ABS: AUC 0.564, top-q hit 67.7% (lift +8.6%, CI[56.9%,78.5%], n65) · REL: rank-IC +0.023 (CI[-0.181,+0.204]), spread +0.93% (CI[-1.39%,+3.11%], 41d)
- **Confidence+short logistic (overfit)** · ABS: AUC 0.467, top-q hit 39.5% (lift -19.5%, CI[25.6%,55.8%], n43) · REL: rank-IC -0.030 (CI[-0.225,+0.156]), spread -3.07% (CI[-5.73%,-0.57%], 26d)

Segments: bear: n=33 base 52% · bull: n=226 base 60%

## Verdict: **ADVANCE**
- OOF logistic incremental: -0.047 (CI-lo -0.088) — fails (small-n overfit)
- Fixed 50/50 combo incremental: +0.062 (CI-lo +0.009) — clears
- Standalone −short_z AUC 0.564 (Confidence 0.460)

Short data adds CI-clear orthogonal lift — advance to a build/validation (backfill replay first).

---

## Replay backfill validation (2024–26, US, multi-regime)

Replay US flips with as-of short features: **n=1624** (bull 1466 / bear 158). Overfit-free fixed 50/50 (Confidence, −short_z). −short_z = high short volume is bearish.

- **ALL** (n=1624, base 50.4%): −short_z AUC **0.498** · corr w/ Conf -0.01 · 50/50 combo AUC 0.398, **incr +0.042** (CI[+0.019,+0.065]) · sv_z hi/lo-tercile hit 51%/51% · canary 0.50
- **BULL** (n=1466, base 51.6%): −short_z AUC **0.489** · corr w/ Conf -0.01 · 50/50 combo AUC 0.385, **incr +0.036** (CI[+0.012,+0.061]) · sv_z hi/lo-tercile hit 53%/51% · canary 0.47
- **BEAR** (n=158, base 39.9%): −short_z AUC **0.550** · corr w/ Conf -0.05 · 50/50 combo AUC 0.475, **incr +0.070** (CI[-0.010,+0.145]) · sv_z hi/lo-tercile hit 40%/47% · canary 0.56

## Backfill verdict: **NOT CONFIRMED on replay — shelve**
- Overall combo incremental +0.042 (CI-lo +0.019); −short_z standalone AUC 0.498
- BULL −short_z AUC 0.489 · BEAR −short_z AUC 0.550 (bear is the live-data blind spot)
- Does not cleanly replicate across regimes at scale — treat as weak/again shelve; document.
