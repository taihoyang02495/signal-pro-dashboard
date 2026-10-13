# Flip book v2 — operations log

Operational events of the Phase 1 book (`scripts/model_portfolio.py`). Not rule changes:
the rules are in `flip_book_v2_prereg.md` and are untouched. This file exists so the
Phase 1 report can say exactly where the forward record departs from how it was meant to
be produced.

## 2026-10-13 — orders written after their fill session opened

**What.** The book's invariant is that an order is written *before* its fill price exists
(decide on session D's close, fill at D+1's open). In the first four weeks, 16 orders were
written after the D+1 open they were filled at. The fills are recorded at that open as the
rule says; nothing was edited.

**Why.** The book ran at two fixed times (launchd, 02:00 and 13:00 UTC). The collectors run
on GitHub's scheduler, which started them 3.5–9.5 h late in October 2026 (KR/TW crons at
07:23/07:41 UTC began at 14:08–17:00 UTC; the US 21:07 UTC cron at 00:40–01:45 UTC, often
before Yahoo had published the day's bars, so US sessions landed a day later through the
heal step). KR/TW sessions therefore reached the store after the 13:00 UTC run and were
decided at 02:00 UTC — after the KR (00:00) and TW (01:00) opens. US was late when the
session itself arrived a day late.

**Does it bias the record?** The decision uses only session D's published state, so the
*choice* of orders is what an on-time run would have made (for KR/TW the session was
complete either way). The fill price is the D+1 open in both cases. What is not true is
that these orders could have been placed at that open in real time. The Phase 1 report
should list them and show the verdict with and without them.

**Fix (ops, 2026-10-13).**
- The book runs every hour (launchd `com.signalpro.model-portfolio`, minute 20), so a
  session is decided within the hour after it lands, before the next open.
- `WAIT_BEFORE_OPEN_H` 6 → 2.5: with hourly runs, a partial session waits for the
  late-published names until 2.5 h before the open (two or three runs remain), instead of
  being decided on partial data 6 h out.
- A decision written after its fill session opened pages `flip_book/LATE_DECISION`; the next
  on-time decision clears it.
- Upstream: a second US collect at 05:23 UTC, the watchdog re-dispatching the US again, and
  `daily_bars` dated by the last closed session (PRs #65, #66).

**Same day, later — the book moves to the cloud.** The first hourly day showed the
Mac asleep from 12:08 to 18:20 HKT (four runs missing, one skipped for "no network"),
and the KR/TW decisions fall in the HKT night. The book now runs at the end of every
collect job (`collect-us/kr/tw.yml`, after the heal step), so a session is decided
minutes after it is stored, whatever the Mac is doing. The Mac's hourly run stays as a
backup; a per-market lock (`mp_lock`, 20-minute expiry) keeps the two from writing at
once. Ops only; the rules are unchanged.

**The 16 orders.**

16 of 26 orders with a fill session (as of 2026-10-13):

| id | market | ticker | side | decided (session) | fill session | fill session opened (UTC) | order written (UTC) | late by |
|---|---|---|---|---|---|---|---|---|
| 4 | US | ARM | BUY | 2026-09-28 | 2026-09-29 | 2026-09-29 13:30 | 2026-09-29 13:35 | 0.1 h |
| 10 | KR | 078930.KS | BUY | 2026-10-01 | 2026-10-02 | 2026-10-02 00:00 | 2026-10-02 01:47 | 1.8 h |
| 11 | TW | 2451.TW | SELL | 2026-10-01 | 2026-10-02 | 2026-10-02 01:00 | 2026-10-02 01:47 | 0.8 h |
| 12 | TW | 2330.TW | BUY | 2026-10-01 | 2026-10-02 | 2026-10-02 01:00 | 2026-10-02 01:47 | 0.8 h |
| 14 | US | NET | BUY | 2026-10-02 | 2026-10-05 | 2026-10-05 13:30 | 2026-10-06 02:50 | 13.3 h |
| 15 | US | ELV | BUY | 2026-10-02 | 2026-10-05 | 2026-10-05 13:30 | 2026-10-06 02:50 | 13.3 h |
| 16 | US | NUE | BUY | 2026-10-02 | 2026-10-05 | 2026-10-05 13:30 | 2026-10-06 02:50 | 13.3 h |
| 17 | KR | 402340.KS | BUY | 2026-10-06 | 2026-10-07 | 2026-10-07 00:00 | 2026-10-07 02:00 | 2.0 h |
| 18 | KR | 000150.KS | BUY | 2026-10-06 | 2026-10-07 | 2026-10-07 00:00 | 2026-10-07 02:00 | 2.0 h |
| 19 | KR | 095340.KQ | BUY | 2026-10-06 | 2026-10-07 | 2026-10-07 00:00 | 2026-10-07 02:00 | 2.0 h |
| 20 | TW | 2330.TW | SELL | 2026-10-06 | 2026-10-07 | 2026-10-07 01:00 | 2026-10-07 02:00 | 1.0 h |
| 21 | TW | 3017.TW | BUY | 2026-10-05 | 2026-10-06 | 2026-10-06 01:00 | 2026-10-07 02:00 | 25.0 h |
| 22 | TW | 6669.TW | BUY | 2026-10-06 | 2026-10-07 | 2026-10-07 01:00 | 2026-10-07 02:00 | 1.0 h |
| 23 | TW | 2886.TW | BUY | 2026-10-06 | 2026-10-07 | 2026-10-07 01:00 | 2026-10-07 02:00 | 1.0 h |
| 24 | KR | 402340.KS | SELL | 2026-10-07 | 2026-10-08 | 2026-10-08 00:00 | 2026-10-08 13:13 | 13.2 h |
| 25 | KR | 000150.KS | SELL | 2026-10-07 | 2026-10-08 | 2026-10-08 00:00 | 2026-10-08 13:13 | 13.2 h |
