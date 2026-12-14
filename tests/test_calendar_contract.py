"""
Calendar contract for all three markets (KR, TW, US), 2024-01 .. 2027-11.

Why this file exists: from PR #57 to #86 about two-thirds of the fixes were the
same class of bug -- a holiday, a late session, a half day or a late cron fire
that one market's code did not expect (TW Teacher's Day #64, TW 10-12 #72,
daily_bars dating #66, late sessions #76, late GitHub crons #78/#81 ...). Each
was fixed for the case that broke. This test walks EVERY session of every
market instead, so the next calendar surprise fails CI before it reaches the
book.

Four contracts:

1. closed_session() names the right session at the moments that have bitten:
   one minute before / after the close, local midnight after the session (the
   late GitHub cron of Nov 2026), and noon local on every non-session weekday
   (holidays) and weekend.
2. previous_sessions() accepts any date, holiday or not, and returns real
   sessions in order.
3. Every session of a market is covered by at least one scheduled collect fire
   (GitHub cron or the Vercel dispatch) on the UTC day of its close, at least
   MARGIN after that close and before the next session opens. Half days and the
   KR CSAT late close are in the walk.
4. KNOWN CALENDAR FACTS learned the hard way are pinned. If the installed
   exchange_calendars disagrees with a fact we verified, the test fails and
   says which one. KNOWN_GAPS lists disagreements we live with (handled
   elsewhere); if one of them disappears after a calendar upgrade, the test
   fails too, so the workaround gets reviewed instead of silently lingering.

Pure computation: no network, no database. Runs in a few seconds.
"""

import json
import os
import re
import sys
from datetime import timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pandas as pd  # noqa: E402

from lib import collect_session as CS  # noqa: E402

FIRST, LAST = "2024-01-02", "2027-11-30"
MARGIN = pd.Timedelta(minutes=5)

# Facts verified in production (date -> True if the exchange traded, False if closed).
KNOWN_FACTS = {
    "KR": {"2026-05-25": False,   # Buddha's Birthday substitute holiday
           "2026-06-03": False,   # local election day
           "2026-07-17": False},  # Constitution Day (KRX closed; see lib/kr_data.is_phantom_session)
    "TW": {"2026-09-28": False,   # Teacher's Day, a holiday since 2025 (PR #64)
           "2026-10-12": True},   # restored session (PR #72)
    "US": {"2025-01-09": False},  # national day of mourning (President Carter)
}

# Disagreements between KNOWN_FACTS and exchange_calendars 4.13.x that the code
# already works around. Remove an entry when the calendar learns the fact.
KNOWN_GAPS = {
    ("KR", "2026-07-17"): "exchange_calendars 4.13 still lists it as a session; "
                          "kr_data.is_phantom_session catches the zero-volume day",
}

# Which workflow / route collects which market.
GH_COLLECT = {"KR": ".github/workflows/collect-kr.yml",
              "TW": ".github/workflows/collect-tw.yml",
              "US": ".github/workflows/collect-us.yml"}
VERCEL_DISPATCH = {"/api/cron/dispatch-asia": ("KR", "TW"),
                   "/api/cron/dispatch-us": ("US",)}
# Vercel Hobby crons fire anywhere in the scheduled hour (docs, 2026-07; seen
# 08:59/10:49 UTC for 08:10/10:40 in Dec 2026). GitHub `schedule` fires have run
# 8-14 h late, so every market needs a Vercel fire that still lands in time at
# the end of that window.
VERCEL_SLACK = pd.Timedelta(minutes=59)


# ── cron parsing (only the forms this repo uses: "M H * * D-D" / lists) ──────

def _expand(field, lo, hi):
    if field == "*":
        return set(range(lo, hi + 1))
    out = set()
    for part in field.split(","):
        if "/" in part:
            base, step = part.split("/")
            start = lo if base == "*" else int(base)
            out |= set(range(start, hi + 1, int(step)))
        elif "-" in part:
            a, b = part.split("-")
            out |= set(range(int(a), int(b) + 1))
        else:
            out.add(int(part))
    return out


def parse_cron(expr):
    """-> list of (hour, minute, set_of_weekdays) with Monday=0 (Python)."""
    minute, hour, dom, mon, dow = expr.split()
    assert dom == "*" and mon == "*", f"unsupported cron {expr!r}"
    cron_dow = _expand(dow, 0, 6)                 # cron: Sunday=0
    py_dow = {(d - 1) % 7 for d in cron_dow}      # python: Monday=0
    return [(h, m, py_dow) for h in sorted(_expand(hour, 0, 23)) for m in sorted(_expand(minute, 0, 59))]


def collect_fires():
    """market -> list of (hour, minute, weekdays, source) in UTC."""
    fires = {m: [] for m in GH_COLLECT}
    for market, path in GH_COLLECT.items():
        with open(os.path.join(ROOT, path)) as f:
            text = f.read()
        for expr in re.findall(r"cron:\s*'([^']+)'", text):
            fires[market] += [(h, m, d, path) for h, m, d in parse_cron(expr)]
    with open(os.path.join(ROOT, "vercel.json")) as f:
        vj = json.load(f)
    for c in vj.get("crons", []):
        for market in VERCEL_DISPATCH.get(c["path"], ()):
            fires[market] += [(h, m, d, "vercel " + c["path"]) for h, m, d in parse_cron(c["schedule"])]
    return fires


# ── contracts ────────────────────────────────────────────────────────────────

def _sessions(market):
    return CS.sessions_between(market, FIRST, LAST)


def test_closed_session_at_the_moments_that_bit():
    n = 0
    for market in ("KR", "TW", "US"):
        cal = CS._cal(market)
        sessions = _sessions(market)
        for i, s in enumerate(sessions[1:], start=1):
            ts = pd.Timestamp(s)
            close = cal.session_close(ts)
            prev = sessions[i - 1]
            got_after = CS.closed_session(market, (close + pd.Timedelta(minutes=1)).to_pydatetime())
            got_before = CS.closed_session(market, (close - pd.Timedelta(minutes=1)).to_pydatetime())
            assert got_after == s, f"{market} {s}: 1 min after close -> {got_after}"
            assert got_before == prev, f"{market} {s}: 1 min before close -> {got_before}, want {prev}"
            # local midnight after the session: the late GitHub cron window (Nov 2026)
            midnight = (ts + pd.Timedelta(days=1)).tz_localize(cal.tz) + pd.Timedelta(minutes=30)
            nxt_open = cal.session_open(cal.next_session(ts))
            if midnight.tz_convert("UTC") < nxt_open:
                got_mid = CS.closed_session(market, midnight.tz_convert("UTC").to_pydatetime())
                assert got_mid == s, f"{market} {s}: 00:30 local next day -> {got_mid}"
            n += 3
        # noon local on every weekday that is not a session -> the last session before it
        days = pd.date_range(FIRST, LAST, freq="D")
        sset = set(sessions)
        for d in days:
            ds = d.strftime("%Y-%m-%d")
            if ds in sset or ds <= sessions[0]:
                continue
            noon = d.tz_localize(cal.tz) + pd.Timedelta(hours=12)
            got = CS.closed_session(market, noon.tz_convert("UTC").to_pydatetime())
            want = max(x for x in sessions if x < ds)
            assert got == want, f"{market} non-session {ds} noon -> {got}, want {want}"
            n += 1
    print(f"  ok    closed_session: {n} checks across KR/TW/US {FIRST}..{LAST}")


def test_previous_sessions_on_any_day():
    n = 0
    for market in ("KR", "TW", "US"):
        sessions = _sessions(market)
        sset = set(sessions)
        for d in pd.date_range("2024-02-01", LAST, freq="D"):
            ds = d.strftime("%Y-%m-%d")
            got = CS.previous_sessions(market, ds, 3)
            want = [x for x in sessions if x < ds][-3:]
            assert got == want, f"{market} previous_sessions({ds}) -> {got}, want {want}"
            assert all(x in sset for x in got)
            n += 1
    print(f"  ok    previous_sessions: {n} dates incl. every holiday and weekend")


def test_every_session_has_a_collect_fire_after_its_close():
    fires = collect_fires()
    worst = {}
    for market in ("KR", "TW", "US"):
        assert fires[market], f"{market}: no collect cron found"
        cal = CS._cal(market)
        for s in _sessions(market)[:-1]:
            ts = pd.Timestamp(s)
            close = cal.session_close(ts)
            nxt_open = cal.session_open(cal.next_session(ts))
            day = close.normalize()
            ok = []
            for h, m, dows, src in fires[market]:
                at = day + pd.Timedelta(hours=h, minutes=m)
                if day.weekday() in dows and close + MARGIN <= at < nxt_open:
                    ok.append((at - close, src))
            assert ok, (f"{market} {s}: no collect fire between close+{MARGIN} "
                        f"({close:%Y-%m-%d %H:%M} UTC) and next open ({nxt_open:%Y-%m-%d %H:%M} UTC)")
            first = min(ok)[0]
            worst[market] = min(worst.get(market, first), first)
    print("  ok    every session has a collect fire after its close; tightest gap: "
          + ", ".join(f"{k} {v}" for k, v in worst.items()))


def test_every_session_has_a_vercel_fire_even_if_late():
    fires = collect_fires()
    worst = {}
    for market in ("KR", "TW", "US"):
        vf = [f for f in fires[market] if f[3].startswith("vercel ")]
        assert vf, f"{market}: no Vercel dispatch (GitHub schedule alone runs hours late)"
        cal = CS._cal(market)
        for s in _sessions(market)[:-1]:
            ts = pd.Timestamp(s)
            close = cal.session_close(ts)
            nxt_open = cal.session_open(cal.next_session(ts))
            slack = []
            for day in (close.normalize(), close.normalize() + pd.Timedelta(days=1)):
                for h, m, dows, src in vf:
                    at = day + pd.Timedelta(hours=h, minutes=m)
                    if day.weekday() in dows and close + MARGIN <= at and at + VERCEL_SLACK < nxt_open:
                        slack.append(nxt_open - (at + VERCEL_SLACK))
            assert slack, (f"{market} {s}: no Vercel fire after close+{MARGIN} that still beats "
                           f"the next open ({nxt_open:%Y-%m-%d %H:%M} UTC) when {VERCEL_SLACK} late")
            worst[market] = min(worst.get(market, max(slack)), max(slack))
    print("  ok    every session has a Vercel fire in time even 59 min late; least room to next open: "
          + ", ".join(f"{k} {v}" for k, v in worst.items()))


def test_known_calendar_facts():
    surprises, gaps_seen = [], set()
    for market, facts in KNOWN_FACTS.items():
        cal = CS._cal(market)
        for ds, traded in facts.items():
            is_s = bool(cal.is_session(pd.Timestamp(ds)))
            if is_s == traded:
                continue
            if (market, ds) in KNOWN_GAPS:
                gaps_seen.add((market, ds))
                continue
            surprises.append(f"{market} {ds}: calendar says {'session' if is_s else 'closed'}, "
                             f"verified {'session' if traded else 'closed'}")
    assert not surprises, "calendar disagrees with verified facts:\n  " + "\n  ".join(surprises)
    healed = set(KNOWN_GAPS) - gaps_seen
    assert not healed, (f"calendar now agrees on {sorted(healed)}: remove them from KNOWN_GAPS "
                        f"and review the workaround")
    print(f"  ok    {sum(map(len, KNOWN_FACTS.values()))} verified calendar facts hold "
          f"({len(gaps_seen)} known gap(s) still open)")


def test_cron_parser():
    assert parse_cron("41 7 * * 1-5") == [(7, 41, {0, 1, 2, 3, 4})]
    assert parse_cron("17 */6 * * *")[1] == (6, 17, set(range(7)))
    print("  ok    cron parser")


def main():
    tests = [test_cron_parser,
             test_known_calendar_facts,
             test_closed_session_at_the_moments_that_bit,
             test_previous_sessions_on_any_day,
             test_every_session_has_a_collect_fire_after_its_close,
             test_every_session_has_a_vercel_fire_even_if_late]
    print("calendar contract:")
    for t in tests:
        t()
    print(f"\nALL {len(tests)} CALENDAR-CONTRACT TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
