"""Technical signal v3 (per-market) backtest — implements research/results/technical_v3_prereg.md.

Weekly (Friday) panels, wide DataFrames indexed by week-end date, columns = tickers:
  px      close (split-adjusted)           high    weekly high
  tr      total-return index               turn    weekly traded value
  member  bool, index member this week     flow    20d net flow value / mcap (KR/TW; NaN if none)
Signals use data up to Friday t; positions earn week t+1 (stated simplification).

States: +1 BUY (entered and held), 0 NEUTRAL, -1 SELL (exit condition true).
A name enters on a BUY condition, is held until its SELL condition, then is flat.
Long only, equal weight over held names; costs = round trip from costs.py + slippage.

Pure functions on pandas/numpy so the run can happen wherever the data lives (TY's Mac).
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

try:  # repo layout
    from research.harness.costs import ROUND_TRIP_COST
except Exception:  # pragma: no cover - standalone copy on the Mac
    ROUND_TRIP_COST = {"US": 0.0020, "KR": 0.0040, "TW": 0.0050}

SLIPPAGE_PER_SIDE = {"US": 0.0010, "KR": 0.0015, "TW": 0.0015}
WEEKS = {20: 4, 50: 10, 60: 12, 120: 24, 200: 40}
SPLITS = {"TRAIN": ("2010-01-01", "2018-12-31"),
          "VAL": ("2019-01-01", "2022-12-31"),
          "TEST": ("2023-01-01", "2026-11-30")}
N_TRIALS_CUMULATIVE = 152


@dataclass(frozen=True)
class Config:
    market: str
    rank: str                 # "mom12_1" | "mom12_3" | "hi52"
    cut: float                # 0.20 / 0.30 (top share of members)
    ma_days: int              # trend MA in trading days (mapped to weeks)
    vol_confirm: bool = False
    flow_confirm: bool = False
    overheat: bool = False    # KR: exclude top 10% 1-month return
    limit_up: bool = False    # TW: skip entry after a +9.5% weekly high vs prior close
    sell_ratio: float | None = None  # TW: exit when close/52w high < this

    def name(self) -> str:
        bits = [self.market, self.rank, f"top{int(self.cut*100)}", f"ma{self.ma_days}"]
        bits += [b for b, on in (("vol", self.vol_confirm), ("flow", self.flow_confirm),
                                 ("ovh", self.overheat), ("lim", self.limit_up)) if on]
        return "-".join(bits)


def grid(market: str) -> list[Config]:
    """The pre-registered grid: US 16, KR 64, TW 32."""
    cuts, vols = (0.20, 0.30), (False, True)
    if market == "US":
        return [Config("US", "mom12_1", c, m, v) for c, m, v in itertools.product(cuts, (20, 50, 120, 200), vols)]
    if market == "KR":
        return [Config("KR", "mom12_3", c, m, v, f, o) for c, m, v, f, o in
                itertools.product(cuts, (20, 60, 120, 200), vols, (False, True), (False, True))]
    if market == "TW":
        return [Config("TW", "hi52", c, m, v, f, limit_up=True, sell_ratio=0.80) for c, m, v, f in
                itertools.product(cuts, (20, 60, 120, 200), vols, (False, True))]
    raise ValueError(market)


def common_baseline(market: str) -> Config:
    return Config(market, "mom12_1", 0.20, 200)


# ---------------------------------------------------------------- indicators
def rank_indicator(cfg: Config, px: pd.DataFrame, high: pd.DataFrame) -> pd.DataFrame:
    if cfg.rank == "mom12_1":      # t-52w .. t-4w
        return px.shift(4) / px.shift(52) - 1
    if cfg.rank == "mom12_3":      # t-52w .. t-9w (skip ~2 months)
        return px.shift(9) / px.shift(52) - 1
    if cfg.rank == "hi52":
        return px / high.rolling(52, min_periods=40).max()
    raise ValueError(cfg.rank)


def pct_rank(x: pd.DataFrame, member: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional percentile (1 = best) among this week's members."""
    return x.where(member).rank(axis=1, pct=True)


def conditions(cfg: Config, d: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    px, high, member = d["px"], d["high"], d["member"].astype(bool)
    score = pct_rank(rank_indicator(cfg, px, high), member)
    ma = px.rolling(WEEKS[cfg.ma_days], min_periods=WEEKS[cfg.ma_days]).mean()
    trend = px > ma
    buy = member & (score >= 1 - cfg.cut) & trend
    if cfg.vol_confirm:
        t = d["turn"]
        buy &= t.rolling(4).mean() >= t.rolling(12).mean()
    if cfg.flow_confirm:
        buy &= d["flow"] > 0
    if cfg.overheat:
        r1 = px / px.shift(4) - 1
        buy &= ~(pct_rank(r1, member) > 0.90)
    if cfg.limit_up:
        buy &= ~(high / px.shift(1) >= 1.095)
    sell = (~trend) | (score < 0.50) | (~member)
    if cfg.sell_ratio is not None:
        sell |= (px / high.rolling(52, min_periods=40).max()) < cfg.sell_ratio
    return buy.fillna(False), sell.fillna(True), score


def states(buy: pd.DataFrame, sell: pd.DataFrame) -> pd.DataFrame:
    """Hysteresis: enter on buy, hold until sell. Returns held (bool) per week."""
    b, s = buy.to_numpy(), sell.to_numpy()
    held = np.zeros_like(b, dtype=bool)
    cur = np.zeros(b.shape[1], dtype=bool)
    for i in range(b.shape[0]):
        cur = np.where(cur, ~s[i], b[i] & ~s[i])
        held[i] = cur
    return pd.DataFrame(held, index=buy.index, columns=buy.columns)


# ---------------------------------------------------------------- books
def book_returns(held: pd.DataFrame, tr: pd.DataFrame, market: str) -> pd.Series:
    """Equal-weight weekly net return earned in week t+1 by names held at t."""
    fwd = tr.shift(-1) / tr - 1
    h = held.astype(float)
    w = h.div(h.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0)
    gross = (w * fwd.fillna(0.0)).sum(axis=1)
    side = ROUND_TRIP_COST[market] / 2 + SLIPPAGE_PER_SIDE[market]
    turnover = w.diff().abs().sum(axis=1).fillna(w.sum(axis=1))
    return (gross - turnover * side).where(held.sum(axis=1) > 0, 0.0).iloc[:-1]


def trades(held: pd.DataFrame) -> list[tuple[int, int]]:
    """(entry_row, exit_row) for every holding spell, exit exclusive."""
    h = held.to_numpy()
    out = []
    for j in range(h.shape[1]):
        col = np.concatenate([[False], h[:, j], [False]]).astype(int)
        starts = np.flatnonzero(np.diff(col) == 1)
        ends = np.flatnonzero(np.diff(col) == -1)
        out += list(zip(starts, ends))
    return out


def random_held(held: pd.DataFrame, member: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Size- and duration-matched random book: each real spell is replaced by a
    random member at the same entry week, held for the same number of weeks."""
    rng = np.random.default_rng(seed)
    m = member.fillna(False).to_numpy().astype(bool)
    out = np.zeros(held.shape, dtype=np.int32)   # counts: a name drawn twice gets double weight
    for a, b in trades(held):
        pool = np.flatnonzero(m[a] & (out[a] == 0))
        if not len(pool):
            pool = np.flatnonzero(m[a])
        if len(pool):
            out[a:b, rng.choice(pool)] += 1
    return pd.DataFrame(out, index=held.index, columns=held.columns)


# ---------------------------------------------------------------- statistics
PPY = 52  # periods per year; the monthly runner sets 12


def ann_excess(ex: pd.Series, ppy: int | None = None) -> float:
    return float(ex.mean() * (ppy or PPY))


def ir(ex: pd.Series, ppy: int | None = None) -> float:
    sd = ex.std(ddof=1)
    return float(ex.mean() / sd * math.sqrt(ppy or PPY)) if sd and sd > 0 else float("nan")


def block_bootstrap_ci(ex: pd.Series, block: int = 12, n: int = 2000, seed: int = 0,
                       ppy: int | None = None) -> tuple[float, float]:
    x = ex.dropna().to_numpy()
    if len(x) < block * 2:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    nb = math.ceil(len(x) / block)
    starts = len(x) - block + 1
    means = [np.concatenate([x[s:s + block] for s in rng.integers(0, starts, nb)])[:len(x)].mean() * (ppy or PPY)
             for _ in range(n)]
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def deflated_sharpe(ex: pd.Series, n_trials: int = N_TRIALS_CUMULATIVE, sr_var: float | None = None) -> float:
    """Bailey & Lopez de Prado (2014) DSR on weekly excess returns.
    sr_var = variance of trial Sharpes (weekly); if None, assume 1/T (null-only spread)."""
    from scipy.stats import norm, skew, kurtosis
    x = ex.dropna().to_numpy()
    T = len(x)
    if T < 30 or x.std(ddof=1) == 0:
        return float("nan")
    sr = x.mean() / x.std(ddof=1)
    v = sr_var if sr_var is not None else 1.0 / T
    g = 0.5772156649
    sr0 = math.sqrt(v) * ((1 - g) * norm.ppf(1 - 1 / n_trials) + g * norm.ppf(1 - 1 / (n_trials * math.e)))
    g3, g4 = skew(x), kurtosis(x, fisher=False)
    den = math.sqrt(max(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2, 1e-12))
    return float(norm.cdf((sr - sr0) * math.sqrt(T - 1) / den))


def regime_excess(ex: pd.Series, regime: pd.Series, ppy: int | None = None) -> dict:
    r = regime.reindex(ex.index, method="ffill")
    return {k: ann_excess(ex[r == k], ppy) for k in ("rising", "falling", "flat") if (r == k).any()}


# ---------------------------------------------------------------- runner
def evaluate(cfg: Config, d: dict, seeds: int = 50, period: tuple[str, str] | None = None) -> dict:
    buy, sell, _ = conditions(cfg, d)
    held = states(buy, sell)
    model = book_returns(held, d["tr"], cfg.market)
    rnd = pd.concat([book_returns(random_held(held, d["member"], s), d["tr"], cfg.market)
                     for s in range(seeds)], axis=1).mean(axis=1)
    ex = model - rnd
    if period:
        ex, model = ex.loc[period[0]:period[1]], model.loc[period[0]:period[1]]
    lo, hi = block_bootstrap_ci(ex)
    return {"config": cfg.name(), **asdict(cfg), "weeks": len(ex),
            "avg_names": float(held.loc[ex.index].sum(axis=1).mean()) if len(ex) else 0.0,
            "model_ann": ann_excess(model), "excess_ann": ann_excess(ex), "ci_lo": lo, "ci_hi": hi,
            "ir": ir(ex), "dsr": deflated_sharpe(ex), "_excess": ex}


def choose_on_train(market: str, d: dict, seeds: int = 20) -> tuple[Config, pd.DataFrame]:
    """Highest TRAIN IR vs random; within 1 SE of the best, prefer fewer indicators."""
    rows = []
    for cfg in grid(market):
        r = evaluate(cfg, d, seeds=seeds, period=SPLITS["TRAIN"])
        r["n_ind"] = 2 + cfg.vol_confirm + cfg.flow_confirm + cfg.overheat
        r["se_ir"] = 1 / math.sqrt(max(r["weeks"] / 52, 1))
        rows.append(r)
    tab = pd.DataFrame(rows).drop(columns="_excess")
    best = tab["ir"].max()
    near = tab[tab["ir"] >= best - tab.loc[tab["ir"].idxmax(), "se_ir"]]
    pick = near.sort_values(["n_ind", "ir"], ascending=[True, False]).iloc[0]
    cfg = next(c for c in grid(market) if c.name() == pick["config"])
    return cfg, tab.sort_values("ir", ascending=False)
