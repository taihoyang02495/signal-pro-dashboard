"""lib/bbg_store.py + scripts/bbg_values_load.py against in-memory SQLite."""
import csv
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from lib import bbg_store as BS  # noqa: E402
from lib import signaldb_api as sa  # noqa: E402
import bbg_values_load as L  # noqa: E402


def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    for s in BS.DDL:
        c.execute(s)

    def q(sql, args=None):
        return [dict(r) for r in c.execute(sql, args or [])]
    return c, q


def test_row_and_yahoo():
    r = BS.row("005930 KS", "KR", "BEST_EPS", "1FY", "2026-11-30", "5,000", "x", "t")
    assert r[0] == "005930 KS Equity" and r[1] == "005930.KS" and r[7] is None and r[8] == "5,000"
    r = BS.row("BRK/B UN Equity", "US", "BEST_PE_RATIO", "", "2026-11-30 00:00:00", "21.5", "x", "t")
    assert r[1] == "BRK-B" and r[5] == "2026-11-30" and r[7] == 21.5
    assert BS.row("2330 TT", "TW", "F", "", "2026-11-30", "nan", "x", "t")[7] is None


def test_panel_bf_and_since():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "US_M.csv")
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ticker", "date", "field", "value"])
        w.writerow(["MU UW Equity", "2021-10-31", "BEST_PE_RATIO", "9"])
        w.writerow(["MU UW Equity", "2026-11-30", "BEST_PE_RATIO", "12"])
        w.writerow(["MU UW Equity", "2026-11-30", "PX_LAST", "100"])
    rows = list(L.panel_rows(p, "US", "2021-11", "t"))
    assert [(r[3], r[4], r[7]) for r in rows] == [("BEST_PE_RATIO", "BF", 12.0), ("PX_LAST", "", 100.0)]


def test_valuation_csv_labels_to_month_end_and_off_date_skipped():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "v.csv")
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["market", "bbg", "yahoo", "field", "period", "asof", "value"])
        w.writerow(["US", "MU UW Equity", "MU", "BEST_PE_RATIO", "1FY", "2026-11-30", "4"])
        w.writerow(["US", "MU UW Equity", "MU", "BEST_EPS", "0FY", "2026-11-30", "73"])
        w.writerow(["US", "MU UW Equity", "MU", "BEST_EPS", "0FY", "2026-12-09", "73"])
        w.writerow(["US", "MU UW Equity", "MU", "BEST_PERIOD_END_DATE", "1FY", "2026-12-09", "2027-08-31"])
    rows = list(L.valuation_rows(p, "t"))
    assert [(r[3], r[5]) for r in rows] == [("BEST_PE_RATIO", "2026-11-30"), ("BEST_EPS", "2026-11-30"),
                                            ("BEST_PERIOD_END_DATE", "2026-11-30")]
    c, q = db()
    for r in rows:
        c.execute(BS.UPSERT, r)
    v = BS.valuation(q, "MU")
    assert v["asof"] == "2026-11-30" and v["labels"] == {"1FY": "2027-08-31"}


def test_valuation_block_growth_and_labels():
    c, q = db()
    vals = [("BEST_EPS", "0FY", 10), ("BEST_EPS", "1FY", 12), ("BEST_EPS", "2FY", 15),
            ("BEST_PE_RATIO", "1FY", 20), ("BEST_PE_RATIO", "2FY", 16), ("BEST_PE_RATIO", "BF", 18),
            ("BEST_PX_BPS_RATIO", "1FY", 3), ("BEST_PX_BPS_RATIO", "2FY", 2.7), ("BEST_PX_BPS_RATIO", "BF", 2.9),
            ("BEST_PERIOD_END_DATE", "1FY", "2026-12-31")]
    for f, p, v in vals:
        c.execute(BS.UPSERT, BS.row("MU UW Equity", "US", f, p, "2026-11-30", v, "t", "t"))
    c.execute(BS.UPSERT, BS.row("MU UW Equity", "US", "BEST_PE_RATIO", "BF", "2026-10-31", 30, "t", "t"))
    v = BS.valuation(q, "MU")
    assert v["asof"] == "2026-11-30" and v["labels"] == {"1FY": "2026-12-31"}
    r = {x["period"]: x for x in v["rows"]}
    assert abs(r["1FY"]["growth"] - 0.2) < 1e-9 and abs(r["2FY"]["growth"] - 0.25) < 1e-9
    assert r["BF"]["pe"] == 18 and r["1FY"]["pb"] == 3
    c.execute(BS.UPSERT, BS.row("MU UW Equity", "US", "BEST_EPS", "0FY", "2026-11-30", -1, "t", "t"))
    assert {x["period"]: x for x in BS.valuation(q, "MU")["rows"]}["1FY"]["growth"] is None  # loss base
    assert BS.valuation(q, "ZZZ") is None


def test_detail_valuation_absent_table_is_none():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row

    def q(sql, args=None):
        return [dict(r) for r in c.execute(sql, args or [])]
    assert sa._valuation(q, "MU") is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
