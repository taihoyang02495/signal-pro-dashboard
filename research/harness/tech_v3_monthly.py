"""Technical v3 — MONTHLY run on data already on TY's Mac (prereg amendment A1).

Implements research/results/technical_v3_prereg.md as amended by A1
(technical_v3_prereg_A1_monthly.md): month-end signals, positions held the
next month, Bloomberg month-end panel + Naver KR / TWSE T86 daily flows.

  /usr/bin/python3 tech_v3_monthly.py --bbg ~/Documents/INVESTMENTS/signal-pro/bbg-hist/panel \
      --flows ~/Documents/INVESTMENTS/signal-pro/flows --out ~/Documents/INVESTMENTS/signal-pro/tech_v3_results

Stages: TRAIN choice per market (grid), then VAL and TEST for the chosen config and
for COMMON. TEST is computed once and written with everything else; do not re-run
with changed settings after reading it (log any re-run in retro/trials.csv).
"""
from __future__ import annotations

import argparse
import glob
import gzip
import itertools
import json
import math
import os
import sys
from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tech_v3 as T  # noqa: E402  (same folder on the Mac and in research/harness)

T.PPY = 12
SPLITS = T.SPLITS
MA_MONTHS = (2, 3, 6, 10)   # ~40d, 60d, 120d, 200d (20d has no monthly equivalent)
N_TRIALS = 152              # as registered: 112 grid + >=40 earlier technical trials
SEEDS = 50


@dataclass(frozen=True)
class MConfig:
    market: str
    rank: str          # mom12_1 | mom12_3 | hi52
    cut: float
    ma: int            # months
    vol: bool = False
    flow: bool = False
    overheat: bool = False
    sell_ratio: float | None = None

    def name(self):
        b = [self.market, self.rank, f"top{int(self.cut*100)}", f"ma{self.ma}m" if self.ma else "notrend"]
        b += [k for k, on in (("vol", self.vol), ("flow", self.flow), ("ovh", self.overheat)) if on]
        return "-".join(b)

    @property
    def n_ind(self):
        return 1 + (self.ma > 0) + self.vol + self.flow + self.overheat


def grid(m):
    c, v = (0.20, 0.30), (False, True)
    if m == "US":
        return [MConfig("US", "mom12_1", a, b, d) for a, b, d in itertools.product(c, MA_MONTHS, v)]
    if m == "KR":
        return [MConfig("KR", "mom12_3", a, b, d, f, o) for a, b, d, f, o in
                itertools.product(c, MA_MONTHS, v, v, v)]
    return [MConfig("TW", "hi52", a, b, d, f, sell_ratio=0.80) for a, b, d, f in itertools.product(c, MA_MONTHS, v, v)]


def grid_us_b1():
    """Amendment B1 (US only, 2026-12-08): 5 rank signals x trend filter on/off, top 20%."""
    return [MConfig("US", r, 0.20, ma) for r in ("mom12_1", "mom6_1", "hi52", "rev1", "ma_dist")
            for ma in (0, 10)]


GRIDS = {"A1": grid, "B1": lambda m: grid_us_b1()}


def common(m):
    return MConfig(m, "mom12_1", 0.20, 10)


# ------------------------------------------------------------------ loading
def wide(panel: pd.DataFrame, field: str) -> pd.DataFrame:
    x = panel[panel["field"] == field]
    w = x.pivot_table(index="date", columns="ticker", values="value", aggfunc="last")
    w.index = pd.to_datetime(w.index)
    return w.sort_index()


def _dates(s: pd.Series) -> pd.Series:
    s = s.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    if s.str.fullmatch(r"\d{8}").all():
        return pd.to_datetime(s, format="%Y%m%d")
    return pd.to_datetime(s)


def load_market(m: str, bbg: str, flows: str) -> dict:
    p = pd.read_csv(os.path.join(bbg, f"{m}_M.csv"))
    px, tr = wide(p, "PX_LAST"), wide(p, "TOT_RETURN_INDEX_GROSS_DVDS")
    turn, mcap = wide(p, "TURNOVER"), wide(p, "CUR_MKT_CAP")
    idx = tr.index
    cols = tr.columns
    px, turn, mcap = (f.reindex(index=idx, columns=cols) for f in (px, turn, mcap))

    # membership at each month end (applies to the next month's holding)
    if m == "TW":
        mm = pd.read_csv(os.path.join(bbg, "tw_top150_monthly.csv"), dtype={"ticker": str, "date": str})
        mm["date"] = pd.to_datetime(mm["date"].astype(str))
        mm["t"] = mm["ticker"]
    else:
        # a row in the month = member (as fs_panel.py); SPX weights come back as a constant ~0 sentinel
        mm = pd.read_csv(os.path.join(bbg, "members_monthly.csv"), dtype={"ticker": str, "date": str})
        mm = mm[mm["index"] == {"US": "SPX", "KR": "KOSPI2"}[m]]
        mm["date"] = pd.to_datetime(mm["date"].astype(str))
        mm["t"] = mm["ticker"].astype(str) + " Equity"
    member = pd.DataFrame(False, index=idx, columns=cols)
    for d, g in mm.groupby("date"):
        dd = idx[idx.get_indexer([d], method="nearest")[0]]
        keep = [t for t in g["t"] if t in member.columns]
        member.loc[dd, keep] = True

    flow = pd.DataFrame(np.nan, index=idx, columns=cols)
    if m == "KR":
        for f in glob.glob(os.path.join(flows, "kr", "*.csv")):
            code = os.path.basename(f)[:-4]
            tk = f"{code} KP Equity"
            if code.startswith("_") or tk not in cols:
                continue
            d = pd.read_csv(f, dtype={"date": str})
            need = {"date", "close", "foreign_net_qty", "organ_net_qty"}
            if not need <= set(d.columns):
                raise SystemExit(f"{f}: missing columns {need - set(d.columns)}")
            d["date"] = _dates(d["date"])
            for c in ("close", "foreign_net_qty", "organ_net_qty"):
                d[c] = pd.to_numeric(d[c], errors="coerce")
            d = d[d["date"] <= "2026-12-04"].set_index("date").sort_index()
            val = ((d["foreign_net_qty"] + d["organ_net_qty"]) * d["close"]).shift(1)   # KRW; lag 1 session (published after close)
            s = val.rolling(20, min_periods=15).sum().resample("ME").last()
            flow[tk] = s.reindex(idx, method="nearest", tolerance=pd.Timedelta("5D"))
    elif m == "TW":
        parts = []
        for f in sorted(glob.glob(os.path.join(flows, "tw", "**", "*.csv.gz"), recursive=True)):
            with gzip.open(f, "rt") as fh:
                parts.append(pd.read_csv(fh, dtype={"code": str, "date": str}))
        if parts:
            d = pd.concat(parts)
            d["date"] = _dates(d["date"])
            d["tk"] = d["code"].str.strip() + " TT Equity"
            d = d[d["tk"].isin(cols)]
            d["net"] = pd.to_numeric(d["foreign_net"], errors="coerce").fillna(0) + \
                pd.to_numeric(d["trust_net"], errors="coerce").fillna(0)
            q = d.pivot_table(index="date", columns="tk", values="net", aggfunc="sum").sort_index().shift(1)   # lag 1 session
            s = q.rolling(20, min_periods=15).sum().resample("ME").last()   # sign only is used
            flow.update(s.reindex(idx, method="nearest", tolerance=pd.Timedelta("5D")))
    return {"px": px, "tr": tr, "turn": turn, "mcap": mcap, "member": member, "flow": flow}


def regime_series(bbg: str) -> pd.Series:
    mac = pd.read_csv(os.path.join(bbg, "macro_monthly.csv"))
    y = mac[(mac["series"] == "USGG10YR Index") & (mac["field"] == "PX_LAST")].copy()
    y["date"] = pd.to_datetime(y["date"])
    y = y.set_index("date")["value"].sort_index()
    ch = y.diff(6)
    sd = ch.rolling(60, min_periods=24).std()          # only data known at t
    z = ch / sd
    return pd.Series(np.where(z > 0.75, "rising", np.where(z < -0.75, "falling", "flat")), index=y.index)


# ------------------------------------------------------------------ signals
def conditions(cfg: MConfig, d: dict):
    px, tr, member = d["px"], d["tr"], d["member"]
    if cfg.rank == "mom12_1":
        x = tr.shift(1) / tr.shift(12) - 1
    elif cfg.rank == "mom6_1":
        x = tr.shift(1) / tr.shift(6) - 1
    elif cfg.rank == "rev1":                               # short-term reversal: last month's losers
        x = -(tr / tr.shift(1) - 1)
    elif cfg.rank == "ma_dist":                            # distance above the 10-month average
        x = px / px.rolling(10, min_periods=10).mean() - 1
    elif cfg.rank == "mom12_3":
        x = tr.shift(2) / tr.shift(12) - 1
    else:
        x = px / px.rolling(12, min_periods=10).max()      # month-end closes, no intramonth highs
    score = T.pct_rank(x, member)
    trend = px > px.rolling(cfg.ma, min_periods=cfg.ma).mean() if cfg.ma else pd.DataFrame(True, index=px.index, columns=px.columns)
    buy = member & (score >= 1 - cfg.cut) & trend
    if cfg.vol:
        buy &= d["turn"] >= d["turn"].rolling(3).mean().shift(1)
    if cfg.flow:
        buy &= d["flow"] > 0
    if cfg.overheat:
        buy &= ~(T.pct_rank(tr / tr.shift(1) - 1, member) > 0.90)
    sell = (~trend) | (score < 0.50) | (~member)
    if cfg.sell_ratio is not None:
        sell |= (px / px.rolling(12, min_periods=10).max()) < cfg.sell_ratio
    return buy.fillna(False), sell.fillna(True)


def run(cfg: MConfig, d: dict, seeds: int, period):
    buy, sell = conditions(cfg, d)
    held = T.states(buy, sell)
    model = T.book_returns(held, d["tr"], cfg.market)
    rnd = pd.concat([T.book_returns(T.random_held(held, d["member"], s), d["tr"], cfg.market)
                     for s in range(seeds)], axis=1)
    ex = (model - rnd.mean(axis=1)).loc[period[0]:period[1]]
    rnd_p = rnd.loc[period[0]:period[1]]
    pct = float((rnd_p.mean() < model.loc[period[0]:period[1]].mean()).mean())   # model vs random-seed distribution
    lo, hi = T.block_bootstrap_ci(ex, block=3, ppy=12)
    return {"config": cfg.name(), **asdict(cfg), "n_ind": cfg.n_ind, "months": len(ex),
            "avg_names": float(held.loc[ex.index].sum(axis=1).mean()) if len(ex) else 0.0,
            "model_ann": T.ann_excess(model.loc[period[0]:period[1]]), "excess_ann": T.ann_excess(ex),
            "ci_lo": lo, "ci_hi": hi, "ir": T.ir(ex), "dsr": T.deflated_sharpe(ex, N_TRIALS),
            "pct_vs_random": pct}, ex, model


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbg", required=True)
    ap.add_argument("--flows", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--markets", default="US,KR,TW")
    ap.add_argument("--grid", default="A1", choices=sorted(GRIDS))
    a = ap.parse_args()
    global N_TRIALS
    N_TRIALS = {"A1": 152, "B1": 162}[a.grid]   # B1 adds 10 trials to the cumulative count
    os.makedirs(a.out, exist_ok=True)
    reg = regime_series(a.bbg)
    summary = {}
    for m in a.markets.split(","):
        d = load_market(m, a.bbg, a.flows)
        cov = {"tickers": int(d["tr"].shape[1]), "months": int(d["tr"].shape[0]),
               "avg_members": float(d["member"].sum(axis=1).replace(0, np.nan).mean()),
               "flow_nonnull_share": float(d["flow"].notna().where(d["member"]).stack().mean()) if m != "US" else None}
        rows = []
        G = GRIDS[a.grid](m)
        tag = m if a.grid == "A1" else f"{m}_{a.grid}"
        for cfg in G:
            r, _, _ = run(cfg, d, 20, SPLITS["TRAIN"])
            rows.append(r)
        tr_tab = pd.DataFrame(rows).sort_values("ir", ascending=False)
        tr_tab.to_csv(os.path.join(a.out, f"{tag}_train_grid.csv"), index=False)
        best = tr_tab["ir"].max()
        se = 1 / math.sqrt(max(tr_tab["months"].iloc[0] / 12, 1))
        pick = tr_tab[tr_tab["ir"] >= best - se].sort_values(["n_ind", "ir"], ascending=[True, False]).iloc[0]
        chosen = next(c for c in G if c.name() == pick["config"])
        out = {"coverage": cov, "chosen": chosen.name(), "train_best_ir": float(best)}
        for label, cfg in (("chosen", chosen), ("common", common(m))):
            for split in ("TRAIN", "VAL", "TEST"):
                r, ex, _ = run(cfg, d, SEEDS, SPLITS[split])
                r["regimes"] = T.regime_excess(ex, reg, ppy=12)
                out[f"{label}_{split}"] = r
                ex.to_csv(os.path.join(a.out, f"{tag}_{label}_{split}_excess.csv"))
        ch_t, co_t = out["chosen_TEST"], out["common_TEST"]
        diff = (pd.read_csv(os.path.join(a.out, f"{tag}_chosen_TEST_excess.csv"), index_col=0).iloc[:, 0] -
                pd.read_csv(os.path.join(a.out, f"{tag}_common_TEST_excess.csv"), index_col=0).iloc[:, 0])
        se_diff = diff.std(ddof=1) * math.sqrt(12) / math.sqrt(max(len(diff), 1) / 12) if len(diff) > 2 else float("nan")
        gates = {
            "1_ci_lo_gt_0": bool(ch_t["ci_lo"] > 0),
            "2_regimes_2of3": bool(sum(v > 0 for v in ch_t["regimes"].values()) >= 2),
            "3_dsr_gt_0.95": bool(ch_t["dsr"] > 0.95),
            "4_beats_common_1se": bool(diff.mean() * 12 > se_diff),
            "5_cmp_no_harm": "not run (separate step)",
        }
        out["gates"] = gates
        out["adopt"] = all(v is True for k, v in gates.items() if k != "5_cmp_no_harm")
        summary[m] = out
        print(m, json.dumps({k: out[k] for k in ("chosen", "gates", "adopt")}, default=str), flush=True)
    sname = "summary.json" if a.grid == "A1" else f"summary_{a.grid}.json"
    with open(os.path.join(a.out, sname), "w") as f:
        json.dump(summary, f, indent=1, default=str)
    print("wrote", os.path.join(a.out, sname))


if __name__ == "__main__":
    main()
