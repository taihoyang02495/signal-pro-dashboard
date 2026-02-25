"""
helpers.py — Shared JSON serialization utilities for Signal Pro API
"""
import numpy as np
import pandas as pd


def _safe(v):
    """Convert numpy types to Python-native types, handle NaN/inf."""
    if v is None:
        return None
    if isinstance(v, (np.floating, np.float64, np.float32)):
        v = float(v)
    if isinstance(v, (np.integer, np.int64, np.int32)):
        v = int(v)
    if isinstance(v, float):
        if np.isnan(v) or np.isinf(v):
            return None
    return v


def serialize_result(r):
    """Convert a strategy result dict to JSON-safe dict."""
    eq = r["equity"]
    # Downsample equity curve if too many points
    dates = [d.strftime("%Y-%m-%d") for d in eq.index]
    values = [_safe(float(v)) for v in eq.values]
    if len(dates) > 2000:
        step = len(dates) // 2000
        dates = dates[::step]
        values = values[::step]

    trades = []
    trade_df = r.get("trades")
    if trade_df is not None and len(trade_df):
        for _, t in trade_df.iterrows():
            trades.append({
                "date": t["date"].strftime("%Y-%m-%d"),
                "action": t["action"],
                "price": _safe(t["price"]),
                "shares": int(t["shares"]),
                "pnl": _safe(t["pnl"]),
            })

    return {
        "label": r["label"],
        "cagr": _safe(r["cagr"]),
        "sharpe": _safe(r["sharpe"]),
        "sortino": _safe(r["sortino"]),
        "calmar": _safe(r["calmar"]),
        "max_dd": _safe(r["max_dd"]),
        "win_rate": _safe(r["win_rate"]),
        "n_trades": int(r["n_trades"]),
        "profit_factor": _safe(r["profit_factor"]),
        "expectancy": _safe(r.get("expectancy")),
        "total_ret": _safe(r["total_ret"]),
        "final_equity": _safe(r["final_equity"]),
        "score": _safe(r.get("score")),
        "equity_dates": dates,
        "equity_values": values,
        "trades": trades,
    }
