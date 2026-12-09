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


def _put(c, t, vals, date="2026-11-30"):
    for f, p, v in vals:
        c.execute(BS.UPSERT, BS.row(t, "US", f, p, date, v, "t", "t"))


def test_valuation_december_year_is_calendar_year():
    c, q = db()
    _put(c, "VLO UN Equity", [
        ("BEST_EPS", "0FY", 10), ("BEST_EPS", "1FY", 12), ("BEST_EPS", "2FY", 15),
        ("BEST_PE_RATIO", "1FY", 20), ("BEST_PE_RATIO", "2FY", 16), ("BEST_PE_RATIO", "BF", 18),
        ("BEST_PX_BPS_RATIO", "1FY", 3), ("BEST_PX_BPS_RATIO", "2FY", 2.7), ("BEST_PX_BPS_RATIO", "BF", 2.9),
        ("BEST_PERIOD_END_DATE", "1FY", "2026-12-31")])
    c.execute(BS.UPSERT, BS.row("VLO UN Equity", "US", "BEST_PE_RATIO", "BF", "2026-10-31", 30, "t", "t"))
    v = BS.valuation(q, "VLO")
    assert v["asof"] == "2026-11-30" and v["fy_end_month"] == 12 and not v["calendarized"]
    r = {x["period"]: x for x in v["rows"]}
    assert list(r) == ["CY2026", "CY2027", "NTM"]
    assert r["CY2026"]["pe"] == 20 and r["CY2026"]["pb"] == 3 and r["CY2027"]["pe"] == 16
    assert abs(r["CY2026"]["growth"] - 0.2) < 1e-9 and abs(r["CY2027"]["growth"] - 0.25) < 1e-9
    # 12m forward: Dec-26..Nov-27 = 1/12 FY26 + 11/12 FY27 vs Dec-25..Nov-26 = 1/12 FY25 + 11/12 FY26
    ntm, ltm = (12 + 11 * 15) / 12, (10 + 11 * 12) / 12
    assert r["NTM"]["pe"] == 18 and abs(r["NTM"]["growth"] - (ntm / ltm - 1)) < 1e-9
    assert r["NTM"]["method"] == "bf"         # no ≈ on the page for December year-ends
    _put(c, "VLO UN Equity", [("BEST_EPS", "0FY", -1)])
    assert {x["period"]: x for x in BS.valuation(q, "VLO")["rows"]}["CY2026"]["growth"] is None  # loss base
    assert BS.valuation(q, "ZZZ") is None


def test_valuation_august_year_calendarised():
    c, q = db()
    _put(c, "MU UW Equity", [
        ("BEST_EPS", "-1FY", 30), ("BEST_EPS", "0FY", 60), ("BEST_EPS", "1FY", 120), ("BEST_EPS", "2FY", 150),
        ("BEST_PE_RATIO", "1FY", 4), ("BEST_PE_RATIO", "2FY", 3.2), ("BEST_PE_RATIO", "BF", 3.8),
        ("BEST_PX_BPS_RATIO", "0FY", 4), ("BEST_PX_BPS_RATIO", "1FY", 2.4), ("BEST_PX_BPS_RATIO", "2FY", 1.6),
        ("BEST_PERIOD_END_DATE", "0FY", "2026-08-31"), ("BEST_PERIOD_END_DATE", "1FY", "2027-08-31")])
    v = BS.valuation(q, "MU")
    assert v["fy_end_month"] == 8 and v["calendarized"]
    r = {x["period"]: x for x in v["rows"]}
    px = 4 * 120
    cy26, cy25, cy27 = (8 * 60 + 4 * 120) / 12, (8 * 30 + 4 * 60) / 12, (8 * 120 + 4 * 150) / 12
    assert abs(r["CY2026"]["eps"] - cy26) < 1e-9 and abs(r["CY2026"]["growth"] - (cy26 / cy25 - 1)) < 1e-9
    assert abs(r["CY2026"]["pe"] - px / cy26) < 1e-9 and abs(r["CY2027"]["pe"] - px / cy27) < 1e-9
    assert r["CY2026"]["mix"] == {"FY2026": 8, "FY2027": 4}
    b26 = (px / 4) * 8 / 12 + (px / 2.4) * 4 / 12        # Dec-26 is 4 months after the Aug-26 year-end
    assert abs(r["CY2026"]["pb"] - px / b26) < 1e-9
    # without the -1FY year the CY2026 growth is unknown, not guessed
    c.execute("DELETE FROM bbg_values WHERE period='-1FY'")
    assert {x["period"]: x for x in BS.valuation(q, "MU")["rows"]}["CY2026"]["growth"] is None


def test_valuation_quarters_shape_fy_totals():
    c, q = db()
    vals = [("BEST_EPS", "-1FY", 30), ("BEST_EPS", "0FY", 60), ("BEST_EPS", "1FY", 120), ("BEST_EPS", "2FY", 150),
            ("BEST_PE_RATIO", "1FY", 4), ("BEST_PERIOD_END_DATE", "0FY", "2026-08-31"),
            ("BEST_PERIOD_END_DATE", "1FQ", "2026-11-30")]
    # quarters end Feb/May/Aug/Nov; 1FQ = Nov-26 (first quarter of FY Aug-27)
    # FY Aug-25 = j -7..-4, FY Aug-26 = j -3..0 (pre-report consensus sums to 50, actual FY = 60), FY Aug-27 = j 1..4
    qs = {-7: 5, -6: 5, -5: 5, -4: 5, -3: 5, -2: 10, -1: 15, 0: 20, 1: 40, 2: 30, 3: 30, 4: 20}
    vals += [("BEST_EPS", f"{j}FQ", e) for j, e in qs.items()]
    _put(c, "MU UW Equity", vals)
    r = {x["period"]: x for x in BS.valuation(q, "MU")["rows"]}
    cy26 = 60 * 45 / 50 + 120 * 40 / 120          # FY26 actual x share of Feb/May/Aug + FY27 x share of Nov
    cy25 = 30 * 15 / 20 + 60 * 5 / 50
    assert abs(r["CY2026"]["eps"] - cy26) < 1e-9 and abs(r["CY2026"]["eps_prev"] - cy25) < 1e-9
    assert r["CY2026"]["method"] == "quarters"
    assert r["CY2027"]["method"] == "blend/quarters"     # FY Aug-28 has no quarters -> month share, shown as ≈
    c.execute("DELETE FROM bbg_values WHERE period='-7FQ'")
    r = {x["period"]: x for x in BS.valuation(q, "MU")["rows"]}
    assert r["CY2026"]["method"] == "quarters/blend"


def test_fy_end_label_in_first_days_belongs_to_previous_month():
    assert BS._fy_end("2027-01-02") == (2026, 12) and BS._fy_end("2026-08-31") == (2026, 8)
    assert BS.cy_first("2027-02-28") == 2026 and BS.cy_first("2027-04-30") == 2027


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
