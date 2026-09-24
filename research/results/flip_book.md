# Model portfolio, retrospective — verdict: `SHIP NOTHING`

Run 2026-09-24 against `model_portfolio_prereg.md` (+ amendments A1, A2) on the
**1,402 flips the system actually published**, 2026-03-30 → 09-23.
Harness: `research/harness/flip_book.py`. Every run row: `flip_book_ledger.csv`.

## The one table that matters

| | US | KR | TW |
|---|---:|---:|---:|
| G1 model − RANDOM, bp/day [95 % CI] | −4.8 [−19.1, +9.3] ❌ | +10.2 [−10.8, +34.8] ❌ | +5.0 [−14.8, +24.9] ❌ |
| G2 IR vs index (> 0.5) | −1.86 ❌ | −1.22 ❌ | −1.19 ❌ |
| G3 cost drag ≤ 10 %/yr | 0.5 % ✅ | 5.3 % ✅ | 4.0 % ✅ |
| G4 slippage ×2, CI-low > 0 | ❌ | ❌ | ❌ |
| G5 positive in both halves | ❌ | ❌ | ❌ |
| G6 data conditions | ✅ | ✅ (9 illiquid entries refused) | ✅ |

**G1, G2, G4 and G5 fail in all three markets. The verdict is `SHIP NOTHING`.**

Totals over the window, for context:

| | trades | model | RANDOM (50 seeds) | percentile | buy & hold | index |
|---|---:|---:|---:|---:|---:|---:|
| US | 32 | +5.8 % | +12.4 % | 32nd | +23.7 % | +21.5 % |
| KR | 67 | +5.3 % | −7.8 % | 84th | +12.3 % | +34.2 % |
| TW | 39 | +29.8 % | +24.0 % | 80th | +51.8 % | +48.1 % |

The book beat its random control in KR and TW on point estimates and lost in US,
but every confidence interval spans zero: with 32–67 trades over six months, the
book cannot distinguish itself from a coin flip. It lost to its index in all
three markets, by a lot.

## The signal is not the reason the book failed

Reported-only (amendment A2), because the registered book rejects most of the
signal: **the per-flip net return**, every BUY flip entered at the next open and
exited at the next open after its opposite flip, one slot notional, costs both
sides, against size-matched random picks held the same number of sessions.

| | flips | model | size-matched random (sd across seeds) | edge | win rate |
|---|---:|---:|---:|---:|---:|
| US | 129 | **+4.64 %** | +2.75 % (0.87) | +1.89 pp ≈ 2.2 σ | 70.5 % |
| KR | 95 | **+1.14 %** | −2.75 % (1.24) | +3.89 pp ≈ 3.1 σ | 42.1 % |
| TW | 52 | **+11.84 %** | +7.28 % (2.18) | +4.56 pp ≈ 2.1 σ | 86.5 % |

A flip beat a same-size random name over the same holding window **in all three
markets**, by 1.9 to 4.6 percentage points per trade. KR is the warning inside
the good news: the median KR flip *lost* 1.04 % and only 42 % were profitable —
the positive mean is a handful of large winners, which is a thin thing to trade.

So the failure is structural, not informational:

- **The book cannot hold what the signal finds.** Ten slots rejected 326 of 372
  US entries, 116 of KR's, 105 of TW's. What survived was chosen by the
  tiebreak — largest market cap — and in US the taken flips had a median cap of
  $135 bn against $63 bn for the skipped ones. The portfolio rule, not the
  signal, picked the book.
- **Partial exposure cannot beat a fully invested index in this tape.** The
  index returned +21 % (US), +34 % (KR), +48 % (TW) over six months. A long-only
  book sitting in cash whenever flips are scarce starts that race behind, and G2
  compares it to the index anyway. That bar was registered in advance and it was
  the wrong bar — an exposure-matched benchmark is the one that answers whether
  the *selection* adds anything.

## Provenance, including what went wrong

- **The first run was thrown away.** `yf.download()` shares state through
  yfinance's module-level cache, so fetching in a thread pool merged other
  tickers' columns into the saved frames: **219 of 676 price files** came back
  with `Open,Open,Open,…` and a `Close` belonging to whichever ticker won the
  race. All three index files read back as the same series (+7.87 % for the S&P,
  KOSPI and TAIEX alike, which is what exposed it). Refetched with process
  isolation; `flip_book.prices()` now **raises** on a malformed file rather than
  skipping it, because every number in the bad run still looked plausible.
- One file (`EQR`) could not be refetched (thin history) and is excluded; its
  3 flips are not in the book.
- A preliminary US run was executed and seen before amendments A1–A3 were
  recorded. It is void and reported nowhere — see the amendments for the
  sequence.

## Limits, as registered

1. **One regime.** Indices returned +21 % to +48 % over the window. A failure
   here is strong evidence; the trade-level edge is weak evidence.
2. **A v1 sample.** These flips came from the engine whose scoring defects were
   fixed on 2026-09-23 (`engine_v1_v2.md`). This says what the published product
   did, not what v2 will do.

## What this licenses, and what it does not

Nothing ships. The registered book is not worth capital, and this run cannot
authorise the v2 book either.

What it does justify is a **new** pre-registration, because the per-flip result
is the first positive control-beating number this program has produced across
three markets:

1. A book that can hold what the signal finds — more slots, or fractional sizing
   that does not force a 10-way choice.
2. Contention resolved by something that is not size.
3. An **exposure-matched** benchmark: the question is whether flip selection
   beats random selection at the same time in the market, not whether a
   part-time long book beats a full-time index.
4. The forward record on v2, which the prereg already requires: 6 months or 150
   flips before any capital decision.
