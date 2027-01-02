# Technical v3 - amendment H7: "Testa" triple moving average pullback from a video

Committed before the run. Owner's request, 2027-01-02. Source: https://www.youtube.com/watch?v=SFOLFjJtCnE (channel 월가의 매매노트,
2026-12-15); rules read from the full Korean transcript. **Paper only: TEST 2023-26 was already seen.**

## Rule as stated in the video, and how it is coded
1. Trend: SMA5 > SMA25 > SMA75, all rising. Coded on the last day before the pullback; on the signal day the order must still hold and
   SMA75 must be rising.
2. Pullback: at least one close below SMA5; any close below SMA75 cancels it.
3. Buy: close crosses back above SMA5 on a bullish candle (close > open). A bearish cross is no signal and the pullback goes on.
4. Stop: lowest low of the pullback (signal day included), hit intraday, filled at the stop or at the open if it gaps below.
5. Target: 3 x the stop distance, intraday. If stop and target fall on the same day, the stop counts.
6. Alternative exit: once up by 1 x the stop distance the stop moves to the entry price, then follows each new high at that same distance
   (the distance after break-even is not given in the video).
7. Size: lose 2% of the account per trade.
Not coded: half off at an earlier congestion level (no definition). Volume at several times normal: no volume data, proxy below.

## Grid: 5 variants x 3 markets = 15 trials, 1,017 cumulative
- `t3` (**primary**): 3R target, 10 slots of 10%, next-open fill as in H1-H6
- `t3_close`: filled at the signal close, as in the video
- `trail`: trailing stop instead of the target
- `t3_risk2`: the video's size, 2% of equity at risk, no leverage, at most 10 names
- `t3_strong`: only names in the top 20% by 20-day return (analyst's stand-in for "where the money flows")

2010-18, 2019-22 (20 seeds), TEST (50 seeds). Control: random members that are in the same aligned trend, bought on the same days with the
same stop distance and exit. Every signal without a slot limit is compared with the equal-weight market over the same days. The primary is
also run at zero cost to show what costs take; this is not a candidate.

## Bar, per market in TEST, for the primary
Book excess over the control: CI low > 0 and DSR > 0.95 at 1,017; median MDD no worse than -20%.
Known limit: index members only; the video's examples are mostly small Korean stocks.
