"""
Tests for scripts/model_portfolio.py — the Phase 1 book of flip_book_v2_prereg.md.

Against SQLite with injected prices, so nothing here touches the live database
or the network.

The invariant worth defending is the one that makes the forward record worth
having: **an order is written before its fill price exists.** A book that
decides and fills in one step can drift into hindsight, and no one reading the
table afterwards can tell. Everything else here is the registered rule set:
exit on the published state, exit what the system stops covering, respect
capacity, and never fill a locked bar.
"""

import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "research", "harness"))

import importlib.util as _ilu  # noqa: E402

_spec = _ilu.spec_from_file_location(
    "model_portfolio",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "scripts", "model_portfolio.py"))
MP = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(MP)


class _Res:
    def __init__(self, rows):
        self.rows = rows


def _sqlite(db):
    def run(sql, args=None):
        con = sqlite3.connect(db)
        try:
            cur = con.execute(sql, args or [])
            rows = cur.fetchall() if cur.description else []
            con.commit()
            return _Res(rows)
        finally:
            con.close()
    return run


PRICES = {}          # (ticker, date) -> (open, close)
TRADED = {}          # date -> did the exchange trade (None = cannot tell)
NOW = ["2026-09-26 02:00"]   # the book's clock, UTC

from datetime import datetime, timezone  # noqa: E402


def _setup(snapshots=(), flips=()):
    """snapshots: (date, ticker, signal); flips: (date, ticker)"""
    db = os.path.join(tempfile.mkdtemp(), "mp.db")
    MP.execute = _sqlite(db)
    MP.open_and_close = lambda t, d: PRICES.get((t, d), (float("nan"), float("nan")))
    MP.market_traded = lambda m, d: TRADED.get(d)
    MP._now_utc = lambda: datetime.strptime(NOW[0], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    MP.execute("CREATE TABLE daily_snapshots (date TEXT, ticker TEXT, market TEXT, signal TEXT)")
    MP.execute("CREATE TABLE inflection_events (date TEXT, ticker TEXT, market TEXT, to_signal TEXT, "
               "collected_at TEXT)")
    for d, t, s in snapshots:
        MP.execute("INSERT INTO daily_snapshots VALUES (?,?,?,?)", [d, t, "US", s])
    for d, t in flips:
        MP.execute("INSERT INTO inflection_events (date, ticker, market, to_signal) VALUES (?,?,?,?)",
                   [d, t, "US", "BUY"])
    # point the alert store at the same file: the heartbeat path is part of what
    # is under test, and it must not reach the network from a test
    import lib.alerts as A
    A.execute = _sqlite(db)
    A.notify = lambda *a, **k: None
    MP.ensure_tables()
    return db


def _orders():
    return MP.execute("SELECT ticker, side, decided_date, effective_date, status, fill_px "
                      "FROM mp_orders ORDER BY id").rows


LONG, FLAT = "BUY (in position)", "SELL (no position)"


def test_order_is_written_before_its_fill_price_exists():
    """The no-hindsight invariant, stated as a test.

    On the day a flip is published the book may only record intent: the
    registered fill is the next session's open, which has not happened. If this
    ever fills same-session, the forward record stops being a forward record.
    """
    PRICES.clear()
    _setup(snapshots=[("2026-09-25", "AAA", LONG)], flips=[("2026-09-25", "AAA")])
    MP.run("US")
    rows = _orders()
    assert len(rows) == 1, f"expected one order, got {rows}"
    tk, side, decided, eff, status, px = rows[0]
    assert (side, decided, status) == ("BUY", "2026-09-25", "pending"), rows[0]
    assert eff is None, "an order decided today cannot yet name a session to fill in"
    assert px is None, "no fill price may exist on the decision day"
    assert not MP.execute("SELECT 1 FROM mp_positions").rows, "nothing may be held yet"
    print("  ok    a decision day writes intent only: no effective date, no fill, no position")


def test_fills_at_the_next_session_open():
    PRICES.clear()
    PRICES[("AAA", "2026-09-28")] = (100.0, 110.0)
    _setup(snapshots=[("2026-09-25", "AAA", LONG), ("2026-09-28", "AAA", LONG)],
           flips=[("2026-09-25", "AAA")])
    MP.run("US")          # decides on the 25th
    MP.run("US")          # the 28th is now the latest session: arm + fill
    tk, side, decided, eff, status, px = _orders()[0]
    assert status == "filled" and eff == "2026-09-28", _orders()[0]
    assert abs(px - 100.0 * (1 + MP.EC.HALF_SPREAD["US"])) < 1e-6, f"fill {px} is not the open + slippage"
    pos = MP.execute("SELECT ticker, entry_date FROM mp_positions").rows
    assert pos == [("AAA", "2026-09-28")], pos
    print("  ok    fills at the next session's open, paying slippage")


def test_exit_follows_the_published_state_not_a_flip_event():
    """v1's defect: only 131 of 372 US entries ever got an opposite flip event.

    81 of the rest were sitting in a published SELL state the whole time,
    because a transition is only recorded when the collector sees two
    consecutive sessions. The state is the truth; the event is a notification.
    """
    PRICES.clear()
    PRICES[("AAA", "2026-09-28")] = (100.0, 110.0)
    PRICES[("AAA", "2026-09-29")] = (108.0, 108.0)
    _setup(snapshots=[("2026-09-25", "AAA", LONG), ("2026-09-28", "AAA", LONG),
                      ("2026-09-29", "AAA", FLAT)],          # state flips, NO event row
           flips=[("2026-09-25", "AAA")])
    MP.run("US"); MP.run("US")
    assert MP.execute("SELECT 1 FROM mp_positions").rows, "should be holding after the fill"
    MP.run("US")          # the 29th: state is no longer long
    sells = [r for r in _orders() if r[1] == "SELL"]
    assert sells and sells[0][2] == "2026-09-29", f"expected a SELL decided on the 29th, got {_orders()}"
    print("  ok    exits on the published state, with no flip event anywhere")


def test_exit_when_the_system_stops_covering_the_name():
    """81 US names left the tracked universe mid-position, median 49 days in.

    A signal that is no longer published cannot be held on.
    """
    PRICES.clear()
    PRICES[("AAA", "2026-09-28")] = (100.0, 110.0)
    snaps = [("2026-09-25", "AAA", LONG), ("2026-09-28", "AAA", LONG)]
    # AAA disappears; five later sessions exist, carried by another name
    for d in ("2026-09-29", "2026-09-30", "2026-10-01", "2026-10-02", "2026-10-05"):
        snaps.append((d, "BBB", FLAT))
    _setup(snapshots=snaps, flips=[("2026-09-25", "AAA")])
    MP.run("US"); MP.run("US")
    MP.run("US")
    sells = [r for r in _orders() if r[1] == "SELL"]
    assert sells, f"a name uncovered for {MP.COVERAGE_GAP} sessions must be exited: {_orders()}"
    assert "coverage gap" in MP.execute(
        "SELECT reason FROM mp_orders WHERE side='SELL'").rows[0][0]
    print("  ok    exits a name the system stopped covering")


def test_capacity_binds_and_the_tiebreak_is_reproducible():
    PRICES.clear()
    names = [f"T{i:03d}" for i in range(MP.N_SLOTS + 15)]
    snaps = [("2026-09-25", t, LONG) for t in names]
    _setup(snapshots=snaps, flips=[("2026-09-25", t) for t in names])
    MP.run("US")
    first = [r[0] for r in _orders()]
    assert len(first) == MP.N_SLOTS, f"took {len(first)}, capacity is {MP.N_SLOTS}"

    PRICES.clear()
    _setup(snapshots=snaps, flips=[("2026-09-25", t) for t in names])
    MP.run("US")
    second = [r[0] for r in _orders()]
    assert first == second, "the seeded tiebreak must be reproducible run to run"
    print(f"  ok    capacity {MP.N_SLOTS} binds, and the random tiebreak repeats exactly")


def test_a_locked_bar_is_not_a_fill():
    PRICES.clear()
    PRICES[("AAA", "2026-09-28")] = (float("nan"), 110.0)   # limit-locked open
    _setup(snapshots=[("2026-09-25", "AAA", LONG), ("2026-09-28", "AAA", LONG)],
           flips=[("2026-09-25", "AAA")])
    MP.run("US"); MP.run("US")
    status = _orders()[0][4]
    assert status == "expired", f"a locked bar must expire the order, got {status}"
    assert not MP.execute("SELECT 1 FROM mp_positions").rows, "nothing may be held"
    print("  ok    an unfillable open expires the order instead of inventing a price")


def _add(snapshots=(), flips=()):
    for d, t, sig in snapshots:
        MP.execute("INSERT INTO daily_snapshots VALUES (?,?,?,?)", [d, t, "US", sig])
    for d, t in flips:
        MP.execute("INSERT INTO inflection_events (date, ticker, market, to_signal) VALUES (?,?,?,?)",
                   [d, t, "US", "BUY"])


NAMES = [f"N{i}" for i in range(10)]
HISTORY = [(d, t, FLAT) for d in ("2026-09-22", "2026-09-23", "2026-09-24") for t in NAMES]


def _cursor():
    r = MP.execute("SELECT last_decided_date FROM mp_cursor WHERE market='US'").rows
    return r[0][0] if r else None


def test_a_partial_session_waits_for_the_rest():
    """Since the collector writes a session in more than one pass, the book can
    run between them. Deciding then would advance the cursor past the session,
    and the flips written in the second pass would never be acted on."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-26 02:00"                  # 10:00 HKT; US 09-28 open is 59h away
    _setup(snapshots=HISTORY + [("2026-09-25", t, LONG) for t in NAMES[:3]],
           flips=[("2026-09-25", "N0")])
    MP.run("US")
    assert _orders() == [], f"a 3-of-10 session must not be decided yet: {_orders()}"
    assert _cursor() == "2026-09-24", f"the cursor must stay before it: {_cursor()}"
    _add(snapshots=[("2026-09-25", t, LONG) for t in NAMES[3:]], flips=[("2026-09-25", "N7")])
    MP.run("US")                                 # the second pass has landed
    assert sorted(r[0] for r in _orders()) == ["N0", "N7"], _orders()
    assert all(r[2] == "2026-09-25" for r in _orders()) and _cursor() == "2026-09-25"
    print("  ok    a partial session waits; once complete, every flip in it is decided")


def test_waiting_ends_before_the_next_open():
    """The order must exist before its fill price does: a session still partial
    close to the next open is decided on what is published."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-28 12:00"                  # 1.5h before the US 09-28 open
    _setup(snapshots=HISTORY + [("2026-09-25", t, LONG) for t in NAMES[:3]],
           flips=[("2026-09-25", "N0")])
    MP.run("US")
    assert [r[0] for r in _orders()] == ["N0"] and _cursor() == "2026-09-25", _orders()
    print("  ok    near the next open, a still-partial session is decided on what is there")


def _open_alerts(code):
    return [r for r in MP.execute("SELECT source, code, market FROM alerts WHERE resolved_at IS NULL").rows
            if r[1] == code]


def test_a_late_session_misses_its_buys_and_pages():
    """Rule (b), 2026-11-04. A session that reaches the book after the open its BUYs would
    fill at could not have been traded in time: its flips are written as 'missed' — never
    armed, never filled, no slot taken — and it pages. The next on-time session clears
    the page. (TW 2026-11-02 reached the book 14.4 h after the 11-03 open.)"""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-28 15:00"                  # the 09-28 open (fill of 09-25) was 1.5h ago
    _setup(snapshots=HISTORY + [("2026-09-25", t, LONG) for t in NAMES], flips=[("2026-09-25", "N0")])
    MP.run("US")
    assert [(r[0], r[2], r[3], r[4]) for r in _orders()] == [("N0", "2026-09-25", None, "missed")], _orders()
    assert len(_open_alerts("LATE_DECISION")) == 1, "a late session must page"
    PRICES[("N0", "2026-09-28")] = (100.0, 101.0)
    _add(snapshots=[("2026-09-28", t, LONG) for t in NAMES], flips=[("2026-09-28", "N1")])
    NOW[0] = "2026-09-29 02:00"                  # 09-28 decided 11.5h before the 09-29 open
    MP.run("US")
    st = {r[0]: r[4] for r in _orders()}
    assert st == {"N0": "missed", "N1": "pending"}, f"a missed BUY is never filled later: {_orders()}"
    assert MP.execute("SELECT COUNT(*) FROM mp_positions").rows[0][0] == 0
    assert _open_alerts("LATE_DECISION") == [], "an on-time decision clears the page"
    print("  ok    a late session's BUYs are recorded as missed (never filled); the page clears on time")


def test_a_late_session_sells_at_the_next_open_still_ahead():
    """Rule (b): the exit of a late session is kept, but it cannot use the open that has
    already happened — it fills at the next open still ahead."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-28 15:00"                  # 09-25 is stored after the 09-28 open
    _setup(snapshots=HISTORY + [("2026-09-25", t, FLAT) for t in NAMES])
    MP.execute("INSERT INTO mp_positions (market,ticker,shares,entry_px,entry_date,notional_local,"
               "last_seen_date,engine_version) VALUES ('US','N3',10,100,'2026-09-22',1000,'2026-09-22','v2')")
    MP.run("US")
    sells = [(r[0], r[1], r[2], r[3], r[4]) for r in _orders()]
    assert sells == [("N3", "SELL", "2026-09-25", "2026-09-29", "pending")], sells
    PRICES[("N3", "2026-09-28")] = (90.0, 91.0); PRICES[("N3", "2026-09-29")] = (95.0, 96.0)
    _add(snapshots=[("2026-09-28", t, FLAT) for t in NAMES])
    NOW[0] = "2026-09-29 02:00"
    MP.run("US")                                 # 09-28 stored: the SELL must not use its open
    assert [r[4] for r in _orders()] == ["pending"], _orders()
    _add(snapshots=[("2026-09-29", t, FLAT) for t in NAMES])
    NOW[0] = "2026-09-30 02:00"
    MP.run("US")
    r = _orders()[0]
    assert r[4] == "filled" and r[3] == "2026-09-29" and abs(r[5] - 95.0) < 1.0, r
    print("  ok    a late session's SELL fills at the next open still ahead, not the one already past")


def test_hourly_runs_wait_for_late_names_until_near_the_open():
    """With the book running every hour, a partial US session waits through the
    morning (the 05:23 UTC collect is still to land) and is decided only inside
    WAIT_BEFORE_OPEN_H of the open."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-28 09:20"                  # 4.2h before the 13:30 UTC open
    _setup(snapshots=HISTORY + [("2026-09-25", t, LONG) for t in NAMES[:3]], flips=[("2026-09-25", "N0")])
    MP.run("US")
    assert _orders() == [], "4 h before the open a partial session still waits"
    NOW[0] = "2026-09-28 11:20"                  # 2.2h before the open
    MP.run("US")
    assert [r[0] for r in _orders()] == ["N0"] and _open_alerts("LATE_DECISION") == [], _orders()
    print(f"  ok    a partial session waits until {MP.WAIT_BEFORE_OPEN_H} h before the open, then is decided in time")


def test_one_writer_per_market():
    """The cloud (after each collect) and the Mac (hourly backup) both run the
    book. A run that finds the market's lock held skips; an expired lock is taken
    over; a finished run releases it."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-26 02:00"
    _setup(snapshots=HISTORY + [("2026-09-25", t, LONG) for t in NAMES], flips=[("2026-09-25", "N0")])
    MP.execute("INSERT INTO mp_lock (market, holder, expires_at) VALUES ('US', 'other-run', '2026-09-26 02:10:00')")
    MP.run("US")
    assert _orders() == [], "a held lock must make this run skip"
    MP.execute("UPDATE mp_lock SET expires_at='2026-09-26 01:59:00' WHERE market='US'")   # the other run died
    MP.run("US")
    assert [r[0] for r in _orders()] == ["N0"], _orders()
    assert MP.execute("SELECT COUNT(*) FROM mp_lock").rows[0][0] == 0, "a finished run releases its lock"
    print("  ok    one writer per market: a held lock skips, an expired one is taken, a finished run releases")


def test_normal_shortfall_is_not_waited_on():
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-26 02:00"
    _setup(snapshots=HISTORY + [("2026-09-25", t, LONG) for t in NAMES[:8]],   # 2 short
           flips=[("2026-09-25", "N0")])
    MP.run("US")
    assert [r[0] for r in _orders()] == ["N0"], "one or two failed tickers are not a partial session"
    print(f"  ok    a session {MP.COMPLETE_SLACK} rows short of normal is decided at once")


def test_fill_session_comes_from_the_calendar_not_the_store():
    """Friday's flip fills at Monday's open even if Monday is missing from the
    store (a collection outage); it used to slide to Tuesday."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-26 02:00"
    PRICES[("AAA", "2026-09-28")] = (100.0, 101.0)
    PRICES[("AAA", "2026-09-29")] = (120.0, 121.0)
    _setup(snapshots=[("2026-09-25", "AAA", LONG)], flips=[("2026-09-25", "AAA")])
    MP.run("US")
    _add(snapshots=[("2026-09-29", "AAA", LONG)])          # Monday never stored
    TRADED["2026-09-28"] = True
    NOW[0] = "2026-09-30 02:00"
    MP.run("US")
    tk, side, decided, eff, status, px = _orders()[0]
    assert eff == "2026-09-28" and status == "filled", _orders()[0]
    assert abs(px - 100.0 * (1 + MP.EC.HALF_SPREAD["US"])) < 1e-6, px
    print("  ok    the fill session is the exchange's next session, stored or not")


def test_a_holiday_the_calendar_misses_is_skipped():
    """exchange_calendars lacks some holidays (KR 2026-05-25, 06-03, 07-17).
    A calendar session the market did not trade is not a fill session; one
    that cannot be checked yet is not guessed."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-26 02:00"
    PRICES[("AAA", "2026-09-29")] = (120.0, 121.0)
    _setup(snapshots=[("2026-09-25", "AAA", LONG)], flips=[("2026-09-25", "AAA")])
    MP.run("US")
    _add(snapshots=[("2026-09-29", "AAA", LONG)])
    NOW[0] = "2026-09-30 02:00"
    MP.run("US")                                  # 09-28 cannot be checked (None)
    assert _orders()[0][3] is None, f"not armed on a guess: {_orders()[0]}"
    TRADED["2026-09-28"] = False                  # it was a holiday after all
    MP.run("US")
    assert _orders()[0][3] == "2026-09-29" and _orders()[0][4] == "filled", _orders()[0]
    print("  ok    a holiday the calendar misses is skipped; an unknown day is not guessed")


def test_a_back_dated_flip_is_recorded_as_missed():
    """KR/TW from 2026-11-02: fill_gaps stores a late session WITHOUT flips, the book
    decides it with nothing to buy and moves on, and the next collector run writes that
    session's flips back-dated. decide() never looks behind its cursor, so those flips
    were neither ordered nor counted. They are missed BUYs under rule (b) and must be
    recorded as such — once. A flip written before its next open that was simply not
    ordered (capacity, already held) is not one of them."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-26 02:00"
    _setup(snapshots=HISTORY + [("2026-09-25", t, LONG) for t in NAMES])   # stored with no flips
    MP.run("US")
    assert _orders() == [] and _cursor() == "2026-09-25", _orders()
    ins = ("INSERT INTO inflection_events (date, ticker, market, to_signal, collected_at) "
           "VALUES (?,?,?,?,?)")
    MP.execute(ins, ["2026-09-25", "N3", "US", "BUY", "2026-09-29 20:00:00"])   # after the 09-28 open
    MP.execute(ins, ["2026-09-25", "N4", "US", "BUY", "2026-09-26 01:00:00"])   # before it: not late
    _add(snapshots=[("2026-09-28", t, LONG) for t in NAMES])
    NOW[0] = "2026-09-29 21:00"
    MP.run("US")
    rows = [(r[0], r[1], r[2], r[3], r[4]) for r in _orders()]
    assert rows == [("N3", "BUY", "2026-09-25", None, "missed")], rows
    assert MP.execute("SELECT COUNT(*) FROM mp_positions").rows[0][0] == 0, "a missed BUY takes no slot"
    MP.run("US")
    assert len(_orders()) == 1, f"recorded once, not on every run: {_orders()}"
    print("  ok    a flip back-dated behind the cursor is recorded as missed, once; an on-time one is not")


def test_a_repainted_flip_is_not_recorded():
    """A back-dated flip on a day whose STORED state was not long is the collector
    re-reading the past with newer data, not a signal anyone was shown. It must not
    enter the record as a missed BUY (US had 48 such candidates on 2026-12-06)."""
    PRICES.clear(); TRADED.clear()
    NOW[0] = "2026-09-26 02:00"
    _setup(snapshots=HISTORY + [("2026-09-25", t, FLAT) for t in NAMES])   # published: flat
    MP.run("US")
    MP.execute("INSERT INTO inflection_events (date, ticker, market, to_signal, collected_at) "
               "VALUES (?,?,?,?,?)", ["2026-09-25", "N3", "US", "BUY", "2026-09-29 20:00:00"])
    _add(snapshots=[("2026-09-28", t, LONG) for t in NAMES])
    NOW[0] = "2026-09-29 21:00"
    MP.run("US")
    assert all(r[2] != "2026-09-25" for r in _orders()), f"a repaint is not a missed BUY: {_orders()}"
    print("  ok    a back-dated flip the stored state never showed (a repaint) is not recorded")


def main():
    tests = [test_order_is_written_before_its_fill_price_exists,
             test_fills_at_the_next_session_open,
             test_exit_follows_the_published_state_not_a_flip_event,
             test_exit_when_the_system_stops_covering_the_name,
             test_capacity_binds_and_the_tiebreak_is_reproducible,
             test_a_locked_bar_is_not_a_fill,
             test_a_partial_session_waits_for_the_rest,
             test_waiting_ends_before_the_next_open,
             test_a_late_session_misses_its_buys_and_pages,
             test_a_late_session_sells_at_the_next_open_still_ahead,
             test_hourly_runs_wait_for_late_names_until_near_the_open,
             test_one_writer_per_market,
             test_normal_shortfall_is_not_waited_on,
             test_fill_session_comes_from_the_calendar_not_the_store,
             test_a_holiday_the_calendar_misses_is_skipped,
             test_a_back_dated_flip_is_recorded_as_missed,
             test_a_repainted_flip_is_not_recorded]
    print("model portfolio:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} MODEL-PORTFOLIO TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
