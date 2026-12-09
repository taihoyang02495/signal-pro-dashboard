"""
signal_pro.py — US Large-Cap Equity Trading Signal & Backtester (Pro)
=====================================================================
Usage:
  python3 signal_pro.py NVDA                              # Single ticker
  python3 signal_pro.py --batch NVDA MSFT GOOGL MU        # Batch mode
  python3 signal_pro.py --batch @watchlist.txt             # Tickers from file
  python3 signal_pro.py NVDA --years 7 --cash 200000      # Override defaults

Backtests 12 original strategies over a configurable lookback window,
ranks them by a balanced composite score, identifies the best variant,
and prints today's live signal.

Strategy Families & Academic Foundations
----------------------------------------
TREND-FOLLOWING
 S1  Adaptive EMA Cross + ADX Gate         Wilder (1978); Brock et al. (1992)
 S2  Dual Momentum (Abs + Relative Accel)  Jegadeesh & Titman (1993); Moskowitz et al. (2012)
 S3  EMA Stack + Volume Surge              Faber (2007); Granville (1963)

MEAN-REVERSION
 S4  RSI + Bollinger Double Oversold       Wilder (1978); Bollinger (2001)
 S5  Williams %R + StochRSI Double Conf    Williams (1979); Chande & Kroll (1994)
 S6  Deep Pullback + RSI Divergence        Lo, Mamaysky & Wang (2000)

VOLUME-CONFIRMED
 S7  OBV Accumulation + MACD Cross         Granville (1963); Appel (1979)
 S8  Volume Breakout + Trend Alignment     Brock et al. (1992)

MULTI-FACTOR / REGIME-ADAPTIVE
 S9  ADX Regime Switch (Trend <-> MeanRev) Wilder (1978); regime detection
 S10 Four-Factor Composite                 Ensemble consensus
 S11 Vol-Managed Momentum Triple Filter    Barroso & Santa-Clara (2015)
 S12 Academic Momentum + Vol Scaling       Barroso & Santa-Clara (2015); Jegadeesh & Titman (1993)
"""

import sys
import os
import warnings
warnings.filterwarnings("ignore")

import yfinance as yf
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.lines import Line2D
import seaborn as sns
from datetime import date, timedelta
import ta

try:
    import numba
    HAS_NUMBA = True
except ImportError:
    HAS_NUMBA = False

# ── MODULE-LEVEL CONSTANTS ───────────────────────────────────────────────────
COMMISSION = 0.001             # 0.10% per side

# Engine semantics are versioned so the v1 numbers stay reproducible. Every
# published research figure (A2 reproduction, champion rel-hit, Confidence AUC)
# was struck under "v1"; changing them in place would silently invalidate the
# committed anchor in research/results/a2_q3_flips.csv.
#
#   v1 — as shipped: drawdown term sign-inverted, CAGR unbounded, same-bar fill,
#        flat 0.10%/side commission everywhere.
#   v2 — drawdown penalises, CAGR clipped, signal→fill lag of 1 bar, per-market
#        round-trip costs.
#
# Production runs v2 from 2026-09-23 (research/results/engine_v1_v2.md). The
# switch is a correctness decision, not a performance one: measured over 1,780
# out-of-sample (ticker, date) pairs, v2 earns no more than v1 and slightly less
# in US. What it removes is a selector that rewarded deeper drawdowns, an
# unbounded CAGR term, and a same-bar fill that let every backtest peek one bar
# ahead. Rows carry their version in daily_snapshots.engine_version.
#
# Set SIGNAL_PRO_ENGINE_VERSION=v1 to reproduce a pre-cutover figure, or to roll
# production back without a deploy.
ENGINE_VERSION = os.environ.get("SIGNAL_PRO_ENGINE_VERSION", "v2")

# score() v2 clips CAGR before weighting. Unbounded in-sample CAGR let a single
# blow-up dominate the composite entirely — an observed .TW score of 126,824,
# where the 2.0*cagr term alone swamped every other component. The display cap
# in lib/digest_renderer._fmt_score (500) only ever hid this; ranking used raw.
CAGR_CAP = 100.0

# Per-side commission and the extra sell-side tax, by market. Sourced from
# research/harness/costs.py, which had the correct table all along but was
# imported by the harness only — production charged a flat 0.10%/side, i.e.
# 0.20% round trip everywhere, understating KR by 2x and TW by 2.5x.
COMMISSION_BY_MARKET = {"US": 0.0010, "KR": 0.0010, "TW": 0.0010}
SELL_TAX_BY_MARKET = {"US": 0.0000, "KR": 0.0020, "TW": 0.0030}


def market_of(ticker: str) -> str:
    """US / KR / TW from the ticker suffix (matches lib.universe_builder)."""
    t = (ticker or "").upper()
    if t.endswith((".KS", ".KQ")):
        return "KR"
    if t.endswith((".TW", ".TWO")):
        return "TW"
    return "US"


def costs_for(market: str) -> tuple[float, float]:
    """(per_side_commission, extra_sell_side_tax) for a market."""
    m = (market or "US").upper()
    return (COMMISSION_BY_MARKET.get(m, COMMISSION),
            SELL_TAX_BY_MARKET.get(m, 0.0))

# ── INDICATOR HELPERS ────────────────────────────────────────────────────────
def sma(s, n):
    return s.rolling(n).mean()

def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()

def rsi(s, n=14):
    d = s.diff()
    g = d.clip(lower=0).rolling(n).mean()
    l = (-d.clip(upper=0)).rolling(n).mean()
    return 100 - 100 / (1 + g / l.replace(0, np.nan))

def macd_lines(s, fast=12, slow=26, sig=9):
    m = ema(s, fast) - ema(s, slow)
    return m, ema(m, sig), m - ema(m, sig)

def bollinger(s, n=20, k=2):
    mid = sma(s, n)
    std = s.rolling(n).std()
    return mid - k * std, mid, mid + k * std

def realized_vol(s, n=20):
    """Annualized realized volatility over n trading days."""
    return s.pct_change().rolling(n).std() * np.sqrt(252)

def atr(high, low, close, n=14):
    """Wilder's Average True Range.

    Lives here rather than in the research harness so candidates.py can import
    it from production alongside ema/rsi/bollinger/sma — the harness reuses the
    production helpers specifically so indicator math cannot drift between
    research and live. Used by the Stage 2 Chandelier exit study.
    """
    pc = close.shift(1)
    tr = pd.concat([(high - low).abs(),
                    (high - pc).abs(),
                    (low - pc).abs()], axis=1).max(axis=1)
    # Wilder smoothing == EMA with alpha = 1/n
    return tr.ewm(alpha=1.0 / n, adjust=False).mean()

def _rolling_percentile_rank_py(vol_arr, n_long):
    """Pure-Python fallback for rolling percentile rank."""
    n = len(vol_arr)
    out = np.empty(n, dtype=np.float64)
    out[:] = np.nan
    for i in range(n_long - 1, n):
        window = vol_arr[i - n_long + 1 : i + 1]
        current = window[-1]
        if np.isnan(current):
            continue
        valid = 0
        le = 0
        for j in range(n_long):
            v = window[j]
            if not np.isnan(v):
                valid += 1
                if v <= current:
                    le += 1
        if valid > 0:
            out[i] = le / valid
    return out


if HAS_NUMBA:
    # cache=True is intentionally OFF: on Vercel/AWS Lambda, /var/task/ is
    # read-only AND the path-with-`..` ('/var/task/api/../lib/signal_pro.py')
    # makes numba's locator raise RuntimeError at decoration time, killing
    # api.py module import. Cold starts re-JIT (~1s); cache wouldn't survive
    # across cold starts on a read-only FS anyway. For local CLI runs (where
    # caching would help) we accept the same cost — keeps both envs identical.
    _rolling_percentile_rank_jit = numba.njit(_rolling_percentile_rank_py)
else:
    _rolling_percentile_rank_jit = _rolling_percentile_rank_py


def realized_vol_percentile(s, n_short=20, n_long=252):
    """Rolling percentile rank of short-term vol within long-term window."""
    vol = realized_vol(s, n_short)
    result = _rolling_percentile_rank_jit(vol.values.astype(np.float64), n_long)
    return pd.Series(result, index=vol.index)


# ── BACKTEST ENGINE ──────────────────────────────────────────────────────────
def _backtest_core_py(prices, buy_arr, sell_arr, initial_cash, commission,
                      sell_extra, lag):
    """Core backtest loop operating on numpy arrays only.

    Returns:
        equity: float64 array of portfolio value per bar
        trade_idx: int64 array of bar indices where trades occurred
        trade_action: int8 array (0=BUY, 1=SELL, 2=SELL_FINAL)
        trade_price: float64 array of trade prices
        trade_shares: int64 array of share counts
        trade_pnl: float64 array of P&L (NaN for BUY)
        n_trades: int — number of trades actually recorded
    """
    n = len(prices)
    # Pre-allocate trade arrays (max possible trades = n)
    max_trades = n
    trade_idx = np.empty(max_trades, dtype=np.int64)
    trade_action = np.empty(max_trades, dtype=np.int8)
    trade_price = np.empty(max_trades, dtype=np.float64)
    trade_shares = np.empty(max_trades, dtype=np.int64)
    trade_pnl = np.empty(max_trades, dtype=np.float64)

    equity = np.empty(n, dtype=np.float64)

    cash = initial_cash
    shares = np.int64(0)
    in_pos = False
    entry_p = 0.0
    n_trades = 0
    prev_p = 0.0

    for i in range(n):
        p = prices[i]
        if np.isnan(p):
            equity[i] = cash + shares * prev_p
            continue
        prev_p = p

        # Signal is read from bar j = i - lag but filled at bar i's close.
        # lag=0 reproduces v1 (fill at the very close that produced the
        # signal — a one-bar look-ahead, since every indicator is built from
        # that same close). lag=1 is the realistic convention: you see the
        # close, then transact at the next one.
        j = i - lag
        if j < 0:
            equity[i] = cash + shares * p
            continue

        if not in_pos and buy_arr[j] and cash > 0.0:
            cost = p * (1.0 + commission)
            s = np.int64(cash / cost)  # floor division
            if s > 0:
                cash -= s * cost
                shares = s
                in_pos = True
                entry_p = p
                trade_idx[n_trades] = i
                trade_action[n_trades] = 0  # BUY
                trade_price[n_trades] = p
                trade_shares[n_trades] = s
                trade_pnl[n_trades] = np.nan
                n_trades += 1

        elif in_pos and sell_arr[j] and shares > 0:
            proceeds = p * shares * (1.0 - commission - sell_extra)
            pnl = proceeds - entry_p * shares * (1.0 + commission)
            cash += proceeds
            trade_idx[n_trades] = i
            trade_action[n_trades] = 1  # SELL
            trade_price[n_trades] = p
            trade_shares[n_trades] = shares
            trade_pnl[n_trades] = pnl
            n_trades += 1
            shares = np.int64(0)
            in_pos = False

        equity[i] = cash + shares * p

    # Close open position at end
    if in_pos and shares > 0:
        p = prices[n - 1]
        if not np.isnan(p):
            proceeds = p * shares * (1.0 - commission - sell_extra)
            pnl = proceeds - entry_p * shares * (1.0 + commission)
            cash += proceeds
            trade_idx[n_trades] = n - 1
            trade_action[n_trades] = 2  # SELL_FINAL
            trade_price[n_trades] = p
            trade_shares[n_trades] = shares
            trade_pnl[n_trades] = pnl
            n_trades += 1
            equity[n - 1] = cash

    return equity, trade_idx, trade_action, trade_price, trade_shares, trade_pnl, n_trades


if HAS_NUMBA:
    # cache=True OFF for the same Vercel-readonly-FS reason as the
    # _rolling_percentile_rank_jit decorator above (see comment there).
    _backtest_core_jit = numba.njit(_backtest_core_py)
else:
    _backtest_core_jit = _backtest_core_py


_ACTION_MAP = {0: "BUY", 1: "SELL", 2: "SELL(final)"}


def backtest(df, signals, label, initial_cash, lag=None, commission=None,
             sell_extra=None, market=None):
    """Run one strategy's signals through the position/PnL engine.

    lag        bars between signal and fill. None -> 0 for v1, 1 for v2.
    commission per-side rate. None -> per-market under v2, flat COMMISSION under v1.
    sell_extra extra sell-side tax (KR 0.20%, TW 0.30%). None -> as above.
    market     "US"/"KR"/"TW"; only consulted when commission/sell_extra are None.
    """
    v2 = (ENGINE_VERSION or "v1").lower() != "v1"
    if lag is None:
        lag = 1 if v2 else 0
    if commission is None or sell_extra is None:
        if v2:
            c, se = costs_for(market or "US")
        else:
            c, se = COMMISSION, 0.0
        commission = c if commission is None else commission
        sell_extra = se if sell_extra is None else sell_extra

    prices = df["Close"].squeeze().values.astype(np.float64)
    dates  = df.index
    n      = len(prices)

    buy_arr  = signals["buy"].reindex(dates, fill_value=False).astype(bool).values
    sell_arr = signals["sell"].reindex(dates, fill_value=False).astype(bool).values

    # Run core loop (JIT-compiled when numba available)
    (equity_arr, t_idx, t_action, t_price, t_shares, t_pnl,
     n_trades_raw) = _backtest_core_jit(prices, buy_arr, sell_arr,
                                         float(initial_cash), float(commission),
                                         float(sell_extra), int(lag))

    # Reconstruct pandas objects from numpy arrays
    eq = pd.Series(equity_arr, index=dates)

    # Build trade DataFrame
    if n_trades_raw > 0:
        trade_list = []
        for j in range(n_trades_raw):
            pnl_val = None if np.isnan(t_pnl[j]) else float(t_pnl[j])
            trade_list.append(dict(
                date=dates[int(t_idx[j])],
                action=_ACTION_MAP[int(t_action[j])],
                price=float(t_price[j]),
                shares=int(t_shares[j]),
                pnl=pnl_val,
            ))
        trade_df = pd.DataFrame(trade_list)
    else:
        trade_df = pd.DataFrame(columns=["date", "action", "price", "shares", "pnl"])

    years = (dates[-1] - dates[0]).days / 365.25

    total_ret = (eq.iloc[-1] / initial_cash - 1) * 100
    cagr      = ((eq.iloc[-1] / initial_cash) ** (1 / years) - 1) * 100

    daily_ret = eq.pct_change().dropna()
    sharpe    = ((daily_ret.mean() / daily_ret.std()) * np.sqrt(252)
                 if daily_ret.std() > 0 else 0)

    down_ret = daily_ret[daily_ret < 0]
    sortino  = ((daily_ret.mean() / down_ret.std()) * np.sqrt(252)
                if len(down_ret) > 0 and down_ret.std() > 0 else 0)

    rolling_max = eq.cummax()
    max_dd      = ((eq - rolling_max) / rolling_max).min() * 100

    calmar = cagr / abs(max_dd) if max_dd != 0 else 0.0

    if len(trade_df) and "action" in trade_df.columns:
        sells  = trade_df[trade_df["action"].str.contains("SELL")]
    else:
        sells  = pd.DataFrame(columns=["action", "pnl", "price", "shares", "date"])
    if len(sells) and "pnl" in sells.columns:
        wins     = sells[sells["pnl"] > 0]
        losers   = sells[sells["pnl"] <= 0]
        win_rate = len(wins) / len(sells) * 100
        avg_win  = wins["pnl"].mean()   if len(wins)   > 0 else 0.0
        avg_loss = losers["pnl"].mean() if len(losers) > 0 else 0.0
        pf_denom = abs(losers["pnl"].sum()) if len(losers) > 0 else 0
        pf       = abs(wins["pnl"].sum()) / pf_denom if pf_denom > 0 else np.inf
    else:
        win_rate = 0.0
        avg_win  = 0.0
        avg_loss = 0.0
        pf       = np.inf

    expectancy = win_rate / 100 * avg_win + (1 - win_rate / 100) * avg_loss

    return dict(label=label, equity=eq, trades=trade_df,
                total_ret=total_ret, cagr=cagr, sharpe=sharpe,
                sortino=sortino, calmar=calmar,
                max_dd=max_dd, win_rate=win_rate, n_trades=len(sells),
                avg_win=avg_win, avg_loss=avg_loss, profit_factor=pf,
                expectancy=expectancy, final_equity=eq.iloc[-1])


def buy_and_hold(df, initial_cash, commission=None, sell_extra=None, market=None):
    """Buy-and-hold benchmark.

    v1 charged NO commission here while every strategy paid it, quietly
    favouring B&H in the comparison that the research program leans on
    ("buy-and-hold beats the champion on Sharpe"). v2 charges one round trip
    so the two sides are measured on the same terms.
    """
    v2 = (ENGINE_VERSION or "v1").lower() != "v1"
    if commission is None or sell_extra is None:
        c, se = costs_for(market or "US") if v2 else (0.0, 0.0)
        commission = c if commission is None else commission
        sell_extra = se if sell_extra is None else sell_extra

    prices    = df["Close"].squeeze()
    entry     = float(prices.iloc[0]) * (1.0 + commission)
    shares    = int(initial_cash // entry)
    cash_left = initial_cash - shares * entry
    # Mark to market net of the eventual sell-side cost.
    eq        = prices * shares * (1.0 - commission - sell_extra) + cash_left
    years     = (df.index[-1] - df.index[0]).days / 365.25
    daily_ret = eq.pct_change().dropna()
    sharpe    = ((daily_ret.mean() / daily_ret.std()) * np.sqrt(252)
                 if daily_ret.std() > 0 else 0)
    down_ret  = daily_ret[daily_ret < 0]
    sortino   = ((daily_ret.mean() / down_ret.std()) * np.sqrt(252)
                 if len(down_ret) > 0 and down_ret.std() > 0 else 0)
    rolling_max = eq.cummax()
    max_dd      = ((eq - rolling_max) / rolling_max).min() * 100
    cagr        = ((eq.iloc[-1] / initial_cash) ** (1 / years) - 1) * 100
    calmar      = cagr / abs(max_dd) if max_dd != 0 else 0.0
    return dict(label="Buy & Hold", equity=eq,
                total_ret=(eq.iloc[-1] / initial_cash - 1) * 100,
                cagr=cagr, sharpe=sharpe, sortino=sortino, calmar=calmar,
                max_dd=max_dd, win_rate=None, n_trades=1,
                profit_factor=None, expectancy=None,
                final_equity=eq.iloc[-1])


# ── COMPOSITE SCORE (balanced) ───────────────────────────────────────────────
def score(r, version=None):
    """
    Balanced composite: return + risk-adjusted + drawdown + trade quality.
    Penalises strategies with <3 trades (statistically unreliable).
    Caps Calmar at 5.0 to prevent extreme values from tiny drawdowns.

    version="v1" reproduces the shipped formula exactly. version="v2" fixes two
    defects in it; `None` follows the module-level ENGINE_VERSION.

    The v1 defects, both of which act directly on champion selection because
    `best` is an argmax over this function:

    1. DRAWDOWN SIGN INVERTED. `max_dd` is built in backtest() as
       ((eq - cummax)/cummax).min() * 100, so it is always <= 0. The term
       `max_dd * (-0.3)` therefore ADDS to the score, and adds more the worse
       the drawdown gets: a -30% drawdown contributes +9, a -10% one +3. The
       selector actively prefers deeper drawdowns. v2 uses -0.3 * abs(max_dd),
       which is what the docstring always claimed.
       (tests/test_signal_pro.py never caught this because it passed a
       positive max_dd=20.0, a value backtest() cannot produce.)

    2. CAGR UNBOUNDED. In-sample CAGR on a thin/illiquid name can reach
       thousands of percent; at weight 2.0 the term swamps everything else and
       the composite degenerates into "highest in-sample CAGR". v2 clips to
       +/-CAGR_CAP before weighting.
    """
    v = (version or ENGINE_VERSION).lower()
    pf_pts = (np.log1p(min(r["profit_factor"], 50)) * 10
              if r["profit_factor"] not in (None, np.inf) else 18)
    calmar_capped = min(r["calmar"], 5.0)

    if v == "v1":
        cagr_term = r["cagr"] * 2.0
        dd_term = r["max_dd"] * (-0.3)
    else:
        cagr_term = float(np.clip(r["cagr"], -CAGR_CAP, CAGR_CAP)) * 2.0
        dd_term = -0.3 * abs(r["max_dd"])

    raw = (cagr_term +
           r["sharpe"]   * 18.0 +
           r["sortino"]  * 12.0 +
           calmar_capped *  8.0 +
           r["win_rate"] *  0.4 +
           dd_term +
           pf_pts)
    # Penalty for too few trades: < 3 round-trips are not statistically meaningful
    if r["n_trades"] < 3:
        raw *= 0.5
    return raw


# ── CHART GENERATION ────────────────────────────────────────────────────
def _generate_charts(ticker, df, results, best, bh, initial_cash, output_dir,
                     Cl, e20, e50, e200, mac, mac_sig, mac_hist, r14, Vo, va20,
                     adx, pdi, mdi, bb_lo, bb_mid, bb_hi, obv, obv_e20,
                     wr, sk, sd, roc21, verbose):
    """Generate Chart 1 (strategy comparison) and Chart 2 (indicator drill-down)."""
    COLORS = list(plt.cm.tab10.colors) + list(plt.cm.Set2.colors)
    actual_years = (df.index[-1] - df.index[0]).days / 365.25

    # ── Chart 1: Strategy Comparison (6 panels) ─────────────────────────
    with plt.style.context("dark_background"):
        fig = plt.figure(figsize=(22, 26))
        gs = gridspec.GridSpec(3, 2, figure=fig, hspace=0.35, wspace=0.30)

        # Sequential integer index for equity curves (eliminates weekend gaps)
        eq_x = np.arange(len(df))
        eq_date_to_idx = {d: i for i, d in enumerate(df.index)}

        # Panel 1: All equity curves
        ax1 = fig.add_subplot(gs[0, 0])
        for i, r in enumerate(results):
            lw = 2.5 if r is best else 1.0
            alpha = 1.0 if r is best else 0.5
            ax1.plot(eq_x, r["equity"].values, label=r["label"],
                     color=COLORS[i % len(COLORS)], lw=lw, alpha=alpha)
        ax1.plot(eq_x, bh["equity"].values, label="Buy & Hold", color="gray",
                 ls="--", lw=1.5)
        ax1.axhline(initial_cash, color="white", ls=":", lw=0.5, alpha=0.3)
        # Date tick labels
        eq_tick_interval = max(1, len(eq_x) // 10)
        eq_tick_pos = eq_x[::eq_tick_interval]
        eq_tick_lbl = [df.index[i].strftime("%Y-%m") for i in eq_tick_pos]
        ax1.set_xticks(eq_tick_pos)
        ax1.set_xticklabels(eq_tick_lbl, rotation=45, ha="right", fontsize=7)
        ax1.set_title("All Strategy Equity Curves", fontweight="bold")
        ax1.set_ylabel("Portfolio Value ($)")
        ax1.legend(fontsize=6, loc="upper left", ncol=2)
        ax1.grid(True, alpha=0.2)

        # Panel 2: Best strategy equity + buy/sell markers
        ax2 = fig.add_subplot(gs[0, 1])
        eq = best["equity"]
        ax2.plot(eq_x, eq.values, color="royalblue", lw=2)
        ax2.fill_between(eq_x, initial_cash, eq.values,
                         where=eq.values >= initial_cash, color="green", alpha=0.15)
        ax2.fill_between(eq_x, initial_cash, eq.values,
                         where=eq.values < initial_cash, color="red", alpha=0.15)
        if len(best["trades"]):
            buys_t = best["trades"][best["trades"]["action"] == "BUY"]
            sells_t = best["trades"][best["trades"]["action"].str.contains("SELL")]
            for _, t in buys_t.iterrows():
                if t["date"] in eq_date_to_idx:
                    ax2.axvline(eq_date_to_idx[t["date"]], color="lime", alpha=0.3, lw=0.8)
            for _, t in sells_t.iterrows():
                if t["date"] in eq_date_to_idx:
                    ax2.axvline(eq_date_to_idx[t["date"]], color="red", alpha=0.3, lw=0.8)
        ax2.axhline(initial_cash, color="gray", ls="--", lw=0.8)
        ax2.set_xticks(eq_tick_pos)
        ax2.set_xticklabels(eq_tick_lbl, rotation=45, ha="right", fontsize=7)
        ax2.set_title(f"Best: {best['label']}", fontweight="bold")
        ax2.set_ylabel("Portfolio Value ($)")
        ax2.grid(True, alpha=0.2)

        # Panel 3: CAGR bar chart
        ax3 = fig.add_subplot(gs[1, 0])
        labels = [r["label"] for r in results] + ["Buy & Hold"]
        cagrs = [r["cagr"] for r in results] + [bh["cagr"]]
        colors3 = [COLORS[i % len(COLORS)] for i in range(len(results))] + ["gray"]
        bars3 = ax3.barh(labels, cagrs, color=colors3, alpha=0.8)
        ax3.set_xlabel("CAGR (%)")
        ax3.set_title("CAGR Comparison", fontweight="bold")
        ax3.grid(True, alpha=0.2, axis="x")
        for b, v in zip(bars3, cagrs):
            ax3.text(v + (0.3 if v >= 0 else -0.3), b.get_y() + b.get_height()/2,
                     f"{v:.1f}%", va="center", fontsize=7,
                     ha="left" if v >= 0 else "right")

        # Panel 4: Risk-return scatter
        ax4 = fig.add_subplot(gs[1, 1])
        for i, r in enumerate(results):
            ax4.scatter(-r["max_dd"], r["sharpe"], s=120,
                        color=COLORS[i % len(COLORS)], zorder=5, edgecolors="white")
            ax4.annotate(r["label"].split()[0], (-r["max_dd"], r["sharpe"]),
                         fontsize=6, textcoords="offset points", xytext=(5, 5))
        ax4.set_xlabel("Max Drawdown (%) — closer to 0 is better")
        ax4.set_ylabel("Sharpe Ratio")
        ax4.set_title("Risk-Return Map", fontweight="bold")
        ax4.grid(True, alpha=0.2)

        # Panel 5: Win rate bars
        ax5 = fig.add_subplot(gs[2, 0])
        wr_labels = [r["label"] for r in results]
        wr_vals = [r["win_rate"] for r in results]
        bars5 = ax5.barh(wr_labels, wr_vals,
                         color=[COLORS[i % len(COLORS)] for i in range(len(results))],
                         alpha=0.8)
        ax5.axvline(50, color="gray", ls="--", lw=1)
        ax5.set_xlabel("Win Rate (%)")
        ax5.set_title("Win Rate", fontweight="bold")
        ax5.grid(True, alpha=0.2, axis="x")
        for b, v in zip(bars5, wr_vals):
            ax5.text(v + 0.5, b.get_y() + b.get_height()/2,
                     f"{v:.1f}%", va="center", fontsize=7)

        # Panel 6: Score ranking
        ax6 = fig.add_subplot(gs[2, 1])
        sc_labels = [r["label"] for r in results]
        sc_vals = [r["score"] for r in results]
        bars6 = ax6.barh(sc_labels, sc_vals,
                         color=[COLORS[i % len(COLORS)] for i in range(len(results))],
                         alpha=0.8)
        ax6.set_xlabel("Composite Score")
        ax6.set_title("Score Ranking", fontweight="bold")
        ax6.grid(True, alpha=0.2, axis="x")
        for b, v in zip(bars6, sc_vals):
            ax6.text(v + 0.5, b.get_y() + b.get_height()/2,
                     f"{v:.1f}", va="center", fontsize=7)

        plt.suptitle(
            f"{ticker}  |  Signal Pro  |  {actual_years:.1f}-Year Backtest  |  "
            f"${initial_cash:,.0f} initial\n"
            f"Best: {best['label']}  (CAGR={best['cagr']:+.1f}%  "
            f"Sharpe={best['sharpe']:.2f}  MaxDD={best['max_dd']:.1f}%)",
            fontsize=13, fontweight="bold", y=0.995)

        out1 = os.path.join(output_dir, f"{ticker}_signal_pro.png")
        fig.savefig(out1, dpi=150, bbox_inches="tight")
        plt.close()
        if verbose:
            print(f"\n  Chart 1 saved -> {out1}")

    # ── Chart 2: Full Indicator Drill-Down (8 panels) ───────────────────
    with plt.style.context("dark_background"):
        fig2 = plt.figure(figsize=(22, 36))
        gs2 = gridspec.GridSpec(8, 1, figure=fig2, hspace=0.35,
                                height_ratios=[3, 1.5, 1, 1, 1, 1, 1, 1])

        # Sequential integer index to eliminate weekend/holiday gaps
        x_idx = np.arange(len(Cl))
        date_to_idx = {d: i for i, d in enumerate(Cl.index)}
        xlim = (0, len(Cl) - 1)

        # Get buy/sell dates from best strategy trades
        buy_dates, sell_dates = [], []
        if len(best["trades"]):
            buy_dates = best["trades"][
                best["trades"]["action"] == "BUY"]["date"].tolist()
            sell_dates = best["trades"][
                best["trades"]["action"].str.contains("SELL")]["date"].tolist()

        def _safe_price(d):
            try:
                return float(Cl.loc[d]) if d in Cl.index else float(Cl.iloc[-1])
            except Exception:
                return float(Cl.iloc[-1])

        # Panel 1: Price + EMAs + Bollinger Bands + buy/sell markers
        ax = fig2.add_subplot(gs2[0])
        ax.plot(x_idx, Cl.values, color="white", lw=1.2, label="Close", zorder=3)
        ax.plot(x_idx, e20.values, color="cyan", lw=0.9, alpha=0.8, label="EMA 20")
        ax.plot(x_idx, e50.values, color="orange", lw=0.9, alpha=0.8, label="EMA 50")
        ax.plot(x_idx, e200.values, color="magenta", lw=0.9, alpha=0.8, label="EMA 200")
        ax.fill_between(x_idx, bb_lo.values, bb_hi.values,
                        color="gray", alpha=0.12, label="Bollinger (20,2)")
        ax.plot(x_idx, bb_mid.values, color="gray", lw=0.5, alpha=0.4, ls="--")
        for d in buy_dates:
            if d in date_to_idx:
                xi = date_to_idx[d]
                ax.axvline(xi, color="lime", alpha=0.35, lw=0.8)
                ax.annotate("B", (xi, _safe_price(d)), color="lime", fontsize=9,
                            fontweight="bold", textcoords="offset points", xytext=(2, 12))
        for d in sell_dates:
            if d in date_to_idx:
                xi = date_to_idx[d]
                ax.axvline(xi, color="red", alpha=0.35, lw=0.8)
                ax.annotate("S", (xi, _safe_price(d)), color="red", fontsize=9,
                            fontweight="bold", textcoords="offset points", xytext=(2, -16))
        ax.set_xlim(xlim)
        ax.set_title(f"{ticker} — Price + EMAs + Bollinger Bands  |  {best['label']}",
                     fontweight="bold")
        ax.set_ylabel("Price ($)")
        ax.legend(fontsize=7, loc="upper left", ncol=3)
        ax.grid(True, alpha=0.15)

        # Panel 2: MACD + signal + histogram
        ax = fig2.add_subplot(gs2[1])
        ax.plot(x_idx, mac.values, color="cyan", lw=1, label="MACD")
        ax.plot(x_idx, mac_sig.values, color="orange", lw=1, label="Signal")
        hist_colors = ["#00c853" if v >= 0 else "#ff1744"
                       for v in mac_hist.fillna(0)]
        ax.bar(x_idx, mac_hist.values, color=hist_colors,
               alpha=0.5, width=0.8)
        ax.axhline(0, color="gray", lw=0.5)
        ax.set_xlim(xlim)
        ax.set_title("MACD (12, 26, 9)", fontweight="bold", fontsize=10)
        ax.legend(fontsize=7)
        ax.grid(True, alpha=0.15)

        # Panel 3: RSI(14)
        ax = fig2.add_subplot(gs2[2])
        ax.plot(x_idx, r14.values, color="#ffd600", lw=1)
        ax.axhline(70, color="red", ls="--", lw=0.8, alpha=0.7)
        ax.axhline(30, color="green", ls="--", lw=0.8, alpha=0.7)
        ax.fill_between(x_idx, 30, 70, color="gray", alpha=0.08)
        ax.set_ylim(0, 100)
        ax.set_xlim(xlim)
        ax.set_title("RSI (14)", fontweight="bold", fontsize=10)
        ax.grid(True, alpha=0.15)

        # Panel 4: ADX + DI+ / DI-
        ax = fig2.add_subplot(gs2[3])
        ax.plot(x_idx, adx.values, color="white", lw=1.2, label="ADX")
        ax.plot(x_idx, pdi.values, color="lime", lw=0.8, alpha=0.8, label="+DI")
        ax.plot(x_idx, mdi.values, color="red", lw=0.8, alpha=0.8, label="-DI")
        ax.axhline(25, color="yellow", ls="--", lw=0.7, alpha=0.5,
                   label="Trend threshold")
        ax.set_xlim(xlim)
        ax.set_title("ADX + Directional Index (14)", fontweight="bold", fontsize=10)
        ax.legend(fontsize=7, loc="upper left")
        ax.grid(True, alpha=0.15)

        # Panel 5: Volume + 20-day avg
        ax = fig2.add_subplot(gs2[4])
        ax.bar(x_idx, Vo.values, color="steelblue", alpha=0.6, width=0.8)
        ax.plot(x_idx, va20.values, color="orange", lw=1, label="20-day Avg")
        ax.set_xlim(xlim)
        ax.set_title("Volume", fontweight="bold", fontsize=10)
        ax.legend(fontsize=7)
        ax.grid(True, alpha=0.15)

        # Panel 6: OBV + EMA(20)
        ax = fig2.add_subplot(gs2[5])
        ax.plot(x_idx, obv.values, color="cyan", lw=1, label="OBV")
        ax.plot(x_idx, obv_e20.values, color="orange", lw=1, label="OBV EMA(20)")
        ax.fill_between(x_idx, obv.values, obv_e20.values,
                        where=obv.values >= obv_e20.values,
                        color="green", alpha=0.15)
        ax.fill_between(x_idx, obv.values, obv_e20.values,
                        where=obv.values < obv_e20.values,
                        color="red", alpha=0.15)
        ax.set_xlim(xlim)
        ax.set_title("On-Balance Volume (OBV)", fontweight="bold", fontsize=10)
        ax.legend(fontsize=7)
        ax.grid(True, alpha=0.15)

        # Panel 7: Williams %R
        ax = fig2.add_subplot(gs2[6])
        ax.plot(x_idx, wr.values, color="magenta", lw=1)
        ax.axhline(-20, color="red", ls="--", lw=0.7, alpha=0.7)
        ax.axhline(-80, color="green", ls="--", lw=0.7, alpha=0.7)
        ax.fill_between(x_idx, -80, -20, color="gray", alpha=0.08)
        ax.set_ylim(-100, 0)
        ax.set_xlim(xlim)
        ax.set_title("Williams %R (14)", fontweight="bold", fontsize=10)
        ax.grid(True, alpha=0.15)

        # Panel 8: StochRSI K/D
        ax = fig2.add_subplot(gs2[7])
        ax.plot(x_idx, sk.values, color="cyan", lw=1, label="StochRSI K")
        ax.plot(x_idx, sd.values, color="orange", lw=1, label="StochRSI D")
        ax.axhline(80, color="red", ls="--", lw=0.7, alpha=0.7)
        ax.axhline(20, color="green", ls="--", lw=0.7, alpha=0.7)
        ax.fill_between(x_idx, 20, 80, color="gray", alpha=0.08)
        ax.set_ylim(0, 100)
        ax.set_xlim(xlim)
        ax.set_title("Stochastic RSI (14, 3, 3)", fontweight="bold", fontsize=10)
        ax.legend(fontsize=7)
        ax.grid(True, alpha=0.15)

        # Date tick labels on bottom panel (business days only, no gaps)
        tick_interval = max(1, len(x_idx) // 15)
        tick_positions = x_idx[::tick_interval]
        tick_labels = [Cl.index[i].strftime("%Y-%m") for i in tick_positions]
        ax.set_xticks(tick_positions)
        ax.set_xticklabels(tick_labels, rotation=45, ha="right", fontsize=7)
        # Hide x tick labels on all panels except the bottom one
        for panel_ax in fig2.axes[:-1]:
            panel_ax.set_xticklabels([])

        plt.suptitle(
            f"{ticker} — All Indicators + Trade Signals  |  {best['label']}\n"
            f"CAGR={best['cagr']:+.1f}%  Sharpe={best['sharpe']:.2f}  "
            f"MaxDD={best['max_dd']:.1f}%  Trades={best['n_trades']}",
            fontsize=13, fontweight="bold", y=0.995)

        out2 = os.path.join(output_dir, f"{ticker}_best_indicators.png")
        fig2.savefig(out2, dpi=150, bbox_inches="tight")
        plt.close()
        if verbose:
            print(f"  Chart 2 saved -> {out2}")


# ── PROCESS ONE TICKER ───────────────────────────────────────────────────────
def process_ticker(ticker, initial_cash, start_date, end_date, output_dir,
                   verbose=True, generate_charts=True, df=None, lean=False):
    """Run all 12 strategies on a single ticker. Returns result dict.

    Args:
        df: Optional pre-fetched OHLCV DataFrame. If provided, skips yfinance
            download (used by batch collection for bulk-download optimization).
    """

    if verbose:
        print(f"\n{'='*68}")
        print(f"  SIGNAL PRO  --  {ticker}")
        print(f"{'='*68}")

    if df is None:
        # Market-cap validation (skip when df is pre-supplied — batch mode)
        if verbose:
            print(f"\n  Validating {ticker} ...")
        try:
            info = yf.Ticker(ticker).fast_info
            mcap = getattr(info, "market_cap", None)
            if mcap and verbose:
                label = ("Wide-moat threshold passed"
                         if mcap >= 50e9 else "Below $50B (proceeding)")
                print(f"   Market Cap : ${mcap/1e9:.1f}B  {label}")
        except Exception:
            if verbose:
                print(f"   Could not fetch market cap for {ticker}")

        # Data download
        if verbose:
            print(f"\n  Downloading {ticker} ({start_date} -> {end_date}) ...")
        raw = yf.download(ticker, start=start_date, end=end_date,
                          auto_adjust=True, progress=False)

        if raw.empty or len(raw) < 252:
            print(f"  Insufficient data for {ticker}. Need >= 252 trading days. Skipping.")
            return None

        raw.columns = (raw.columns.get_level_values(0)
                       if isinstance(raw.columns, pd.MultiIndex) else raw.columns)
        df = raw[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
    else:
        # Pre-supplied df: validate minimum length
        if len(df) < 252:
            if verbose:
                print(f"  Insufficient data for {ticker}. Need >= 252 trading days. Skipping.")
            return None

    actual_years = (df.index[-1] - df.index[0]).days / 365.25

    if verbose:
        print(f"   {len(df)} trading days  "
              f"({df.index[0].date()} -> {df.index[-1].date()})  "
              f"[{actual_years:.1f} years]")
        expected_years = (pd.Timestamp(end_date) - pd.Timestamp(start_date)).days / 365.25
        if actual_years < expected_years - 1:
            print(f"   Warning: Only {actual_years:.1f} years available")

    # ── Series shortcuts ─────────────────────────────────────────────────────
    Cl = df["Close"].squeeze()
    Hi = df["High"].squeeze()
    Lo = df["Low"].squeeze()
    Vo = df["Volume"].squeeze().astype(float)

    # ── Compute indicators ───────────────────────────────────────────────────
    if verbose:
        print("\n  Computing indicators ...")

    # EMAs
    e20  = ema(Cl, 20)
    e50  = ema(Cl, 50)
    e200 = ema(Cl, 200)

    # RSI
    r14 = rsi(Cl, 14)

    # MACD
    mac, mac_sig, mac_hist = macd_lines(Cl)

    # Bollinger Bands
    bb_lo, bb_mid, bb_hi = bollinger(Cl, 20, 2)

    # Volume averages
    va20 = sma(Vo, 20)

    # ta-library indicators
    _adx    = ta.trend.ADXIndicator(Hi, Lo, Cl, window=14, fillna=False)
    adx     = _adx.adx()
    pdi     = _adx.adx_pos()
    mdi     = _adx.adx_neg()

    obv     = ta.volume.OnBalanceVolumeIndicator(Cl, Vo).on_balance_volume()
    obv_e20 = ema(obv, 20)

    wr      = ta.momentum.WilliamsRIndicator(Hi, Lo, Cl, lbp=14).williams_r()

    _srsi   = ta.momentum.StochRSIIndicator(Cl, window=14, smooth1=3, smooth2=3)
    sk      = _srsi.stochrsi_k() * 100
    sd      = _srsi.stochrsi_d() * 100

    roc21   = ta.momentum.ROCIndicator(Cl, window=21).roc()
    roc63   = ta.momentum.ROCIndicator(Cl, window=63).roc()
    roc_12_1 = (Cl.shift(21) / Cl.shift(252) - 1) * 100

    # Realized volatility
    rvol_20  = realized_vol(Cl, 20)
    rvol_60  = realized_vol(Cl, 60)
    rvol_pct = realized_vol_percentile(Cl, 21, 252)

    # Volume EMAs for S11
    vol_e10  = ema(Vo, 10)
    vol_e20  = ema(Vo, 20)

    # ── Signal definitions (12 original strategies) ──────────────────────────
    def mkdf():
        return pd.DataFrame(index=df.index, columns=["buy", "sell"], dtype=bool)

    sigs = {}

    # S1: Adaptive EMA Crossover + ADX Gate
    s = mkdf()
    e20_cross_up   = (e20 > e50) & (e20.shift(1) <= e50.shift(1))
    e20_cross_down = (e20 < e50) & (e20.shift(1) >= e50.shift(1))
    s["buy"]  = e20_cross_up & (adx > 25) & (Cl > e200) & (r14 < 65)
    s["sell"] = e20_cross_down | (adx < 18) | (r14 > 78)
    sigs["S1 EMA Cross+ADX"] = s

    # S2: Dual Momentum (Absolute + Relative Acceleration)
    s = mkdf()
    abs_mom_pos = roc_12_1 > 0
    accel       = roc63 > roc21
    s["buy"]  = abs_mom_pos & accel & (Cl > e200) & (r14 < 65)
    s["sell"] = (roc_12_1 < 0) | (e50 < e200) | (r14 > 78)
    sigs["S2 Dual Momentum"] = s

    # S3: EMA Stack + Volume Surge
    s = mkdf()
    stack_bull  = (e20 > e50) & (e50 > e200)
    price_cross = (Cl > e20) & (Cl.shift(1) <= e20.shift(1))
    vol_surge   = Vo >= 1.2 * va20
    s["buy"]  = stack_bull & price_cross & vol_surge & r14.between(38, 65)
    s["sell"] = (e20 < e50) | (r14 > 78)
    sigs["S3 EMA Stack+Volume"] = s

    # S4: RSI + Bollinger Double Oversold with Uptrend Filter
    s = mkdf()
    s["buy"]  = (Cl < bb_lo) & (r14 < 35) & (Cl > e200)
    s["sell"] = ((Cl > bb_hi) & (r14 > 65)) | (r14 > 78)
    sigs["S4 RSI+Bollinger Oversold"] = s

    # S5: Williams %R + Stochastic RSI Double Confirmation
    s = mkdf()
    wr_bounce    = (wr > -80) & (wr.shift(1) <= -80)
    sk_cross_up  = (sk > sd) & (sk.shift(1) <= sd.shift(1)) & (sk < 25)
    sk_cross_dn  = (sk < sd) & (sk.shift(1) >= sd.shift(1)) & (sk > 80)
    s["buy"]  = wr_bounce & sk_cross_up & (Cl > e200) & (adx > 15)
    s["sell"] = ((wr > -20) & (r14 > 65)) | sk_cross_dn
    sigs["S5 WillR+StochRSI"] = s

    # S6: Deep Pullback + RSI Bullish Divergence
    s = mkdf()
    price_dev    = (Cl - e200) / e200
    deep_pull    = (price_dev < -0.08) & (price_dev > -0.30)
    rsi_rising   = r14 > r14.shift(5)
    price_falling = Cl < Cl.shift(5)
    rsi_diverg   = rsi_rising & price_falling
    s["buy"]  = deep_pull & rsi_diverg & (e50 > e200)
    s["sell"] = (Cl > e200 * 1.10) | (r14 > 78) | (e50 < e200)
    sigs["S6 Deep Pull+Diverg"] = s

    # S7: OBV Accumulation + MACD Crossover
    s = mkdf()
    obv_hi20       = obv >= obv.rolling(20).max()
    obv_above_ema  = obv > obv_e20
    macd_cross_up  = (mac > mac_sig) & (mac.shift(1) <= mac_sig.shift(1))
    macd_cross_dn  = (mac < mac_sig) & (mac.shift(1) >= mac_sig.shift(1))
    s["buy"]  = obv_above_ema & obv_hi20 & macd_cross_up & (Cl > e200) & (r14 < 65)
    s["sell"] = ((obv < obv_e20) & macd_cross_dn) | (r14 > 78)
    sigs["S7 OBV+MACD"] = s

    # S8: Volume Breakout + Trend Alignment
    s = mkdf()
    vol_breakout = Vo >= 2.0 * va20
    price_hi20   = Cl > Cl.rolling(20).max().shift(1)
    full_stack   = (e20 > e50) & (e50 > e200)
    vol_dn_conf  = (Cl < e20) & (Vo >= 1.5 * va20)
    s["buy"]  = vol_breakout & price_hi20 & full_stack & r14.between(45, 70)
    s["sell"] = vol_dn_conf | (r14 > 78)
    sigs["S8 Vol Breakout+Trend"] = s

    # S9: ADX Regime Switch (Trend <-> Mean-Reversion)
    s = mkdf()
    trending   = adx > 25
    ranging    = adx < 20
    trend_buy  = trending & (e20 > e50) & (mac > mac_sig) & (r14 < 65) & (Cl > e200)
    trend_sell = trending & ((e20 < e50) | (adx < 18))
    mr_buy     = ranging & (r14 < 35) & (Cl < bb_lo) & (Cl > e200)
    mr_sell    = ranging & ((r14 > 68) | (Cl > bb_hi))
    universal_sell = (r14 > 78) | (Cl < e200 * 0.92)
    s["buy"]  = trend_buy | mr_buy
    s["sell"] = trend_sell | mr_sell | universal_sell
    sigs["S9 Regime Switch"] = s

    # S10: Four-Factor Composite (MACD + RSI + BB + Volume)
    s = mkdf()
    macd_bull  = mac > mac_sig
    rsi_range  = r14.between(35, 60)
    above_bb   = Cl > bb_mid
    vol_ok     = Vo >= 1.2 * va20
    macd_dn    = (mac < mac_sig) & (mac.shift(1) >= mac_sig.shift(1))
    s["buy"]  = macd_bull & rsi_range & above_bb & vol_ok & (Cl > e200)
    s["sell"] = (macd_dn & (r14 > 65)) | (r14 > 78)
    sigs["S10 Four-Factor"] = s

    # S11: Volatility-Managed Momentum Triple Filter
    s = mkdf()
    mom_pos   = roc63 > 0
    vol_calm  = rvol_20 < 1.5 * rvol_60
    vol_spike = rvol_20 > 2.0 * rvol_60
    vol_expanding = vol_e10 > vol_e20
    s["buy"]  = mom_pos & vol_calm & vol_expanding & (Cl > e200) & (r14 < 65)
    s["sell"] = (roc63 < 0) | vol_spike | (r14 > 78)
    sigs["S11 VolManaged Mom"] = s

    # S12: Academic Momentum + Vol Scaling
    s = mkdf()
    abs_mom    = roc_12_1 > 0
    low_vol    = rvol_pct < 0.50
    roc21_turn = (roc21 > 0) & (roc21.shift(1) <= 0)
    hi_vol     = rvol_pct > 0.90
    s["buy"]  = abs_mom & low_vol & roc21_turn & (Cl > e200)
    s["sell"] = (roc_12_1 < 0) | hi_vol | (r14 > 78)
    sigs["S12 Acad Mom+VolScale"] = s

    # ── Run backtests ────────────────────────────────────────────────────────
    if verbose:
        print(f"\n  Running 12 strategy backtests ...\n")
    # market drives the v2 cost model (KR pays a 0.20 % sell tax, TW 0.30 %).
    # Without it every market was charged US costs, which made the per-market
    # table dead code on the only path that reaches production.
    mkt = market_of(ticker)
    results = []
    for name, sig in sigs.items():
        r = backtest(df, sig, name, initial_cash, market=mkt)
        r["score"] = score(r)
        results.append(r)
        if verbose:
            pf_s = (f"{r['profit_factor']:.2f}"
                    if r["profit_factor"] not in (None, np.inf) else "inf")
            print(f"  {name:<28}  CAGR={r['cagr']:+6.1f}%  Sharpe={r['sharpe']:5.2f}  "
                  f"Sortino={r['sortino']:5.2f}  MaxDD={r['max_dd']:6.1f}%  "
                  f"WinR={r['win_rate']:5.1f}%  Trades={r['n_trades']:3d}  "
                  f"Score={r['score']:6.1f}")

    bh = buy_and_hold(df, initial_cash, market=mkt)
    if verbose:
        print(f"\n  {'Buy & Hold':<28}  CAGR={bh['cagr']:+6.1f}%  "
              f"Sharpe={bh['sharpe']:5.2f}  Sortino={bh['sortino']:5.2f}  "
              f"MaxDD={bh['max_dd']:6.1f}%")

    results.sort(key=lambda x: x["score"], reverse=True)
    best = results[0]
    if verbose:
        print(f"\n  BEST STRATEGY: {best['label']}  (score={best['score']:.1f})")

    # ── Summary table ────────────────────────────────────────────────────────
    if verbose:
        W = 130
        print("\n" + "=" * W)
        print(f"{'Strategy':<28} {'Final $':>10} {'CAGR':>7} {'Sharpe':>7} "
              f"{'Sortino':>8} {'Calmar':>7} {'MaxDD':>7} "
              f"{'WinRate':>8} {'Trades':>7} {'PF':>6} {'Score':>7}")
        print("-" * W)
        for r in results:
            pf_s = (f"{r['profit_factor']:.2f}"
                    if r["profit_factor"] not in (None, np.inf) else "  inf")
            print(f"{r['label']:<28} ${r['final_equity']:>9,.0f} "
                  f"{r['cagr']:>6.1f}%  {r['sharpe']:>6.2f}  "
                  f"{r['sortino']:>7.2f}  {r['calmar']:>6.2f}  "
                  f"{r['max_dd']:>6.1f}%  {r['win_rate']:>7.1f}%  "
                  f"{r['n_trades']:>6d}  {pf_s:>5}  {r['score']:>6.1f}")
        print("-" * W)
        print(f"{'Buy & Hold':<28} ${bh['final_equity']:>9,.0f} "
              f"{bh['cagr']:>6.1f}%  {bh['sharpe']:>6.2f}  "
              f"{bh['sortino']:>7.2f}  {bh['calmar']:>6.2f}  "
              f"{bh['max_dd']:>6.1f}%  {'N/A':>7}  {'1':>6}  {'--':>5}  {'--':>6}")
        print("=" * W)

    # ── Best strategy detail block ───────────────────────────────────────────
    if verbose:
        print(f"\n{'='*72}")
        print(f"  BEST STRATEGY -- {best['label']}")
        print(f"{'='*72}")
        print(f"  Ticker        : {ticker}")
        print(f"  Period        : {df.index[0].date()} -> {df.index[-1].date()}  "
              f"[{actual_years:.1f} years]")
        print(f"  Initial Cap   : ${initial_cash:,.0f}")
        print(f"  Final Equity  : ${best['final_equity']:,.0f}")
        print(f"  Total Return  : {best['total_ret']:+.1f}%")
        print(f"  CAGR          : {best['cagr']:+.1f}% / year")
        print(f"  Sharpe Ratio  : {best['sharpe']:.2f}")
        print(f"  Sortino Ratio : {best['sortino']:.2f}")
        print(f"  Calmar Ratio  : {best['calmar']:.2f}")
        print(f"  Max Drawdown  : {best['max_dd']:.1f}%")
        print(f"  Win Rate      : {best['win_rate']:.1f}%")
        print(f"  # Round Trips : {best['n_trades']}")
        print(f"  Avg Win       : ${best['avg_win']:,.0f}")
        print(f"  Avg Loss      : ${best['avg_loss']:,.0f}")
        pf_v = best["profit_factor"]
        print(f"  Profit Factor : {pf_v:.2f}" if pf_v != np.inf
              else "  Profit Factor : inf")
        print(f"  Expectancy    : ${best['expectancy']:,.0f} per trade")
        print(f"{'~'*72}")
        print(f"  Buy & Hold    : CAGR={bh['cagr']:+.1f}%  Sharpe={bh['sharpe']:.2f}  "
              f"Sortino={bh['sortino']:.2f}  MaxDD={bh['max_dd']:.1f}%  "
              f"Final=${bh['final_equity']:,.0f}")
        print(f"{'='*72}")

    # ── Trade log ────────────────────────────────────────────────────────────
    if verbose:
        print(f"\n{'-'*72}")
        print(f"  {best['label']} -- Full Trade Log")
        print(f"{'-'*72}")
        if len(best["trades"]):
            td = best["trades"].copy()
            td["pnl_$"]    = td["pnl"].apply(
                lambda x: f"${x:+,.0f}" if pd.notna(x) else "--")
            td["date_str"] = td["date"].dt.strftime("%Y-%m-%d")
            td["price_$"]  = td["price"].apply(lambda x: f"${x:.2f}")
            print(td[["date_str", "action", "price_$", "shares", "pnl_$"]]
                  .to_string(index=False))
        else:
            print("  No trades executed.")

    # ── CHARTS (skip when called from web) ────────────────────────────────────
    if generate_charts:
        _generate_charts(ticker, df, results, best, bh, initial_cash, output_dir,
                         Cl, e20, e50, e200, mac, mac_sig, mac_hist, r14, Vo, va20,
                         adx, pdi, mdi, bb_lo, bb_mid, bb_hi, obv, obv_e20,
                         wr, sk, sd, roc21, verbose)

    in_position = False
    entry_price = None
    entry_date  = None

    if len(best["trades"]):
        last_trade = best["trades"].iloc[-1]
        if last_trade["action"] == "BUY":
            in_position = True
            entry_price = last_trade["price"]
            entry_date  = last_trade["date"]
        elif "final" in last_trade["action"]:
            # SELL(final) is auto-close at backtest end — we're still in position
            buys_only = best["trades"][best["trades"]["action"] == "BUY"]
            if len(buys_only):
                in_position = True
                entry_price = buys_only.iloc[-1]["price"]
                entry_date  = buys_only.iloc[-1]["date"]

    best_sig   = sigs[best["label"]]
    today_buy  = bool(best_sig["buy"].iloc[-1])  if len(best_sig) else False
    today_sell = bool(best_sig["sell"].iloc[-1]) if len(best_sig) else False

    if today_buy and not in_position:
        signal_str = "BUY"
    elif today_sell and in_position:
        signal_str = "SELL"
    elif in_position:
        signal_str = "HOLD (in position)"
    else:
        signal_str = "HOLD (no position)"

    def _v(series):
        try:
            v = float(series.iloc[-1])
            return None if np.isnan(v) else v
        except Exception:
            return None

    close_v = float(Cl.iloc[-1])
    last_dt = df.index[-1]

    rsi_v   = _v(r14)
    adx_v   = _v(adx);   pdi_v = _v(pdi);    mdi_v  = _v(mdi)
    mac_v   = _v(mac);   msig_v = _v(mac_sig)
    e20_v   = _v(e20);   e50_v  = _v(e50);    e200_v = _v(e200)
    obv_v   = _v(obv);   obve_v = _v(obv_e20)
    roc21_v = _v(roc21)
    wr_v    = _v(wr)
    sk_v    = _v(sk);    sd_v   = _v(sd)

    # ── Signal duration statistics ─────────────────────────────────────
    hold_durations = []   # days in position (BUY → SELL)
    out_durations  = []   # days out of position (SELL → next BUY)
    if len(best["trades"]) >= 2:
        td = best["trades"]
        buys_td  = td[td["action"] == "BUY"]
        sells_td = td[td["action"].str.contains("SELL")]
        for i in range(min(len(buys_td), len(sells_td))):
            buy_d  = pd.Timestamp(buys_td.iloc[i]["date"])
            sell_d = pd.Timestamp(sells_td.iloc[i]["date"])
            hold_durations.append((sell_d - buy_d).days)
        for i in range(min(len(sells_td) - 1, len(buys_td) - 1)):
            sell_d    = pd.Timestamp(sells_td.iloc[i]["date"])
            next_buy  = pd.Timestamp(buys_td.iloc[i + 1]["date"])
            out_durations.append((next_buy - sell_d).days)

    avg_hold_days = np.mean(hold_durations) if hold_durations else 0
    avg_out_days  = np.mean(out_durations) if out_durations else 0

    # Current signal duration
    if in_position and entry_date is not None:
        current_signal_days = (pd.Timestamp(last_dt) - pd.Timestamp(entry_date)).days
        current_signal_type = "IN POSITION"
    elif len(best["trades"]):
        last_t = best["trades"].iloc[-1]
        if last_t["action"] != "BUY":
            current_signal_days = (pd.Timestamp(last_dt) - pd.Timestamp(last_t["date"])).days
            current_signal_type = "OUT OF POSITION"
        else:
            current_signal_days = 0
            current_signal_type = "UNKNOWN"
    else:
        current_signal_days = (df.index[-1] - df.index[0]).days
        current_signal_type = "NO TRADES"

    if verbose:
        def _rsi_label(r_v):
            if r_v is None: return ""
            if r_v < 30:    return "[oversold]"
            if r_v < 40:    return "[near oversold]"
            if r_v < 60:    return "[neutral]"
            if r_v < 70:    return "[near overbought]"
            return               "[overbought]"

        def _adx_label(a):
            if a is None: return ""
            if a < 20:    return "[weak / choppy]"
            if a < 25:    return "[developing trend]"
            return             "[strong trend]"

        print(f"\n{'='*66}")
        print(f"  TODAY'S SIGNAL  --  {ticker}  |  Best: {best['label']}")
        print(f"{'='*66}")
        print(f"  Signal   :  {signal_str}")
        print(f"  Date     :  {last_dt.date()}    Close : ${close_v:.2f}")
        print()
        print(f"  -- Indicator Snapshot -----------------------------------")
        if rsi_v is not None:
            print(f"  RSI(14)       : {rsi_v:6.1f}   {_rsi_label(rsi_v)}")
        if adx_v is not None:
            di_str = (f"   +DI {pdi_v:.1f}  /  -DI {mdi_v:.1f}"
                      if None not in (pdi_v, mdi_v) else "")
            print(f"  ADX(14)       : {adx_v:6.1f}   {_adx_label(adx_v)}{di_str}")
        if None not in (mac_v, msig_v):
            direction = "above signal [bullish]" if mac_v > msig_v \
                        else "below signal [bearish]"
            print(f"  MACD          :  {direction}")
        if None not in (e20_v, e50_v, e200_v):
            ema_state = ("aligned bullish" if e20_v > e50_v > e200_v
                         else "bearish cross" if e20_v < e50_v else "mixed")
            print(f"  EMA 20/50/200 : ${e20_v:.2f} / ${e50_v:.2f} / ${e200_v:.2f}"
                  f"   {ema_state}")
        if None not in (obv_v, obve_v):
            obv_state = ("above EMA [accumulation]" if obv_v > obve_v
                         else "below EMA [distribution]")
            print(f"  OBV vs EMA20  :  {obv_state}")
        if roc21_v is not None:
            print(f"  ROC(21)       : {roc21_v:+.2f}%")
        if wr_v is not None:
            wr_state = ("[deeply oversold]" if wr_v < -80
                        else "[oversold]" if wr_v < -50
                        else "[overbought]" if wr_v > -20
                        else "[mid-range]")
            print(f"  Williams %%R   : {wr_v:6.1f}   {wr_state}")
        if None not in (sk_v, sd_v):
            cross = "K > D" if sk_v > sd_v else "K < D"
            print(f"  StochRSI K/D  : {sk_v:.1f} / {sd_v:.1f}   [{cross}]")
        print()
        print(f"  -- Position Status --------------------------------------")
        if in_position and entry_price is not None and entry_date is not None:
            days_held  = (pd.Timestamp(last_dt) - pd.Timestamp(entry_date)).days
            qty        = int(initial_cash // (entry_price * (1 + COMMISSION)))
            unreal_pnl = (close_v - entry_price) * qty
            unreal_pct = (close_v / entry_price - 1) * 100
            print(f"  In position since : {pd.Timestamp(entry_date).date()}")
            print(f"  Entry Price       : ${entry_price:.2f}")
            print(f"  Days Held         : {days_held}")
            print(f"  Unrealized P&L    : ${unreal_pnl:+,.0f}  ({unreal_pct:+.1f}%)")
        else:
            print(f"  Not currently in a position.")
        print()
        print(f"  -- Signal Duration Stats --------------------------------")
        print(f"  Avg holding period  : {avg_hold_days:.0f} days")
        print(f"  Avg time out        : {avg_out_days:.0f} days")
        if hold_durations:
            print(f"  Shortest hold       : {min(hold_durations)} days")
            print(f"  Longest hold        : {max(hold_durations)} days")
        print(f"  Current signal      : {current_signal_type}  ({current_signal_days} days)")
        print(f"{'='*66}")

    # ── Indicator snapshot (current values for web) ──────────────────────
    indicator_snapshot = {
        "rsi": rsi_v,
        "adx": adx_v, "pdi": pdi_v, "mdi": mdi_v,
        "macd": mac_v, "macd_signal": msig_v,
        "macd_direction": ("bullish" if mac_v is not None and msig_v is not None
                           and mac_v > msig_v else "bearish"),
        "ema20": e20_v, "ema50": e50_v, "ema200": e200_v,
        "ema_state": ("aligned bullish"
                      if e20_v and e50_v and e200_v and e20_v > e50_v > e200_v
                      else "bearish cross" if e20_v and e50_v and e20_v < e50_v
                      else "mixed"),
        "obv_above_ema": (obv_v is not None and obve_v is not None
                          and obv_v > obve_v),
        "roc21": roc21_v,
        "williams_r": wr_v,
        "stochrsi_k": sk_v, "stochrsi_d": sd_v,
    }

    # ── Indicator time-series (for Plotly.js charts) ─────────────────────
    def _safe_list(s):
        return [None if np.isnan(v) else float(v) for v in s.values]

    if lean:
        indicators = {}
    else:
        indicators = {
            "dates": [d.strftime("%Y-%m-%d") for d in df.index],
            "close": [float(v) for v in Cl.values],
            "ema20": _safe_list(e20), "ema50": _safe_list(e50),
            "ema200": _safe_list(e200),
            # v3 trend display lines (lib/trend_state.py uses the same SMAs)
            "sma20": _safe_list(Cl.rolling(20).mean()),
            "sma120": _safe_list(Cl.rolling(120).mean()),
            "bb_upper": _safe_list(bb_hi), "bb_mid": _safe_list(bb_mid),
            "bb_lower": _safe_list(bb_lo),
            "macd": _safe_list(mac), "macd_signal": _safe_list(mac_sig),
            "macd_hist": _safe_list(mac_hist),
            "rsi": _safe_list(r14),
            "volume": [float(v) for v in Vo.values],
            "volume_avg": _safe_list(va20),
            "adx": _safe_list(adx), "pdi": _safe_list(pdi),
            "mdi": _safe_list(mdi),
            "obv": [float(v) for v in obv.values],
            "obv_ema": _safe_list(obv_e20),
            "williams_r": _safe_list(wr),
            "stochrsi_k": _safe_list(sk), "stochrsi_d": _safe_list(sd),
            # Strategy-specific indicators (ROC, Realized Vol, Vol EMA)
            "roc21": _safe_list(roc21),
            "roc63": _safe_list(roc63),
            "roc_12_1": _safe_list(roc_12_1),
            "rvol20": _safe_list(rvol_20),
            "rvol60": _safe_list(rvol_60),
            "rvol_pct": _safe_list(rvol_pct),
            "vol_ema10": _safe_list(vol_e10),
        }

    return dict(
        ticker=ticker,
        df=df,
        results=results,
        bh=bh,
        best=best,
        sigs=sigs,
        signal=signal_str,
        close=close_v,
        last_date=last_dt,
        actual_years=actual_years,
        indicator_snapshot=indicator_snapshot,
        indicators=indicators,
        signal_duration={
            "avg_hold_days": avg_hold_days,
            "avg_out_days": avg_out_days,
            "min_hold_days": min(hold_durations) if hold_durations else 0,
            "max_hold_days": max(hold_durations) if hold_durations else 0,
            "current_signal_days": current_signal_days,
            "current_signal_type": current_signal_type,
            "hold_durations": hold_durations,
            "out_durations": out_durations,
        },
    )


# ── CROSS-TICKER COMPARISON CHART (batch mode) ──────────────────────────────
def generate_cross_ticker_chart(all_results, output_dir, initial_cash,
                                expected_years=5):
    """Generate a 6-panel cross-ticker comparison chart."""
    n_tickers = len(all_results)
    if n_tickers < 2:
        return

    tickers_list = [r["ticker"] for r in all_results]
    best_labels  = [r["best"]["label"] for r in all_results]
    best_cagrs   = [r["best"]["cagr"] for r in all_results]
    bh_cagrs     = [r["bh"]["cagr"] for r in all_results]
    best_sharpes = [r["best"]["sharpe"] for r in all_results]
    best_sortinos = [r["best"]["sortino"] for r in all_results]
    best_max_dds = [r["best"]["max_dd"] for r in all_results]
    best_win_rates = [r["best"]["win_rate"] for r in all_results]

    fig = plt.figure(figsize=(24, 28))
    gs  = gridspec.GridSpec(3, 2, figure=fig, hspace=0.40, wspace=0.30)

    COLORS = list(plt.cm.tab10.colors) + list(plt.cm.Set2.colors)

    # Panel 1: CAGR comparison (best strategy vs buy & hold)
    ax1 = fig.add_subplot(gs[0, 0])
    x = np.arange(n_tickers)
    w = 0.35
    bars_best = ax1.barh(x + w/2, best_cagrs, w, label="Best Strategy",
                         color="royalblue", alpha=0.8)
    bars_bh   = ax1.barh(x - w/2, bh_cagrs, w, label="Buy & Hold",
                         color="dimgray", alpha=0.6)
    ax1.set_yticks(x)
    ax1.set_yticklabels([f"{t}\n{bl}" for t, bl in zip(tickers_list, best_labels)],
                        fontsize=8)
    ax1.set_xlabel("CAGR (%)")
    ax1.set_title("Best Strategy vs Buy & Hold CAGR", fontweight="bold")
    ax1.legend(fontsize=9)
    ax1.grid(True, alpha=0.25, axis="x")
    for b, v in zip(bars_best, best_cagrs):
        ax1.text(v + 0.3, b.get_y() + b.get_height()/2,
                 f"{v:.1f}%", va="center", fontsize=8)

    # Panel 2: Normalized equity curves overlaid
    ax2 = fig.add_subplot(gs[0, 1])
    for i, r in enumerate(all_results):
        eq = r["best"]["equity"]
        eq_norm = eq / eq.iloc[0] * 100
        ax2.plot(eq_norm.index, eq_norm.values,
                 color=COLORS[i % len(COLORS)], lw=1.8,
                 label=f"{r['ticker']} ({r['best']['label']})")
    ax2.axhline(100, color="gray", ls="--", lw=0.8)
    ax2.set_ylabel("Normalized Value (100 = start)")
    ax2.set_title("Best Strategy Equity Curves (normalized)", fontweight="bold")
    ax2.legend(fontsize=7, loc="upper left")
    ax2.grid(True, alpha=0.25)

    # Panel 3: Sharpe comparison
    ax3 = fig.add_subplot(gs[1, 0])
    bars3 = ax3.barh(tickers_list, best_sharpes,
                     color=[COLORS[i % len(COLORS)] for i in range(n_tickers)],
                     alpha=0.8)
    ax3.set_xlabel("Sharpe Ratio")
    ax3.set_title("Sharpe Ratio (Best Strategy)", fontweight="bold")
    for b, v in zip(bars3, best_sharpes):
        ax3.text(v + 0.02, b.get_y() + b.get_height()/2,
                 f"{v:.2f}", va="center", fontsize=9)
    ax3.grid(True, alpha=0.25, axis="x")

    # Panel 4: Max drawdown comparison
    ax4 = fig.add_subplot(gs[1, 1])
    bars4 = ax4.barh(tickers_list, best_max_dds,
                     color=[COLORS[i % len(COLORS)] for i in range(n_tickers)],
                     alpha=0.8)
    ax4.set_xlabel("Max Drawdown (%)")
    ax4.set_title("Max Drawdown (Best Strategy)", fontweight="bold")
    ax4.axvline(-35, color="red", ls="--", lw=1, alpha=0.5, label="Limit (-35%)")
    for b, v in zip(bars4, best_max_dds):
        ax4.text(v - 0.5, b.get_y() + b.get_height()/2,
                 f"{v:.1f}%", va="center", ha="right", fontsize=9)
    ax4.legend(fontsize=9)
    ax4.grid(True, alpha=0.25, axis="x")

    # Panel 5: Win rate comparison
    ax5 = fig.add_subplot(gs[2, 0])
    bars5 = ax5.barh(tickers_list, best_win_rates,
                     color=[COLORS[i % len(COLORS)] for i in range(n_tickers)],
                     alpha=0.8)
    ax5.axvline(50, color="gray", ls="--", lw=1)
    ax5.set_xlabel("Win Rate (%)")
    ax5.set_title("Win Rate (Best Strategy)", fontweight="bold")
    for b, v in zip(bars5, best_win_rates):
        ax5.text(v + 0.5, b.get_y() + b.get_height()/2,
                 f"{v:.1f}%", va="center", fontsize=9)
    ax5.grid(True, alpha=0.25, axis="x")

    # Panel 6: Strategy frequency (which strategy wins most)
    ax6 = fig.add_subplot(gs[2, 1])
    from collections import Counter
    freq = Counter(best_labels)
    strat_names = list(freq.keys())
    strat_counts = list(freq.values())
    bars6 = ax6.barh(strat_names, strat_counts,
                     color=[COLORS[i % len(COLORS)] for i in range(len(strat_names))],
                     alpha=0.8)
    ax6.set_xlabel("# Tickers Won")
    ax6.set_title("Strategy Frequency\n(how often each wins)", fontweight="bold")
    for b, v in zip(bars6, strat_counts):
        ax6.text(v + 0.1, b.get_y() + b.get_height()/2,
                 f"{v}", va="center", fontsize=10)
    ax6.grid(True, alpha=0.25, axis="x")

    plt.suptitle(
        f"Cross-Ticker Comparison  |  {len(all_results)} Tickers  |  Signal Pro\n"
        f"${initial_cash:,.0f} initial  |  {expected_years:.0f}-year backtest",
        fontsize=14, fontweight="bold", y=0.995)

    out = os.path.join(output_dir, "batch_cross_ticker_comparison.png")
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"\n  Cross-ticker chart saved -> {out}")


# ── MAIN ─────────────────────────────────────────────────────────────────────
def main(tickers, initial_cash, start_date, end_date, output_dir,
         batch_mode=False):
    """Run signal_pro on a list of tickers.  Returns list of result dicts."""
    all_results = []

    for ticker in tickers:
        result = process_ticker(
            ticker=ticker,
            initial_cash=initial_cash,
            start_date=start_date,
            end_date=end_date,
            output_dir=output_dir,
            verbose=True,
        )
        if result is not None:
            all_results.append(result)

    # Batch mode: cross-ticker comparison
    if batch_mode and len(all_results) > 1:
        print(f"\n{'='*68}")
        print(f"  CROSS-TICKER COMPARISON  ({len(all_results)} tickers)")
        print(f"{'='*68}")

        W = 100
        print(f"\n{'Ticker':<8} {'Best Strategy':<28} {'CAGR':>7} {'Sharpe':>7} "
              f"{'Sortino':>8} {'MaxDD':>7} {'WinRate':>8} {'Signal':<20}")
        print("-" * W)
        for r in all_results:
            b = r["best"]
            print(f"{r['ticker']:<8} {b['label']:<28} {b['cagr']:>6.1f}%  "
                  f"{b['sharpe']:>6.2f}  {b['sortino']:>7.2f}  "
                  f"{b['max_dd']:>6.1f}%  {b['win_rate']:>7.1f}%  "
                  f"{r['signal']:<20}")
        print("-" * W)

        expected_years = (pd.Timestamp(end_date) - pd.Timestamp(start_date)).days / 365.25
        generate_cross_ticker_chart(all_results, output_dir, initial_cash,
                                    expected_years)

    print(f"\nDone. Charts saved to {output_dir}/")
    return all_results

