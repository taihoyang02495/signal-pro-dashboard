"""POST /api/portfolio/warning-note: the owner's followed/ignored memo on a review warning."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import sqlite_turso  # noqa: E402
from lib import site_auth  # noqa: E402
from lib import turso_db as T  # noqa: E402

sqlite_turso.attach(T)
site_auth.authed = lambda header: True          # the site lock is tested in test_site_auth.py

from api import portfolio_api as P  # noqa: E402


def setup():
    T.execute("""CREATE TABLE IF NOT EXISTS cmp_warnings (market TEXT NOT NULL, ticker TEXT NOT NULL,
          onset_date TEXT NOT NULL, kind TEXT NOT NULL, state TEXT, close_adj REAL, logged_at TEXT,
          ret63 REAL, worst63 REAL, bench63 REAL, followed TEXT, note TEXT,
          UNIQUE(market, ticker, onset_date, kind))""")
    T.execute("INSERT OR IGNORE INTO cmp_warnings (market, ticker, onset_date, kind) VALUES (?,?,?,?)",
              ["US", "DRAM", "2026-12-08", "below120"])


def test_saves_followed_and_note():
    setup()
    c = P.app.test_client()
    r = c.post("/api/portfolio/warning-note", json={"market": "us", "ticker": "DRAM", "onset_date": "2026-12-08",
                                                    "kind": "below120", "followed": "무시", "note": "실적 전 유지"})
    assert r.status_code == 200, r.get_json()
    row = T.execute("SELECT followed, note FROM cmp_warnings WHERE ticker='DRAM'").rows[0]
    assert list(row) == ["무시", "실적 전 유지"]
    # clearing works
    r = c.post("/api/portfolio/warning-note", json={"market": "US", "ticker": "DRAM", "onset_date": "2026-12-08",
                                                    "kind": "below120", "followed": "", "note": ""})
    assert r.status_code == 200
    assert list(T.execute("SELECT followed, note FROM cmp_warnings WHERE ticker='DRAM'").rows[0]) == [None, None]


def test_rejects_bad_input_and_unknown_warning():
    setup()
    c = P.app.test_client()
    base = {"market": "US", "ticker": "DRAM", "onset_date": "2026-12-08", "kind": "below120"}
    assert c.post("/api/portfolio/warning-note", json={**base, "followed": "sell"}).status_code == 400
    assert c.post("/api/portfolio/warning-note", json={**base, "market": "JP", "followed": ""}).status_code == 400
    assert c.post("/api/portfolio/warning-note", json={**base, "ticker": "", "followed": ""}).status_code == 400
    assert c.post("/api/portfolio/warning-note", json={**base, "ticker": "ZZZ", "followed": "따름"}).status_code == 404


if __name__ == "__main__":
    test_saves_followed_and_note()
    test_rejects_bad_input_and_unknown_warning()
    print("ok")
