# Moat score v2: criteria (fixed 2026-12-31 before any v2 score is computed)

From TY's answers, 2026-12-31 18:22 SGT:
1. Cyclicals: any two of the three cycle tests.  2. Position is compared with the previous upcycle peak.
3. A loss in the downcycle is allowed if no share issue was needed.  4. A wide stable moat and a widening moat count equally.
5. Exporters against world peers, domestic firms against home peers.  6. Used for the core paper book AND the model portfolio
   (the latter needs its own pre-registration; see moat_cmp_prereg.md).
7. TY named 18 names seen as wide moat: Samsung Elec, SK Hynix, Samyang Foods, Leeno, Cosmax, Samsung Biologics; TSMC, MediaTek,
   Delta, Elite Material; MSFT, AMZN, NVDA, AVGO, GOOG, LLY, V, GEV. No name was given as "famous but no moat".

What had been seen before this was fixed: v1 ranks and gates of all names, the cycle table for about 17 names, and TY's list.
The criteria below are therefore not blind. TY's list is used only as a check. No rule or weight is changed to make a listed name pass.

## Score = 50% Strength + 50% Direction (0-100), shown separately
Strength (S): mean percentile of the module's five level measures, last 40 quarters.
Direction (D): mean percentile of the change (last 12 quarters against the 12 before) in ROIC (banks, insurers: ROE), gross margin (none: operating margin),
and sales share of the comparison set. At least 2 of 3 needed.
Percentiles are taken inside the comparison set. S also needs 3 of 5 measures, otherwise "unknown", never zero.
Labels: Wide+ (S>=70, D>=50), Wide- (S>=70, D<50), Widening (S 50-69, D>=70), else Not shown.

## Comparison set
World (three markets pooled, same GICS industry): semis, hardware, components, software, media, pharma, medtech, capital goods, autos, materials, energy, household products, food exporters.
Home: banks, insurance, telecom, utilities, retail, restaurants, real estate, domestic transport.
Fewer than 8 names: go up to the GICS industry group, pooled. The pool holds US, KR and TW index members only: no Japan, China or Europe.

## Modules (five level measures each)
- Technology IP (chip design, foundry, equipment, brands of hardware): median ROIC; gross margin; smallest fall in gross profit; gross profit growth per unit of R&D; share of quarters ROIC above 9.95%.
- Contract makers and components: median ROIC; gross profit growth (amount, not margin); inventory turns; operating margin stability; persistence. Gross margin level is not used.
- Software and internet: free cash flow margin; gross margin; worst year-on-year sales growth (stickiness); operating margin; median ROIC.
- Consumer brands: gross margin; gross margin kept in 2021-22 cost inflation; median ROIC; operating income per SG&A; persistence.
- Retail and restaurants: inventory turns; operating margin; median ROIC; worst year-on-year sales growth; persistence.
- Banks: median ROE; ROE persistence; efficiency ratio (low); provisions to assets (low); net interest margin.
- Insurance, payments, exchanges, asset managers: median ROE; persistence; operating margin; worst sales growth; combined ratio (insurers only).
- Pharma, medtech: gross margin; median ROIC; smallest fall in gross profit; gross profit growth per R&D; persistence.
- Capital goods, commercial services, transport: median ROIC; worst operating margin; persistence; sales growth; smallest fall in gross profit.
- Utilities, telecom, real estate: median ROIC (ROE); ROIC stability; operating margin; capital expenditure to sales (low); persistence.

## Cyclical module (replaces ROE/ROIC persistence and worst-quarter gates)
Who: Semiconductors, hardware, materials, energy, transport, capital goods whose trailing-12-month gross profit fell 30% or more in at least two separate
cycles since 2009, plus memory makers by business (Samsung Elec, SK Hynix, Micron, Nanya, Winbond, Macronix, WDC, SanDisk).
Cycles are found per name: a fall of 30% or more from a peak, ended by a recovery of 30% or more of the peak level or by a new high.
- C1 narrower: the last completed fall is smaller than the one before.
- C2 larger profit: the latest upcycle's peak trailing gross profit is above the previous peak (local currency; also shown in USD).
- C3 stronger position: share of the peer set's trailing sales (USD) at the latest point of this upcycle is above the share at the previous upcycle peak. Memory uses published DRAM revenue share, four-quarter mean.
Pass = two of three AND shares outstanding rose no more than 5% through the last downcycle (split-adjusted).
Among passers, S = percentile of through-cycle median operating margin, trough operating margin and median ROIC against the peer set; D = 100 x tests passed / 3.
A test without data is unknown, not failed; two unknown = no verdict.

## Evidence stage (top by score per market, plus all of TY's names)
Sources 0/1/2 as in v1. Final label needs one source at 2. Open breach (rival, technology or rule already taking share or price in reported numbers) is shown in the table; for v2 it
does not delete a name TY listed, it is shown beside it as the hardest reading.

## Check against TY's list
Report the mean percentile of the listed names within their comparison set, and how many get a label. 50 is what a random list would score.
Only positives are listed, so false positives cannot be measured.
Not a return forecast. No backtest. No probability attached.

## Implementation notes (added 10:30 UTC, still before any v2 score)
- Hardware split: names in "Technology Hardware & Equipment" with a median gross margin of 30% or more use the Technology IP module, the rest Contract makers. Communications equipment is always Technology IP.
- Comparison key = module + GICS industry (world) or module + market (home). Under 8 names: module + industry group pooled, then module pooled.
- Percentile = average rank / n x 100. Winsorising is not needed with ranks. ROIC below -100% or above 200% is treated as a data error and dropped (Cosmax shows -1459%).
- Memory: DRAM share, previous upcycle peak = mean of 3Q21-2Q22, latest = mean of 4Q25-3Q26.
- US duplicate share classes are scored once.
