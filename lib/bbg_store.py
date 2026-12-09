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


# ---- calendar-year view (TY 2026-12-09: show calendar years, not fiscal years) ----
# Bloomberg consensus comes by fiscal year (BEST_FPERIOD_OVERRIDE -1FY..3FY). KR/TW
# names and most US names end their year in December, so FY = CY. For the rest (US
# ~117 of 496 on 2026-11-30) a calendar year is the month-weighted blend of the two
# fiscal years that overlap it (the usual calendarisation, e.g. Aug-FYE MU:
# CY2026 = 8/12 FY Aug-26 + 4/12 FY Aug-27). Book value is a point in time, so a
# year-end BPS is interpolated linearly between the fiscal year-ends around it.
FY_K = {"-1FY": -1, "0FY": 0, "1FY": 1, "2FY": 2, "3FY": 3}
BPS = "BEST_BPS"
PX = "PX_LAST"


def _mi(y, m):                       # month index
    return y * 12 + (m - 1)


def _fy_end(label):
    """(year, month) of a fiscal year-end label 'YYYY-MM-DD'. 52/53-week years ending
    in the first days of a month (e.g. 2027-01-02) belong to the month before."""
    y, m, d = int(label[:4]), int(label[5:7]), int(label[8:10] or 28)
    if d <= 7:
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return y, m


def fiscal_frame(labels, asof):
    """(fy_end_month, end year of 0FY, labels_known). Without labels: assume December
    and 1FY = the calendar year three months before the as-of date."""
    for p, k in sorted(FY_K.items(), key=lambda x: abs(x[1])):
        if labels.get(p):
            y, m = _fy_end(labels[p])
            return m, y - k, True
    return 12, cy_first(asof) - 1, False


def cy_first(asof):
    """First calendar year shown: the year of (as-of minus 3 months), so a January-March
    as-of still shows the year whose results are not all reported yet."""
    t = _mi(int(asof[:4]), int(asof[5:7])) - 3
    return t // 12


def _fy_of_month(t, m):
    """End year of the fiscal year (ending in month m) that contains month index t."""
    e = t + ((m - 1) - t) % 12
    return e // 12


def flow_window(vals, m, y0, end_t):
    """Value of a flow (EPS) over the 12 months ending at month index end_t, from
    fiscal-year values {k: v} (k relative to 0FY ending in y0). None if a needed year is missing."""
    w = {}
    for t in range(end_t - 11, end_t + 1):
        k = _fy_of_month(t, m) - y0
        w[k] = w.get(k, 0) + 1
    if any(vals.get(k) is None for k in w):
        return None, w
    return sum(vals[k] * n for k, n in w.items()) / 12, w


def stock_at(vals, m, y0, t):
    """Point-in-time value (BPS) at the end of month t, linear between fiscal year-ends."""
    lo = t - ((t - (m - 1)) % 12)        # last fiscal year-end at or before t
    k_lo = lo // 12 - y0
    frac = (t - lo) / 12
    if frac == 0:
        return vals.get(k_lo)
    a, b = vals.get(k_lo), vals.get(k_lo + 1)
    return None if a is None or b is None else a * (1 - frac) + b * frac


def quarter_window(qv, q1_t, end_t):
    """Sum of the four fiscal quarters whose quarter-end falls in the 12 months ending at
    month index end_t. qv = {j: eps} with j = 1 for 1FQ (next unreported quarter), 0 for
    the last reported, -1 ...; q1_t = month index of the 1FQ quarter-end. None if any of
    the four is missing. This is how Bloomberg itself calendarises (sum of quarters); it
    follows a ramp inside the fiscal year that the month-weight blend flattens."""
    js = [j for j in range(-12, 13) if end_t - 11 <= q1_t + 3 * (j - 1) <= end_t]
    if len(js) != 4 or any(qv.get(j) is None for j in js):
        return None
    return sum(qv[j] for j in js)


def _fq_key(p):
    if not p.endswith("FQ"):
        return None
    try:
        return int(p[:-2])
    except ValueError:
        return None


def valuation(q, yahoo: str) -> dict | None:
    """Latest month-end PE/PB and EPS growth for one Yahoo ticker, by calendar year
    (CY first, CY next) and 12 months forward."""
    d = q("SELECT MAX(date) AS d FROM bbg_values WHERE yahoo=? AND field IN (?,?)", [yahoo, PE, PB])
    asof = d[0]["d"] if d else None
    if not asof:
        return None
    rs = q("SELECT field, period, value, value_text, source FROM bbg_values WHERE yahoo=? AND date=?", [yahoo, asof])
    v = {(r["field"], r["period"]): r for r in rs}
    num = lambda f, p: (v.get((f, p)) or {}).get("value")  # noqa: E731
    lab = {}
    for p in FY_K:
        for f in LABEL_FIELDS:
            r = v.get((f, p))
            if r and (r.get("value_text") or r.get("value") is not None):
                lab[p] = str(r.get("value_text") or r.get("value"))[:10]
                break
    m, y0, known = fiscal_frame(lab, asof)
    eps = {k: num(EPS, p) for p, k in FY_K.items()}
    pe = {k: num(PE, p) for p, k in FY_K.items()}
    pb = {k: num(PB, p) for p, k in FY_K.items()}
    px = None                            # price implied by PE x EPS (same currency basis as the EPS)
    for k in (1, 2, 0, 3):
        if pe.get(k) and eps.get(k) and eps[k] > 0:
            px = pe[k] * eps[k]
            break
    if px is None:
        px = num(PX, "")
    bps = {k: num(BPS, p) for p, k in FY_K.items()}
    for k in FY_K.values():
        if bps.get(k) is None and px and pb.get(k):
            bps[k] = px / pb[k]

    # quarterly consensus (BEST_EPS with nFQ overrides), anchored by the 1FQ quarter-end label
    qv, q1_t = {}, None
    for (f, p), r in v.items():
        j = _fq_key(p)
        if j is None:
            continue
        if f == EPS:
            qv[j] = r.get("value")
        elif f in LABEL_FIELDS and j == 1 and (r.get("value_text") or r.get("value")):
            y_, m_ = _fy_end(str(r.get("value_text") or r.get("value"))[:10])
            q1_t = _mi(y_, m_)

    def fy_share(k, end_t):
        """Share of fiscal year k's EPS that falls in the 12 months ending at end_t, from the
        quarterly consensus profile of that year (None if its four quarters are not all there
        or their sum is not positive). Fiscal-year totals stay Bloomberg's FY values (actual
        for reported years), so pre-report quarterly consensus only sets the shape: past
        quarters are consensus before the report, not actuals (seen 2026-12-09: NKE Feb-25
        0.295 vs 0.54 actual)."""
        if q1_t is None:
            return None
        e_k = _mi(y0 + k, m)
        js = [(e_k - 9 + 3 * i - q1_t) // 3 + 1 for i in range(4)]
        vals = [qv.get(j) for j in js]
        if any(x is None for x in vals) or sum(vals) <= 0:
            return None
        inw = sum(x for j, x in zip(js, vals) if end_t - 11 <= q1_t + 3 * (j - 1) <= end_t)
        return inw / sum(vals)

    def flow(end_t):
        """(eps, method) for the 12 months ending at end_t: one fiscal year as is; else each
        overlapping fiscal year's EPS times its quarterly-profile share ('quarters'); a year
        without four quarters falls back to its month share ('blend', shown as ≈)."""
        e, w = flow_window(eps, m, y0, end_t)
        if len(w) == 1 or e is None:
            return e, ("fy" if len(w) == 1 else "blend"), w
        tot, approx = 0.0, False
        for k, n in w.items():
            sh = fy_share(k, end_t)
            if sh is None:
                sh, approx = n / 12, True
            tot += eps[k] * sh
        return tot, ("blend" if approx else "quarters"), w

    def cy_row(Y):
        e, method, w = flow(_mi(Y, 12))
        e_prev, method_prev, _ = flow(_mi(Y - 1, 12))
        single = len(w) == 1             # calendar year = one fiscal year: use Bloomberg's ratios as they are
        k1 = next(iter(w)) if single else None
        if single:
            r_pe, r_pb = pe.get(k1), pb.get(k1)
        else:
            r_pe = px / e if (px and e and e > 0) else None
            b = stock_at(bps, m, y0, _mi(Y, 12))
            r_pb = px / b if (px and b and b > 0) else None
        return {"period": f"CY{Y}", "year": Y, "pe": r_pe, "pb": r_pb, "eps": e, "eps_prev": e_prev,
                "growth": _growth(e_prev, e), "loss": e is not None and e <= 0,
                "mix": {f"FY{y0 + k}": n for k, n in sorted(w.items())},
                "method": method if method == method_prev or e_prev is None else f"{method}/{method_prev}"}

    Y1 = cy_first(asof)
    a_t = _mi(int(asof[:4]), int(asof[5:7]))
    ntm, ntm_m, _ = flow(a_t + 12)
    ltm, ltm_m, _ = flow(a_t)
    if m == 12:                          # Dec year-end: the 12-month windows are time-weighted FY1/FY2,
        ntm_m = ltm_m = "bf"             # the same convention as Bloomberg's blended forward (BF); not an approximation flag
    out = {
        "asof": asof, "source": "Bloomberg consensus (BEST_*), month-end", "labels": lab,
        "fy_end_month": m, "calendarized": m != 12, "labels_known": known,
        "rows": [
            cy_row(Y1), cy_row(Y1 + 1),
            {"period": "NTM", "pe": num(PE, "BF") if num(PE, "BF") is not None else num(PE, ""),
             "pb": num(PB, "BF") if num(PB, "BF") is not None else num(PB, ""),
             "eps": ntm, "eps_prev": ltm, "growth": _growth(ltm, ntm), "loss": ntm is not None and ntm <= 0,
             "method": ntm_m if ntm_m == ltm_m else f"{ntm_m}/{ltm_m}"},
        ],
        "eps0": eps.get(0),
    }
    out["complete"] = not all(r["pe"] is None and r["pb"] is None for r in out["rows"])
    return out
