#!/usr/bin/env python3
"""
performance_tracker.py — recurring portfolio performance / beta / alpha tracker.

Per MESSAGE_to_code_performance_2026-06-21.md (Mr. TY via Cowork): a recurring
(weekly) snapshot of rolling beta + benchmark-relative return + exposure for the
IBKR account, so skill-vs-luck can be tracked across regimes (the one-off 6/21
baseline showed alpha is insignificant precisely because there is only one regime
of data — a recurring series grows the sample until significance is testable).

Methodology matches the 6/21 baseline (Performance_Analysis_TY_2026-06-21.xlsx)
for comparability — TWR daily returns, total-return SPY/QQQ/ACWI benchmarks,
^IRX risk-free, Dimson (contemporaneous + 1-lag) beta for KR/Asia + FX
non-synchronous pricing, and t(alpha) + R² reported (not just point estimates).

Data ownership (decided 2026-06-21):
  - Portfolio daily TWR series: `INVESTMENTS/performance_history/perf_series.csv`
    (date, port_twr_ret, nav, net_external_flow). The historical window is SEEDED
    from the PA xlsx; going forward the IBKR morning-sync (Cowork — it has the
    authoritative NAV + cash flows) appends one line/day. Code computes the daily
    TWR from nav+net_external_flow when port_twr_ret is blank.
  - Benchmarks + rf: Code fetches via yfinance (it already owns the data spine).

Read-only: no engine/signal change, no IBKR write tools, no master-xlsx writes.

CLI:
  python3 scripts/performance_tracker.py                 # weekly report → performance_history/
  python3 scripts/performance_tracker.py --dry-run       # print, no file write
  python3 scripts/performance_tracker.py --validate FIXTURE.csv  # reproduce PA baseline
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

TRADING_DAYS = 252
TRAIL_DAYS = 63  # ~3 trading months — the "rolling"/recent-exposure window
RF_TICKER = "^IRX"  # 13-week T-bill yield (annualized %, the PA rf source)
BENCHMARKS = {"SPY": "SPY", "QQQ": "QQQ", "ACWI": "ACWI"}  # total-return (Adj Close)

INVESTMENTS = Path.home() / "Documents" / "INVESTMENTS"
PERF_DIR = INVESTMENTS / "performance_history"
SERIES_CSV = PERF_DIR / "perf_series.csv"
HOLDINGS_DIR = INVESTMENTS / "holdings_history"


# ── Core statistics (pure; operate on aligned daily-return arrays) ──────────
def _ols(y, x) -> dict:
    """Simple OLS  y = alpha + beta·x.  Returns the slope/intercept plus the OLS
    standard errors and t-stats (matches Excel SLOPE/INTERCEPT/RSQ + LINEST)."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    n = len(x)
    xbar, ybar = x.mean(), y.mean()
    sxx = np.sum((x - xbar) ** 2)
    if n < 3 or sxx < 1e-15:  # underdetermined / zero-variance regressor
        nan = float("nan")
        return {"beta": nan, "alpha": nan, "se_beta": nan, "se_alpha": nan,
                "t_beta": nan, "t_alpha": nan, "r2": nan, "n": n}
    beta = np.sum((x - xbar) * (y - ybar)) / sxx
    alpha = ybar - beta * xbar
    resid = y - (alpha + beta * x)
    sse = np.sum(resid ** 2)
    s = np.sqrt(sse / (n - 2))  # residual std, ddof=2
    se_beta = s / np.sqrt(sxx)
    se_alpha = s * np.sqrt(1.0 / n + xbar ** 2 / sxx)
    r2 = 1.0 - sse / np.sum((y - ybar) ** 2)
    return {"beta": beta, "alpha": alpha, "se_beta": se_beta, "se_alpha": se_alpha,
            "t_beta": beta / se_beta, "t_alpha": alpha / se_alpha, "r2": r2, "n": n}


def _dimson_beta(port_ex, bench_ex) -> float:
    """Dimson beta = sum of contemporaneous + 1-lag slopes (multiple regression
    port_ex_t ~ bench_ex_t + bench_ex_{t-1}). Corrects downward bias from KR/FX
    pricing non-synchronous with the US benchmark close."""
    pe = np.asarray(port_ex, float)
    be = np.asarray(bench_ex, float)
    if len(pe) < 4:  # need ≥3 lagged observations for a stable 2-regressor fit
        return None
    y = pe[1:]
    x = np.column_stack([np.ones(len(y)), be[1:], be[:-1]])
    coef, *_ = np.linalg.lstsq(x, y, rcond=None)
    return float(coef[1] + coef[2])


def _equity(rets):
    return np.cumprod(1.0 + np.asarray(rets, float))


def cum_twr(rets) -> float:
    return float(_equity(rets)[-1] - 1.0)


def ann_vol(rets) -> float:
    return float(np.std(rets, ddof=1) * np.sqrt(TRADING_DAYS))


def max_drawdown(rets) -> float:
    eq = _equity(rets)
    peak = np.maximum.accumulate(eq)
    return float((eq / peak - 1.0).min())


def downside_dev(rets, rf_daily) -> float:
    d = np.minimum(np.asarray(rets, float) - rf_daily, 0.0)
    return float(np.sqrt(np.mean(d ** 2)) * np.sqrt(TRADING_DAYS))


def cagr(cum, caldays) -> float:
    return float((1.0 + cum) ** (365.25 / caldays) - 1.0)


def capture(port, bench, up=True) -> "float | None":
    """Geometric up/down-market capture: GM(port) / GM(bench) over the days the
    benchmark was up (resp. down). GM = prod(1+r)^(1/n) − 1."""
    port = np.asarray(port, float)
    bench = np.asarray(bench, float)
    mask = bench > 0 if up else bench < 0
    n = int(mask.sum())
    if n == 0:
        return None
    gm_p = np.prod(1.0 + port[mask]) ** (1.0 / n) - 1.0
    gm_b = np.prod(1.0 + bench[mask]) ** (1.0 / n) - 1.0
    if gm_b == 0:
        return None
    return float(gm_p / gm_b)


def _weekly_beta(dates, port, bench, rf_annual) -> "float | None":
    """W-FRI compounded-return beta (robustness check vs the daily estimate)."""
    try:
        import pandas as pd
        s_p = pd.Series(port, index=pd.to_datetime(dates))
        s_b = pd.Series(bench, index=pd.to_datetime(dates))
        wp = (1 + s_p).resample("W-FRI").prod() - 1
        wb = (1 + s_b).resample("W-FRI").prod() - 1
        df = pd.concat([wp, wb], axis=1).dropna()
        if len(df) < 3:
            return None
        rf_w = rf_annual / 52.0
        return float(_ols(df.iloc[:, 0] - rf_w, df.iloc[:, 1] - rf_w)["beta"])
    except Exception:  # noqa: BLE001
        return None


def compute_metrics(dates, port, benches: dict, rf_annual: float) -> dict:
    """All portfolio + per-benchmark stats for one aligned window.

    dates: list of YYYY-MM-DD (len n); port: portfolio daily TWR returns (len n);
    benches: {name: daily total-return array (len n)}; rf_annual: annual rf (decimal).
    """
    port = np.asarray(port, float)
    n = len(port)
    rf_daily = rf_annual / TRADING_DAYS
    cum = cum_twr(port)
    caldays = (datetime.strptime(dates[-1], "%Y-%m-%d")
               - datetime.strptime(dates[0], "%Y-%m-%d")).days + 1
    pf_cagr = cagr(cum, caldays)
    vol = ann_vol(port)
    dd = downside_dev(port, rf_daily)
    port_ex = port - rf_daily

    out = {
        "window": {"start": dates[0], "end": dates[-1], "n_days": n, "cal_days": caldays},
        "portfolio": {
            "cum_twr": cum, "cagr": pf_cagr, "ann_vol": vol, "max_drawdown": max_drawdown(port),
            "downside_dev": dd,
            "sharpe": (pf_cagr - rf_annual) / vol if vol else None,
            "sortino": (pf_cagr - rf_annual) / dd if dd else None,
            "calmar": pf_cagr / abs(max_drawdown(port)) if max_drawdown(port) else None,
            "pct_up_days": float((port > 0).mean()),
            "rf_annual": rf_annual,
        },
        "benchmarks": {},
    }
    for name, b in benches.items():
        b = np.asarray(b, float)
        bench_ex = b - rf_daily
        reg = _ols(port_ex, bench_ex)
        # Trailing-window (recent) beta/alpha — the "rolling" exposure trend:
        # is market sensitivity rising or falling vs the full-period estimate?
        w = min(TRAIL_DAYS, n)
        treg = _ols(port_ex[-w:], bench_ex[-w:]) if w >= 20 else None
        b_cum = cum_twr(b)
        b_cagr = cagr(b_cum, caldays)
        te = float(np.std(port - b, ddof=1) * np.sqrt(TRADING_DAYS))
        out["benchmarks"][name] = {
            "beta": reg["beta"], "beta_dimson": _dimson_beta(port_ex, bench_ex),
            "beta_weekly": _weekly_beta(dates, port, b, rf_annual),
            "beta_trailing": treg["beta"] if treg else None,
            "alpha_annual_trailing": ((1 + treg["alpha"]) ** TRADING_DAYS - 1) if treg else None,
            "trail_days": w,
            "t_beta": reg["t_beta"], "se_beta": reg["se_beta"],
            "alpha_daily": reg["alpha"], "alpha_annual": (1 + reg["alpha"]) ** TRADING_DAYS - 1,
            "t_alpha": reg["t_alpha"], "r2": reg["r2"],
            "correlation": float(np.corrcoef(port, b)[0, 1]),
            "tracking_error": te,
            "info_ratio": (pf_cagr - b_cagr) / te if te else None,
            "bench_cum": b_cum, "bench_cagr": b_cagr,
            "up_capture": capture(port, b, up=True),
            "down_capture": capture(port, b, up=False),
        }
    return out


# ── Series + benchmark loading ──────────────────────────────────────────────
def load_series(path: Path) -> "tuple[list, list]":
    """Read perf_series.csv → (dates, port_twr_ret). Where port_twr_ret is blank
    but nav is present, compute the daily TWR = (nav_t − flow_t)/nav_{t-1} − 1.

    Seam note: the first nav-only row after the pre-computed seed has no prior nav
    (seed rows carry returns, not nav), so its return can't be computed and the row
    is skipped — a harmless one-day gap at the seed→ongoing transition (the next day
    computes normally; the first Cowork-appended nav establishes the baseline).
    Non-finite results (a bad nav row) are skipped with a warning."""
    dates, rows = [], []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    prev_nav = None
    out_d, out_r = [], []
    for r in rows:
        d = r["date"].strip()
        ret = r.get("port_twr_ret", "").strip()
        nav = r.get("nav", "").strip()
        flow = r.get("net_external_flow", "").strip() or "0"
        if ret:
            val = float(ret)
        elif nav and prev_nav:
            val = (float(nav) - float(flow)) / prev_nav - 1.0
        else:
            val = None
        if nav:
            prev_nav = float(nav)
        if val is not None and np.isfinite(val):
            out_d.append(d)
            out_r.append(val)
        elif val is not None:
            print(f"[warn] skipping {d}: non-finite return {val}", file=sys.stderr)
    return out_d, out_r


def fetch_benchmarks(dates: list) -> "tuple[dict, float]":
    """yfinance: total-return SPY/QQQ/ACWI daily returns + ^IRX mean → rf_annual,
    aligned to `dates`. Returns ({name: returns}, rf_annual)."""
    import yfinance as yf
    # Fetch a few days BEFORE the first date so pct_change has a prior price and the
    # first portfolio date isn't silently dropped; end is EXCLUSIVE so add a day.
    start = (datetime.strptime(dates[0], "%Y-%m-%d") - timedelta(days=4)).strftime("%Y-%m-%d")
    end = (datetime.strptime(dates[-1], "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    want = set(dates)
    benches = {}
    for name, tkr in BENCHMARKS.items():
        h = yf.Ticker(tkr).history(start=start, end=end, auto_adjust=True)
        rets = h["Close"].pct_change().dropna()
        rets.index = rets.index.strftime("%Y-%m-%d")
        benches[name] = rets[[d in want for d in rets.index]]
    irx = yf.Ticker(RF_TICKER).history(start=start, end=end)["Close"].dropna()
    rf_annual = float(irx.mean()) / 100.0 if len(irx) else 0.0366  # PA-window fallback
    return benches, rf_annual


# ── Rendering ───────────────────────────────────────────────────────────────
def _pct(x, dp=1):
    return f"{x * 100:+.{dp}f}%" if isinstance(x, (int, float)) else "—"


def _num(x, dp=2):
    return f"{x:.{dp}f}" if isinstance(x, (int, float)) else "—"


def render_report(m: dict, run_date: str) -> str:
    w, pf = m["window"], m["portfolio"]
    L = [f"# Portfolio performance tracker — {w['end']}", "",
         f"_Generated {run_date} · window {w['start']} → {w['end']} "
         f"({w['n_days']} trading days, {w['cal_days']} cal days) · "
         f"TWR basis · total-return benchmarks · rf = ^IRX {_pct(pf['rf_annual'])}_", "",
         "## Portfolio", "",
         f"- **Cumulative TWR**: {_pct(pf['cum_twr'])}  ·  CAGR {_pct(pf['cagr'])}",
         f"- Ann vol {_pct(pf['ann_vol'])} · max drawdown {_pct(pf['max_drawdown'])} "
         f"· downside dev {_pct(pf['downside_dev'])}",
         f"- Sharpe {_num(pf['sharpe'])} · Sortino {_num(pf['sortino'])} "
         f"· Calmar {_num(pf['calmar'])} · up-days {_pct(pf['pct_up_days'],0)}", "",
         "## Beta / alpha vs benchmarks (daily excess-return regression)", "",
         "| Metric | " + " | ".join(m["benchmarks"]) + " |",
         "|---|" + "---:|" * len(m["benchmarks"])]

    def row(label, key, fmt):
        return f"| {label} | " + " | ".join(fmt(m["benchmarks"][b].get(key)) for b in m["benchmarks"]) + " |"

    L += [
        row("Beta (daily)", "beta", lambda v: _num(v)),
        row("Beta (Dimson 0+lag1)", "beta_dimson", lambda v: _num(v)),
        row("Beta (weekly)", "beta_weekly", lambda v: _num(v)),
        row(f"Beta (trailing {TRAIL_DAYS}d)", "beta_trailing", lambda v: _num(v)),
        row("t(beta)", "t_beta", lambda v: _num(v, 1)),
        row("Alpha (annualized)", "alpha_annual", lambda v: _pct(v)),
        row("t(alpha)  ⚠<2 = not signif.", "t_alpha", lambda v: _num(v, 2)),
        row("R²", "r2", lambda v: _num(v)),
        row("Correlation", "correlation", lambda v: _num(v)),
        row("Tracking error", "tracking_error", lambda v: _pct(v)),
        row("Information ratio", "info_ratio", lambda v: _num(v)),
        row("Bench cum return", "bench_cum", lambda v: _pct(v)),
        row("Up capture", "up_capture", lambda v: _num(v)),
        row("Down capture", "down_capture", lambda v: _num(v)),
    ]
    # Honest one-line verdict on skill significance.
    spy = m["benchmarks"].get("SPY", {})
    sig = (spy.get("t_alpha") or 0)
    verdict = ("alpha is statistically significant (|t|>2)" if abs(sig) > 2
               else f"alpha NOT significant (t(α) vs SPY = {_num(sig, 2)}, |t|<2) — "
                    f"can't yet distinguish skill from a high-beta bull-market ride; "
                    f"needs more regimes of data")
    # Exposure trend: full-window vs trailing beta (is market sensitivity moving?).
    bf, bt = spy.get("beta"), spy.get("beta_trailing")
    trend = "—"
    if isinstance(bf, (int, float)) and isinstance(bt, (int, float)):
        trend = ("rising" if bt > bf + 0.1 else "falling" if bt < bf - 0.1 else "stable")
    L += ["", "## Exposure", "",
          f"- Market exposure (SPY β): full-window **{_num(bf)}**, trailing "
          f"{TRAIL_DAYS}d **{_num(bt)}** → {trend}. (β≈2 ⇒ ~2× market sensitivity.)",
          f"- Down-capture {_num(spy.get('down_capture'))} (>1 ⇒ falls MORE than the "
          f"benchmark in down markets) · up-capture {_num(spy.get('up_capture'))}.",
          "- Position-level concentration (Memory / Tech-AI / cash): see the "
          "SHARED_CONTEXT auto-portfolio block (authoritative, refreshed daily).", "",
          "## Verdict", "", f"_{verdict}._", ""]
    return "\n".join(L)


# ── Main ────────────────────────────────────────────────────────────────────
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="Print, do not write.")
    ap.add_argument("--validate", metavar="FIXTURE",
                    help="Reproduce the PA baseline from a fixture (date,port,spy,qqq,acwi).")
    args = ap.parse_args()

    if args.validate:
        return _validate(args.validate)

    if not SERIES_CSV.exists():
        print(f"[error] {SERIES_CSV} not found (run the seed first)", file=sys.stderr)
        return 2
    dates, port = load_series(SERIES_CSV)
    if len(dates) < 30:
        print(f"[warn] only {len(dates)} days — stats will be noisy", file=sys.stderr)
    try:
        benches, rf_annual = fetch_benchmarks(dates)
        # align portfolio to the days all benchmarks have
        common = [d for d in dates if all(d in set(b.index) for b in benches.values())]
        if not common:
            print("[error] no common trading days between portfolio and benchmarks",
                  file=sys.stderr)
            return 1
        idx = {d: i for i, d in enumerate(dates)}
        port_a = [port[idx[d]] for d in common]
        bench_a = {k: [float(v.loc[d]) for d in common] for k, v in benches.items()}
    except Exception as e:  # noqa: BLE001
        print(f"[error] benchmark fetch/align failed: {e}", file=sys.stderr)
        return 1

    m = compute_metrics(common, port_a, bench_a, rf_annual)
    run_date = datetime.now().strftime("%Y-%m-%d %H:%M")
    report = render_report(m, run_date)

    if args.dry_run:
        print(report)
        return 0
    PERF_DIR.mkdir(parents=True, exist_ok=True)
    out = PERF_DIR / f"perf_{date.today().strftime('%Y-%m-%d')}.md"
    out.write_text(report)
    print(f"[ok] performance report → {out}")
    return 0


def _validate(fixture: str) -> int:
    """Run the stat engine on the PA fixture and print the reproduced metrics."""
    dates, port, benches = [], [], {"SPY": [], "QQQ": [], "ACWI": []}
    with open(fixture, newline="") as f:
        for r in csv.DictReader(f):
            dates.append(r["date"])
            port.append(float(r["port"]))
            for k in benches:
                benches[k].append(float(r[k.lower()]))
    m = compute_metrics(dates, port, benches, rf_annual=0.0365777157)
    print(render_report(m, "validation"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
