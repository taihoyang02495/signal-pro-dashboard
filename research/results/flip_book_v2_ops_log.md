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

## 2026-10-14 — a TW order expired on a vendor gap; the US second fire replaced

**TW 2451.TW BUY (order 27) expired.** Decided on 2026-10-08 (written 10-09 02:00 UTC,
before the open), effective 2026-10-12 — the exchange's next session, the market having
been closed 10-09 and 10-10. Taiwan traded on 10-12 (^TWII has the bar), but Yahoo served
no 10-12 bar for TW stocks until 10-14, so on 10-13 the book found "no fillable open" and
expired the order, as the rule requires ("an unfillable open expires the order instead of
inventing a price"). The ledger is left as written. For the Phase 1 report: this is a data
vendor gap, not a signal or rule outcome. The open Yahoo later published for 2451.TW on
10-12 was 288.0 (10-13 open 282.5), so the counterfactual is a fill at 288.0 plus costs.
The whole TW 10-12 session was missing from the store for the same reason; the heal step
re-reads the last three sessions, so the TW collect of 10-14 is the last one that can add
it.

**US: the 05:23 UTC collect fire is replaced by a 03:53 UTC watchdog check.** The 05:23
fire (2026-10-12) was started by GitHub at 12:47 UTC on 10-13 — 43 min before the US open.
The US session of 10-13 was rescued instead by the watchdog: the 21:07 collect ran at 00:14
UTC and found nothing published (Yahoo posts US daily bars ~4-6 h after the close; all 250
were there at 02:13), the 23:53 watchdog ran at 02:11, re-dispatched the collector (#69), and
the cloud book decided at 02:17 UTC, 11.2 h before the open. A second US watchdog check at
03:53 UTC (Tue-Sat) now gives a second chance; it costs about a minute and does nothing when
the data is there.

## 2026-10-15 — TW 2026-10-12 restored; five flips for it were written two days late

**Restored.** The heal step of the 10-14 TW collect (12:58 UTC) inserted all 100 TW
snapshots for 2026-10-12 (listed in `gap_fills`, engine v2). The 102 `daily_bars` rows for
that day were added by hand on 10-15 from Yahoo's data cut at 10-12, through
`xsection_score.bar_rows()` and `INSERT OR IGNORE`.

**Five flips dated 2026-10-12 were written on 2026-10-14 12:56 UTC** (2609, 2356, 3702,
2377, 8454 — all SELL→BUY). The collector re-derives recent transitions on every run; once
Yahoo had the 10-12 bar, the 10-14 run found them. Nobody could have seen them on 10-12.
The book did not act on them: its TW cursor was already past 10-12, so no order exists for
that session. Any count of TW flips by date must use `inflection_events.collected_at` to
tell these apart from flips seen on the day.

**A slip, corrected.** Running `xsection_score.py --market TW --ref-date 2026-10-12` on
10-15 01:48 UTC wrote no bars (the script takes each name's *last* bar, which was 10-15),
and it wrote 101 `xsection_scores` rows dated 2026-10-15 from a TW session still trading.
Those rows were deleted at once (all 101 had `created_at` 2026-10-15T01:48:31Z); the
10-15 TW collect writes the real ones. `--ref-date` does not work for a past date.

## 2026-11-04 — amendment (user decision): a session that reaches the book late

**Decided by the user on 2026-11-04 (option b), in force from that day.** This changes how
the book handles one situation; the entry, exit, capacity and cost rules of
`flip_book_v2_prereg.md` are otherwise unchanged. The Phase 1 report must state it.

**The situation.** From 2026-11-02 Yahoo published KR and TW daily bars hours to a day late
(KR 11-02/11-03 and TW 11-02 had no bars 12 h after the close). Such a session is stored the
next day — by the heal step, or by a later collect that back-dates the session's flips — and
so reaches the book *after* the open its orders would fill at. TW 11-02's two BUY flips
(1402, 2882) were decided 14.4 h after the 11-03 open; they expired unfilled only because the
11-03 open was not yet in the data. KR 11-02 reached the book with no flips at all.

**The rule.** When the book decides a session whose next open has already passed:
- its BUY flips are written to `mp_orders` with status `missed` — never armed, never filled,
  taking no slot — so the report can count them;
- its SELLs are kept, but fill at the first open still ahead (`effective_date` set at
  decision time), not at the open that has already happened;
- `flip_book/LATE_DECISION` pages; the next session decided in time clears it.
Before this, such orders were written as ordinary pending orders and could fill at a price
already known when they were written.
