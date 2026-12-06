"""Fundamental + style-factor screen: monthly panel builder.

Reads the Bloomberg (Citrix) month-end pulls that live outside git
(research/data/fs/, gitignored) and builds one tidy panel per market:
one row per (month-end, ticker in the historical universe) with the forward
1-month total return, liquidity, sector and the raw factor metrics.

Pre-registration: research/results/fundamental_style_prereg.md.

Inputs (research/data/fs/):
  {MKT}_M.csv   long ticker,date,field,value  monthly BDH, BEST_* on BF (blended fwd 12m)
  {MKT}_Q.csv   long ticker,date,field,value  quarterly BDH, dated at fiscal period end
  members_monthly.csv   index,date(YYYYMMDD),ticker,weight   INDX_MWEIGHT_HIST
  tw_top150_monthly.csv date,rank,ticker,mcap               TAIEX top 150 by cap
  static.csv     ticker,GICS_SECTOR_NAME,...,SECURITY_TYP   BDP (current values)
  macro_monthly.csv series,field,date,value
"""
from __future__ import annotations

import os
from functools import lru_cache

import numpy as np
import pandas as pd

DATA = os.environ.get("FS_DATA", os.path.join(os.path.dirname(__file__), "..", "data", "fs"))
INDEX = {"US": "SPX", "KR": "KOSPI2", "TW": "TWSE"}
SUFFIX = {"US": " Equity", "KR": " Equity", "TW": " Equity"}
FIN_SECTORS = {"Financials"}
CAL = {"US": "XNYS", "KR": "XKRX", "TW": "XTAI"}


def _read_long(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"ticker": str, "field": str})
    df["date"] = pd.to_datetime(df["date"])
    return df


def month_end(d: pd.Series) -> pd.Series:
    return d.dt.to_period("M").dt.to_timestamp("M")


@lru_cache(maxsize=None)
def sessions_per_month(mkt: str) -> pd.Series:
    """Exchange sessions in each calendar month (exchange_calendars)."""
    import exchange_calendars as xc
    cal = xc.get_calendar(CAL[mkt], start="2008-01-01", end="2026-12-31")
    s = pd.Series(1, index=cal.sessions)
    out = s.groupby(s.index.to_period("M")).sum()
    out.index = out.index.to_timestamp("M")
    return out


def universe(mkt: str) -> pd.DataFrame:
    """(date, ticker) of historical index members at each month-end."""
    if mkt == "TW":
        u = pd.read_csv(os.path.join(DATA, "tw_top150_monthly.csv"), dtype={"ticker": str})
        u["date"] = pd.to_datetime(u["date"].astype(str))
        u = u[["date", "ticker"]]
    else:
        m = pd.read_csv(os.path.join(DATA, "members_monthly.csv"), dtype={"ticker": str, "date": str})
        m = m[m["index"] == INDEX[mkt]]
        u = pd.DataFrame({"date": pd.to_datetime(m["date"]), "ticker": m["ticker"] + SUFFIX[mkt]})
    u["date"] = month_end(u["date"])
    return u.drop_duplicates()


def monthly_wide(mkt: str) -> dict[str, pd.DataFrame]:
    df = _read_long(os.path.join(DATA, f"{mkt}_M.csv"))
    df["date"] = month_end(df["date"])
    return {f: g.pivot_table(index="date", columns="ticker", values="value", aggfunc="last")
            for f, g in df.groupby("field")}


def quarterly_asof(mkt: str, dates: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    """Quarterly fundamentals as known at each month-end.

    No announcement dates were pulled, so the pre-registered fallback applies:
    a fiscal period becomes usable at period end + 60 days, or + 90 days when
    the period ends in December (taken as the fiscal-year end; KR/TW are
    almost all December year-ends, US is mixed, so this is approximate)."""
    df = _read_long(os.path.join(DATA, f"{mkt}_Q.csv"))
    lag = np.where(df["date"].dt.month == 12, 90, 60)
    df["avail"] = df["date"] + pd.to_timedelta(lag, unit="D")
    out = {}
    for f, g in df.groupby("field"):
        g = g.sort_values("avail")
        w = g.pivot_table(index="avail", columns="ticker", values="value", aggfunc="last")
        # also keep the period end so history-based metrics (sd over 12 quarters) are point-in-time
        out[f] = w.reindex(w.index.union(dates)).ffill().reindex(dates)
        out[f + "__hist"] = g  # long form with avail date, for rolling metrics
    return out


def rolling_q_sd(g: pd.DataFrame, dates: pd.DatetimeIndex, n: int = 12) -> pd.DataFrame:
    """sd of the last n quarterly values known at each month-end."""
    res = {}
    for t, gt in g.groupby("ticker"):
        gt = gt.sort_values("date")
        v = gt["value"].rolling(n, min_periods=max(4, n // 2)).std()
        s = pd.Series(v.values, index=gt["avail"].values)
        s = s[~s.index.duplicated(keep="last")]
        res[t] = s.reindex(s.index.union(dates)).ffill().reindex(dates)
    return pd.DataFrame(res, index=dates)


def static() -> pd.DataFrame:
    p = os.path.join(DATA, "static.csv")
    if not os.path.exists(p):
        return pd.DataFrame(columns=["ticker", "GICS_SECTOR_NAME", "SECURITY_TYP"]).set_index("ticker")
    return pd.read_csv(p, dtype=str).set_index("ticker")


def macro() -> pd.DataFrame:
    m = pd.read_csv(os.path.join(DATA, "macro_monthly.csv"))
    m = m[m["field"] == "PX_LAST"]
    m["date"] = month_end(pd.to_datetime(m["date"]))
    return m.pivot_table(index="date", columns="series", values="value", aggfunc="last")


def build(mkt: str) -> pd.DataFrame:
    W = monthly_wide(mkt)
    tri = W["TOT_RETURN_INDEX_GROSS_DVDS"].sort_index()
    dates = tri.index
    px = W["PX_LAST"].reindex(dates)
    ret = tri.pct_change(fill_method=None)
    fwd = tri.shift(-1) / tri - 1.0
    first_px = tri.apply(lambda s: s.first_valid_index())

    sess = sessions_per_month(mkt).reindex(dates).ffill()
    adv = W["TURNOVER"].reindex(dates).div(sess, axis=0)          # monthly traded value / sessions
    vol12 = ret.rolling(12, min_periods=10).std()
    vol6 = ret.rolling(6, min_periods=5).std()
    # momentum on total return, skipping the latest month
    mom12 = tri.shift(1) / tri.shift(12) - 1.0
    mom6 = tri.shift(1) / tri.shift(6) - 1.0

    eps = W.get("BEST_EPS")
    tp = W.get("BEST_TARGET_PRICE")
    m = {
        "ep_fwd": 1.0 / W["BEST_PE_RATIO"].reindex(dates).where(lambda x: x > 0),
        "bp_fwd": 1.0 / W["BEST_PX_BPS_RATIO"].reindex(dates).where(lambda x: x > 0),
        "dy_fwd": W["BEST_DPS"].reindex(dates) / px,
        "mom12_1": mom12, "mom6_1": mom6,
        "neg_vol12": -vol12, "neg_vol6": -vol6,
        "tp_upside": tp.reindex(dates) / px - 1.0,
    }
    for k in (1, 3, 6):
        m[f"rev_eps_{k}m"] = (eps - eps.shift(k)) / px
        m[f"rev_tp_{k}m"] = tp / tp.shift(k) - 1.0
    # speed / acceleration of the 3m revision (TY asked for revision velocity)
    m["rev_eps_accel"] = m["rev_eps_3m"] - m["rev_eps_3m"].shift(3)

    Q = quarterly_asof(mkt, dates)
    roe = Q["RETURN_COM_EQY"]
    t12 = Q["TRAIL_12M_EPS"]
    m["roe"] = roe
    m["gpa"] = Q["GROSS_PROFIT"] * 4 / Q["BS_TOT_ASSET"]          # quarterly GP annualised
    m["neg_lev"] = -Q["FNCL_LVRG"]
    m["fcf_a"] = Q["CF_FREE_CASH_FLOW"] * 4 / Q["BS_TOT_ASSET"]
    m["accruals_neg"] = -(Q["NET_INCOME"] - Q["CF_CASH_FROM_OPER"]) * 4 / Q["BS_TOT_ASSET"]
    m["fwd_eps_growth"] = (eps.reindex(dates) - t12) / t12.abs().where(lambda x: x > 0)
    m["bps_growth_1y"] = Q["BOOK_VAL_PER_SH"] / Q["BOOK_VAL_PER_SH"].shift(12) - 1.0
    m["eps_growth_1y"] = (t12 - t12.shift(12)) / t12.shift(12).abs().where(lambda x: x > 0)
    m["neg_issuance_1y"] = -(Q["EQY_SH_OUT"] / Q["EQY_SH_OUT"].shift(12) - 1.0)
    m["neg_roe_sd"] = -rolling_q_sd(Q["RETURN_COM_EQY__hist"], dates)

    u = universe(mkt)
    u = u[u["date"].isin(dates)]
    st = static()
    rows = []
    for name, frame in m.items():
        if frame is None:
            continue
        s = frame.reindex(dates).stack(future_stack=True)
        s.name = name
        rows.append(s)
    P = pd.concat(rows, axis=1)
    P.index.names = ["date", "ticker"]
    base = pd.DataFrame({
        "fwd_ret": fwd.stack(future_stack=True), "ret": ret.stack(future_stack=True),
        "adv": adv.stack(future_stack=True), "mcap": W["CUR_MKT_CAP"].reindex(dates).stack(future_stack=True),
        "vol_m": vol12.stack(future_stack=True),
    })
    base.index.names = ["date", "ticker"]
    P = base.join(P, how="outer")
    P = P.reset_index().merge(u, on=["date", "ticker"], how="inner")
    P["first_px"] = P["ticker"].map(first_px)
    P["age_m"] = (P["date"] - P["first_px"]).dt.days / 30.44
    P["sector"] = P["ticker"].map(st["GICS_SECTOR_NAME"]) if "GICS_SECTOR_NAME" in st else np.nan
    P["sectype"] = P["ticker"].map(st["SECURITY_TYP"]) if "SECURITY_TYP" in st else np.nan
    # exclusions fixed in the pre-registration. Listings < 1 year are judged on the first
    # price date; data start at 2008-12, so names present from the start are not excluded.
    young = (P["age_m"] < 12) & (P["first_px"] > pd.Timestamp("2009-01-31"))
    pref = P["sectype"].fillna("").str.contains("Pref|ADR|Depositary", case=False)
    P = P[~young & ~pref]
    # financials skip gross-profit metrics (pre-registered)
    P.loc[P["sector"].isin(FIN_SECTORS), ["gpa"]] = np.nan
    # delisted / missing next TRI: forward return unknown. Treated as 0 (cash) and counted.
    P["fwd_missing"] = P["fwd_ret"].isna()
    P["fwd_ret"] = P["fwd_ret"].fillna(0.0)
    P["mkt"] = mkt
    return P.sort_values(["date", "ticker"]).reset_index(drop=True)
