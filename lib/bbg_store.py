"""Bloomberg month-end values in Turso: one long table, one home.

Before (2026-12): the monthly Bloomberg panel lived only as CSVs on TY's Mac
(INVESTMENTS/signal-pro/bbg-hist/panel), copied into research/data/fs (gitignored),
pickled into FS_CACHE, and reached the site only as z-scores inside checklist JSON.
Raw PE/PB/EPS were in none of the site's tables.

Now: `bbg_values` holds every Bloomberg month-end (and fiscal-quarter) value the
project pulls, keyed (bbg ticker, field, period, date). `period` is the
BEST_FPERIOD_OVERRIDE used ('' for none, 'BF' blended forward 12m, '0FY' latest
reported year, '1FY', '2FY'). Text values (fiscal-year labels, dates) go to
value_text. Cadence stays monthly (TY 2026-12-09): one batch per month-end, pulled
at the first weekend Citrix session after it.

Readers: lib/signaldb_api.py (valuation block). Research can read the same rows
(fs_panel still reads the CSVs today; switching it is a separate change).
"""
from __future__ import annotations

DDL = [
    """CREATE TABLE IF NOT EXISTS bbg_values (
        bbg TEXT NOT NULL, yahoo TEXT, market TEXT NOT NULL, field TEXT NOT NULL,
        period TEXT NOT NULL DEFAULT '', date TEXT NOT NULL, freq TEXT NOT NULL DEFAULT 'M',
        value REAL, value_text TEXT, source TEXT, loaded_at TEXT,
        PRIMARY KEY (bbg, field, period, date))""",
    "CREATE INDEX IF NOT EXISTS idx_bbg_values_yahoo ON bbg_values(yahoo, date)",
    "CREATE INDEX IF NOT EXISTS idx_bbg_values_mkt ON bbg_values(market, field, date)",
]

COLS = ["bbg", "yahoo", "market", "field", "period", "date", "freq", "value", "value_text", "source", "loaded_at"]
UPSERT = ("INSERT OR REPLACE INTO bbg_values (" + ",".join(COLS) + ") VALUES (" + ",".join("?" * len(COLS)) + ")")

# fields the valuation block reads (Bloomberg consensus, BEST_FPERIOD_OVERRIDE as period)
PE, PB, EPS = "BEST_PE_RATIO", "BEST_PX_BPS_RATIO", "BEST_EPS"
LABEL_FIELDS = ("BEST_PERIOD_END_DATE",)   # with the 0FY/1FY/2FY override; Bloomberg returns it as of the pull day only


def yahoo_of(bbg: str, market: str) -> str:
    code = str(bbg).split()[0]
    if market == "KR":
        return code + ".KS"
    if market == "TW":
        return code + ".TW"
    return code.replace("/", "-")


def bbg_full(bbg: str) -> str:
    b = str(bbg).strip()
    return b if b.endswith(" Equity") else b + " Equity"


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) != float("inf") else None


def row(bbg, market, field, period, date, value, source, loaded_at, yahoo=None, freq="M"):
    """One upsert parameter list. Non-numeric values go to value_text."""
    n = _num(value)
    txt = None if n is not None or value in (None, "") else str(value)
    b = bbg_full(bbg)
    return [b, yahoo or yahoo_of(b, market), market, field, period or "", str(date)[:10], freq,
            n, txt, source, loaded_at]


def _growth(a, b):
    if a is None or b is None or a <= 0:
        return None                      # growth from a loss or zero base is not meaningful
    return b / a - 1


def valuation(q, yahoo: str) -> dict | None:
    """Latest month-end PE/PB/EPS by period for one Yahoo ticker, with EPS growth."""
    d = q("SELECT MAX(date) AS d FROM bbg_values WHERE yahoo=? AND field IN (?,?,?)", [yahoo, PE, PB, EPS])
    asof = d[0]["d"] if d else None
    if not asof:
        return None
    rs = q("SELECT field, period, value, value_text, source FROM bbg_values WHERE yahoo=? AND date=?", [yahoo, asof])
    v = {(r["field"], r["period"]): r for r in rs}
    num = lambda f, p: (v.get((f, p)) or {}).get("value")  # noqa: E731
    lab = {}
    for p in ("0FY", "1FY", "2FY"):
        for f in LABEL_FIELDS:
            r = v.get((f, p))
            if r and (r.get("value_text") or r.get("value") is not None):
                lab[p] = str(r.get("value_text") or r.get("value"))[:10]
                break
    e0, e1, e2 = num(EPS, "0FY"), num(EPS, "1FY"), num(EPS, "2FY")
    out = {
        "asof": asof, "source": "Bloomberg consensus (BEST_*), month-end", "labels": lab,
        "rows": [
            {"period": "1FY", "pe": num(PE, "1FY"), "pb": num(PB, "1FY"), "eps": e1, "growth": _growth(e0, e1),
             "loss": e1 is not None and e1 <= 0},
            {"period": "2FY", "pe": num(PE, "2FY"), "pb": num(PB, "2FY"), "eps": e2, "growth": _growth(e1, e2),
             "loss": e2 is not None and e2 <= 0},
            {"period": "BF", "pe": num(PE, "BF") if num(PE, "BF") is not None else num(PE, ""),
             "pb": num(PB, "BF") if num(PB, "BF") is not None else num(PB, ""), "eps": None, "growth": None},
        ],
        "eps0": e0,
    }
    if all(r["pe"] is None and r["pb"] is None for r in out["rows"]):
        return None
    return out
