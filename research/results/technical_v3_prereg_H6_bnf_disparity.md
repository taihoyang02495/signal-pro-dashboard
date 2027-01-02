# Technical v3 - amendment H6: "BNF" 25-day disparity reversal from a video

Committed before the run. Owner's request, 2027-01-02. Source: https://www.youtube.com/watch?v=hLDk0K0J1JE (channel 세계의 트레이더,
2026-12-29); rules read from the full Korean transcript. **Paper only: TEST 2023-26 was already seen.**

## Rule as stated in the video
1. Watch: close / SMA25 below 80 and RSI(14) at or below 30 (same day here).
2. Buy: first day the MACD(12,26,9) histogram rises above 0 after that.
3. Stop: a close below the low of the decline (lowest low from the watch day to the signal day).
4. Target: twice the stop distance above the entry, filled intraday at the target (at the open if it gaps over).
5. Size: full slot up to a 10% stop distance, smaller in proportion beyond it (20% = half).
Not coded: "price levels where earlier declines stopped" (no definition given) and "larger target in rising markets" (no number given).

## Grid: 4 variants x 3 markets = 12 trials, 1,002 cumulative
- `bnf` (**primary**): signal at the close, filled at the next open, as in H1-H5
- `bnf_close`: filled at the signal close, as the video does (uses the close it trades on, so slightly optimistic)
- `bnf_mkt`: watch level 80 when the equal-weight market is above its 120-day average, 70 when below (video: 20-25% / 30-35%; the market
  definition is the analyst's)
- `disp85`: BNF's own entry per the video: disparity back to 85 instead of the MACD signal

10 slots of 10%, index members, cash 0%, usual costs. 2010-18, 2019-22 (20 seeds), TEST (50 seeds). Control: random index members bought on
the same days with the same stop distance, target and size. Also every signal without a slot limit, against the equal-weight market over the
same holding days.

## Bar, per market in TEST, for the primary
Book excess over the control: CI low > 0 and DSR > 0.95 at 1,002; median MDD no worse than -20%.

Known limit: index members only (S&P 500, KOSPI 200, TAIEX top 150). Most examples in the video are smaller Korean stocks, not covered here.
