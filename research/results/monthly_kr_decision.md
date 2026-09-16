# Monthly KR cross-sectional book — decision

**Verdict: `SHIP NOTHING`.** Run `20260916T191304Z-a7df1e3`, the pre-registered
gate in `monthly_kr_prereg.md` (amendments A1/A2 recorded before this run),
200 within-date permutations, 50 RANDOM seeds, walk-forward 2018-06-01 →
2025-12-31 (91 rebalances, 8 sequential folds, 63-day embargo), TEST
2026-01-22 → 2026-09-16 (9 rebalances, printed only). Report:
`monthly_kr_bakeoff.md` / `.json`; every run in `monthly_kr_ledger.csv`.
Executed in the session container on the artifact dataset because GitHub
Actions on this repository is billing-blocked (see the end); the workflow
`monthly_kr.yml` reproduces it once billing is restored.

## The one table that matters

| condition | pass | detail |
|---|:--:|---|
| W1 COMPOSITE − RANDOM_mean | ❌ | +0.00001/day [−0.00035, +0.00035], 90 effective blocks |
| W2 COMPOSITE − KOSPI (o2o) | ❌ | −0.00032/day [−0.00070, +0.00006] |
| W3 IR vs KOSPI > 0.5 and ≥ 6/8 folds | ❌ | IR −0.58 [−1.29, +0.13]; folds > 0: 3 of 8 |
| W4 IR above RANDOM 95th and permutation 95th | ❌ | −0.58 vs −0.17 (50 seeds) and −0.30 (200 permutations) |
| W5 robust to slip ×2 / 1 % floor | ❌ | every CI-lo negative |
| W6 turnover ≤ 0.40, cost ≤ 5 %/yr | ❌ | 0.55 per rebalance; 4.5 %/yr |
| W7 DSR > 0.5, BH keeps primary | ❌ | DSR 0.004; permutation p 0.40 |
| W8 bear-day excess ≥ 0 | ✅ | +0.00017/day over 933 bear days |
| W9 fills, eligibility, delisted path | ✅ | 100 % fills ≤ 2 % ADV; ≥ 100 eligible on every date; 3 delisted/forced exits |
| W10 data conditions | ❌ | bad opens 9.7 % (per-name mean; bar-weighted 3.5 %, universe 0.37 %); coverage flows 100 % / fund 97 %; cache fresh |
| TEST (not a condition) | — | vs RANDOM +0.00094 [−0.00124, +0.00328]; IR vs KOSPI −0.85; no `OOS CONTRADICTION` |

W1 is the sentence: over 91 monthly rebalances of a 25-name KR book, the
composite of foreign/institutional flow, point-in-time value and low
volatility earned **one hundred-thousandth of a percent per day more than
a random 25-name book drawn from the same eligible names**, with a
confidence interval thirty-five times wider than the estimate.

## Arms (walk-forward, 91 rebalances, net of the pre-registered costs)

| arm | net win | Sharpe | max DD | mean net / trade | turnover / rb | cost / yr |
|---|---:|---:|---:|---:|---:|---:|
| COMPOSITE (primary) | 0.441 | +0.21 | −53 % | +0.22 % | 0.55 | 4.5 % |
| FLOW | 0.409 | +0.09 | −60 % | −0.17 % | 0.70 | 5.9 % |
| VALUE | 0.501 | +0.42 | −56 % | +1.28 % | 0.42 | 3.6 % |
| LOWVOL | 0.469 | +0.33 | −47 % | +0.74 % | 0.42 | 3.4 % |
| MOM (reported only) | 0.433 | +0.38 | −56 % | +1.45 % | 0.52 | 4.5 % |
| RANDOM, 50 seeds | 0.452 | +0.16 | −56 % | | | |

Variants of the primary (top 20 / 30, hold cap 1 / none, slip ×2, 1 % floor)
sit between Sharpe −0.02 and +0.24 — the same book. KOSPI over the same
window is the benchmark every arm loses to: the RANDOM book's IR against
KOSPI is −0.59 on average, i.e. **the equal-weight eligible universe itself
trailed the cap-weighted index** through the 2023–2025 large-cap
semiconductor rally, and no ranking inside that universe changed it.

Reading the legs honestly:

- **FLOW, the "information others do not use", was the weakest leg** —
  below RANDOM, the highest turnover, the largest drawdown. The 20/60-day
  foreign+institution net-purchase signal, ranked monthly, carried no
  return information at a one-to-three-month horizon in this universe.
  Diluting VALUE and LOWVOL with it is what made COMPOSITE indistinguishable
  from random.
- **VALUE (B/P, E/P, dividend yield from point-in-time KRX figures) is
  the only leg above RANDOM by more than noise-scale** (+0.42 vs +0.16
  Sharpe; win rate 0.50) and the only arm positive in the TEST window
  (+0.86). It is not a pass: it was never the primary, it was not
  compared against RANDOM with a CI, and reading it as one after the run
  is exactly the selection this program pre-registered against.
- **LOWVOL** helped the drawdown (−47 % vs −56 %) and little else. **MOM**
  was positive in-sample and −0.33 in TEST, the Korean pattern the
  literature warned about.
- Costs came in as pre-registered: **3.4–4.5 %/yr**, one-quarter of the
  weekly design's 15–18 %. The structural gain of the redesign was real;
  it just had no alpha to protect.

## What this does and does not say

- It says: with survivorship-free KRX data, correct point-in-time
  fundamentals, real flows, and the user's clock (decide at the month's
  last close, fill at the next open), **this composite has no edge that
  the pre-registered gate can detect, and the point estimates are on the
  wrong side of zero against both controls.** The detectable size was
  ≈ 5–7 %/yr; the estimate is ≈ 0 %/yr vs RANDOM and ≈ −8 %/yr vs KOSPI.
- It does not say KR value is dead: VALUE's numbers are consistent with
  the literature-sized premium, but establishing that requires a new
  pre-registration with VALUE (or VALUE+LOWVOL) as the primary, on data
  that has now been used once. The honest cost of that is the TEST window
  being fresh only from 2026-10.
- W10's "bad opens 9.7 %" is the per-name average pre-registered in the
  code; bar-weighted it is 3.5 % over all names and 0.37 % over universe
  names, and none are corrupt (every one a zero-volume halt). The verdict
  does not depend on it — W1–W7 fail on their own — and the next
  pre-registration should state the bar-weighted, universe-restricted
  measure explicitly.

## Consequences

1. **No capital, no shadow.** The program's own rule: `SHIP NOTHING` means
   no paper trading either. Phase F is not started.
2. **The pipeline stays.** The KR point-in-time dataset (10 years, four
   families, delisted names kept), the monthly simulator, the gate, and
   the daily append are assets independent of this verdict; the daily
   append keeps the dataset current at no cost.
3. **What a next registration could be** (each is a *new* prereg, not a
   re-run): (a) VALUE-primary or VALUE+LOWVOL, KR, same universe and gate,
   TEST fresh from 2026-10; (b) the US extension from the plan (EDGAR
   point-in-time fundamentals, earnings-surprise drift), where the
   literature and the cost base are both more favourable; (c) a
   fundamentally different KR information source (DART filing dates for
   post-announcement drift), which the plan already scoped as phase 2.
   The next step is the user's call; nothing here argues for (a) over (b)
   on evidence, only on data already in hand.

## Data behind the run (first survivorship-free KR panel in this repository)

Source: KRX cross-sections through `pykrx` 1.2.x with a free data.krx.co.kr
login (the endpoints reject anonymous callers from GitHub runners). Built
by `kr_altdata_backfill.yml` run 35110450735 plus one local refill; every
family-year is a workflow artifact and a per-year Actions cache.

| family | what | 2017 | 2018–2025 | 2026 (to 09-16) |
|---|---|---|---|---|
| ohlcv | open/high/low/close/volume/value/등락률, both boards | complete | complete, every session, both boards | complete |
| mcap | close, market cap, shares | complete | complete | complete |
| fund | BPS/PER/PBR/EPS/DIV/DPS as shown by KRX that day | KOSDAQ half missing Jan 2 – Feb 28 | complete | complete |
| flows | net purchases by foreign / institution / pension / individual / other corp | KOSDAQ half missing Jan 2 – Jun 28 | complete | complete |
| universe | month-end top-300 mcap ∪ KOSPI200 ∪ KOSDAQ150, delisted names kept | 118 month-ends 2016-12 → 2026-09, 857 names ever, 387–427 per month-end |||
| index | KOSPI (1001) OHLCV | 2017-01-02 → 2026-09-16, 2,380 sessions |||

The 2017 gaps come from a row rail set at 1,200 KOSDAQ names when the
early-2017 fundamentals table had ~1,194; they lie entirely before the
first decision date (2018-06-29) minus the longest look-back (252 sessions
for the vol leg, which uses OHLCV, complete), so no decision in this run
touched a missing row. The rail is now 1,000.

Facts established on the real data before the run (recorded as prereg
notes A1/A2, none a rule change):

- **Point-in-time fundamentals.** KRX EPS/BPS step once a year (Samsung:
  2023-05 and 2024-05 in the spike), so the value legs carry no future
  information and are up to 15 months stale by construction.
- **KRX encodes losses as zeros.** EPS = PER = 0 for loss-makers (18% of
  universe rows), BPS = PBR = 0 where book is negative or uncomputed (3%).
  The E/P and B/P legs put every such name at 0, tied at the bottom.
- **Split adjustment reconciles.** Samsung's 50:1 split (2018-05-04)
  reproduces from the KRX 등락률 chain to the won.
- **Phantom sessions.** Two 2026 dates the exchange calendar lists as
  sessions were holidays (06-03 local election, 07-17); KRX echoes the
  previous prices with zero volume and no flows. They are dropped by the
  loader and never became bars or decision dates. 2017–2025 have none.
- **Open quality.** Over all 5.2 M bars 2018-03 → 2026-09, 3.5% have no
  open, every one a zero-volume halt (no corrupt opens: none outside the
  day's high/low). Restricted to point-in-time universe names it is 0.37%
  (0.2–0.5% per year). The report's W10 figure is the *per-name average*
  of the bad-open share, which weights tiny and delisted names' long halts
  equally with Samsung; that reading is what the code pre-registered and
  it is reported as such, with the bar-weighted figures beside it.
- **Flows gaps.** Names absent from an investor's KRX table (0.2–0.4% of
  universe rows for foreign/institution) are read as zero net purchase.
- **Coverage on decision dates.** Every one of the 104 decision dates had
  ≥ 100 eligible names (median 280); flows coverage 100%, fundamentals
  97% (≥ 95% required).

Turso holds the point-in-time universe and, from now on, the daily append;
the historical family rows live in the CSV artifacts/caches only (the
per-session Turso batch took ~80% of a backfill session and was dropped
from the backfill before the first complete run).


## Infrastructure note: GitHub Actions is billing-blocked

The backfill's first (superseded) run alone consumed roughly 18 job-hours
of the private-repository minute budget; from 17:52 UTC on 2026-09-16
every job on this repository fails at start with GitHub's message *"recent
account payments have failed or your spending limit needs to be
increased"*. Until Billing & plans is fixed no workflow runs — not the
engine tests, not the daily collectors (`collect-kr`, `collect-us`,
freshness), not this gate. This run was therefore executed in the session
container on the same artifacts; `monthly_kr.yml` re-runs it as the
reproducibility check once billing is restored (dispatch, or push to
`research/harness/kr_bakeoff.py`).
