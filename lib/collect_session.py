"""
Which session a collection run is about, and which data may be written for it.

Three rules, shared by the daily collector (scripts/collect_signals.py) and the
gap filler (scripts/fill_gaps.py) so the two cannot drift apart:

1. The target is the most recent session that has CLOSED. A run during market
   hours used to target the open session and store an intraday price as that
   day's close; now it targets the previous session.

2. The price window is anchored to the target session, not to the clock:
   [session - years, session + 1). That is exactly the window the cloud
   collector used when it ran on the session day (UTC date = session date for
   all three markets' crons), so a session computed later — by the Mac stopgap
   the next morning, by a retry, or by a gap fill weeks after — gets the same
   inputs and therefore the same answer. Before this, a re-run a day later
   shifted the window by a day and re-scored the stored session (the 2026-09-25
   PAST_REWRITE: 248 scores, 8 best strategies and 1 signal changed on 09-23).

3. A ticker is written for the session only if its last complete bar IS the
   session. Yahoo leaves the latest daily Close as NaN for a while after the
   close, and the collector's dropna() then made the previous day the "latest"
   bar — so the run re-wrote yesterday instead of today (observed 3/3 runs at
   21:30 ET, 2026-09-24..26; once more than 16 hours after the close). Such a
   ticker is PENDING: not written, not a failure, retried by the next run.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

EXCHANGE = {"US": "XNYS", "KR": "XKRX", "TW": "XTAI"}

# The engine cutover: v2 became the default at 2026-09-23 09:00 UTC (#38). A
# point-in-time fill must use the engine production ran when the session was
# collected on time, and tag the row with it. US 09-23 closes after that
# (collected 21:07 UTC -> v2); KR and TW 09-23 closed before it (their crons
# fire ~07:30 UTC; the stored rows are v1), so their first v2 session is 09-24.
ENGINE_CUTOVER = {"US": "2026-09-23", "KR": "2026-09-24", "TW": "2026-09-24"}


def _cal(market: str):
    import exchange_calendars as xcals          # lazy: heavy import
    try:
        return xcals.get_calendar(EXCHANGE[market])
    except KeyError:
        raise ValueError(f"unknown market: {market!r}")


def closed_session(market: str, now: datetime | None = None) -> str:
    """The most recent session of `market` whose close is at or before `now`.

    Equals the old resolve_*_trading_day() for every scheduled run (all fire
    after the close); differs only for a run made while the session is open or
    before it opens, where it returns the previous session instead of today.
    """
    import pandas as pd
    cal = _cal(market)
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    local_day = pd.Timestamp(now.tz_convert(cal.tz).date())
    s = cal.date_to_session(local_day, direction="previous")
    if cal.session_close(s) > now:
        s = cal.previous_session(s)
    return s.strftime("%Y-%m-%d")


def sessions_between(market: str, first: str, last: str) -> list[str]:
    """All sessions in [first, last], inclusive, in order."""
    import pandas as pd
    cal = _cal(market)
    idx = cal.sessions_in_range(pd.Timestamp(first), pd.Timestamp(last))
    return [s.strftime("%Y-%m-%d") for s in idx]


def previous_sessions(market: str, session: str, n: int) -> list[str]:
    """The n sessions before `session`, oldest first (excludes `session`).

    `session` may be a holiday: the sessions are those strictly before that
    date. (exchange_calendars' previous_session() raises on a non-session, and
    TW 2026-09-28 — Teacher's Day, a holiday since 2025 — turned a test date
    into one.)"""
    import pandas as pd
    cal = _cal(market)
    out = []
    if n <= 0:
        return out
    s = cal.date_to_session(pd.Timestamp(session) - pd.Timedelta(days=1), direction="previous")
    out.append(s.strftime("%Y-%m-%d"))
    for _ in range(n - 1):
        s = cal.previous_session(s)
        out.append(s.strftime("%Y-%m-%d"))
    return out[::-1]


def next_session_open(market: str, session: str):
    """UTC timestamp of the open of the session after `session`, per the
    exchange calendar. (The calendar can miss a holiday — KR 2026-05-25, 06-03,
    07-17 — in which case this is earlier than the real next open.)"""
    import pandas as pd
    cal = _cal(market)
    return cal.session_open(cal.next_session(pd.Timestamp(session)))


def collect_window(session: str, years: float) -> tuple[str, str]:
    """[start, end) for `session` — end is exclusive, as yfinance's `end` is."""
    d = datetime.strptime(session, "%Y-%m-%d").date()
    start = d - timedelta(days=int(years * 365.25))
    end = d + timedelta(days=1)
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


def last_bar(df) -> str | None:
    """Date of the last complete bar in an OHLCV frame (NaN rows already dropped
    by the downloader), or None for an empty/missing frame."""
    if df is None or len(df) == 0:
        return None
    ts = df.index[-1]
    return (ts.date() if hasattr(ts, "date") else ts).strftime("%Y-%m-%d")


def trim_to_session(df, session: str):
    """Drop any bar after `session` (a partial bar of a later, still-open
    session). With end = session + 1 there should be none; this is the guard."""
    if df is None or len(df) == 0:
        return df
    import pandas as pd
    idx = df.index.tz_localize(None) if getattr(df.index, "tz", None) is not None else df.index
    return df[idx <= pd.Timestamp(session)]


def split_published(frames: dict, tickers: list[str], session: str):
    """Partition `tickers` by whether their downloaded data reaches `session`.

    Returns (ready, pending):
      ready   — last complete bar == session, or no frame at all (the per-ticker
                fallback download in process_ticker gets its chance; its result
                is checked again with is_for_session()).
      pending — a frame exists but ends before `session`: Yahoo has not
                published a complete bar for it yet (or the ticker did not
                trade). Written by a later run, never back-dated.
    """
    ready, pending = [], []
    for t in tickers:
        df = frames.get(t)
        if df is None or len(df) == 0:
            ready.append(t)
            continue
        lb = last_bar(df)
        (ready if lb is not None and lb >= session else pending).append(t)
    return ready, pending


def is_for_session(snapshot: dict | None, session: str) -> bool:
    """True if a computed snapshot is dated the target session — the last line
    of defence against writing another day's row under this run."""
    return bool(snapshot) and snapshot.get("date") == session


def required_engine(session: str, market: str) -> str:
    """The engine production ran when `session` of `market` was collected on
    time (v1 before that market's cutover)."""
    return "v1" if session < ENGINE_CUTOVER[market] else "v2"
