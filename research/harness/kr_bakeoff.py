"""
kr_bakeoff.py — the monthly KR book's pre-registered gate (v2).

THE GATE is research/results/monthly_kr_prereg.md, committed before this
file. W1–W10 below are that text as code; a change here is a new
pre-registration.

Primary arm COMPOSITE (FLOW + VALUE + LOWVOL), 25 names, monthly rebalance
at the last KRX session, fills at the next open, hold cap 3 rebalances,
hold-through for names still in the target set, long-only, no hedge.

Evaluation: one simulation over 2018-06 → 2025-12, daily series cut into
k = 8 anchored folds (wf_monthly.rebalance_folds, embargo 63d) — the
composite has no fitted parameter so all ~91 rebalances are out of sample
and the folds measure CONSISTENCY. Controls on the same dates: 50 RANDOM
eligible books (mean series + IR distribution), KOSPI open-to-open, 200
within-date score permutations through the full simulator. Block = 21.

The TEST window (2026-01-22 → now, ~8 rebalances) is printed in full and is
NOT a pass condition; it only sets an OOS CONTRADICTION flag.

Verdicts: ADVANCE TO SHADOW / EDGE UNCONFIRMED / SHIP NOTHING / NOT EVALUATED.

Usage:
  python3 research/harness/kr_bakeoff.py [--start 2018-06-01] [--train-end 2025-12-31]
      [--n-perm 200] [--n-seeds 50] [--synthetic null|positive]
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HARNESS)

import exec_costs as XC  # noqa: E402
import kr_altdata as KA  # noqa: E402
import kr_panel as KP  # noqa: E402
import paths as P  # noqa: E402
import portfolio_sim as PS  # noqa: E402
import random_dist as RD  # noqa: E402
import stats as ST  # noqa: E402
import wf_monthly as WF  # noqa: E402
from walkforward import TEST_START  # noqa: E402

PRIMARY = "COMPOSITE"
ARMS = ("COMPOSITE", "FLOW", "VALUE", "LOWVOL", "MOM")
START, TRAIN_END = "2018-06-01", "2025-12-31"
BLOCK = 21
K_FOLDS, EMBARGO = 8, 63
N_PERM, N_SEEDS = 200, 50
TOP_N, HOLD_CAP = 25, 3
LEDGER = "monthly_kr_ledger.csv"
STALE_TD = 10

# Gate thresholds (prereg)
W3_IR, W3_FOLDS = 0.5, 6
W6_TURNOVER, W6_COST = 0.40, 0.05
W9_PART, W9_SHARE = 0.95, 0.90
W10_BAD, W10_COV = 0.05, 0.95
BEAR_SMA = 200


def cfg_base(**kw) -> PS.SimConfig:
    base = dict(top_n=TOP_N, markets=("KR",), exit_rule="rebalance", hold_rebalances=HOLD_CAP,
                min_hold_rebalances=1, hedge=False, max_per_market_frac=0.6, size_at_entry="equity",
                slip_mult=1.0, max_participation=XC.MAX_PARTICIPATION)
    base.update(kw)
    return PS.SimConfig(**base)


# ── worlds ────────────────────────────────────────────────────────────────────

def synthetic_world(mode: str, seed: int = 1, n_names: int = 160, n_days: int = 2000):
    """Long frames in the kr_altdata shape. 'positive' plants a mean-preserving
    conditional effect after top-decile COMPOSITE months (63 bars)."""
    idx = pd.bdate_range("2017-06-01", periods=n_days)
    rng = np.random.default_rng(seed)
    o, m, f, fl = [], [], [], []
    closes = {}
    # In the POSITIVE world the value and vol legs are made constant across
    # names (bps/eps/dps fixed multiples of price, one vol parameter), so the
    # composite is driven by FLOW, which is exogenous to price. Otherwise the
    # planted price bump would lower B/P and knock the bumped names out of
    # the very decile the effect was conditioned on — a circular control.
    hetero = mode != "positive"
    vol_params = {}
    for i in range(n_names):
        t = f"{i + 1:06d}"
        vp = 0.012 + (0.015 * rng.random() if hetero else 0.0)
        vol_params[t] = vp
        close = 50_000 * np.exp(np.cumsum(rng.normal(0.0002, vp, n_days)))
        closes[t] = close
    fixed_fund = {t: (rng.uniform(0.3, 1.5), rng.uniform(-0.05, 0.15), rng.uniform(0, 0.03)) for t in closes}
    flows_fixed = {t: (rng.normal(0, 3e8, n_days), rng.normal(0, 2e8, n_days)) for t in closes}
    if mode == "positive":
        delist_at0 = int(n_days * 0.70)
        # delisting names: heavy foreign AND institutional buying in the 50
        # sessions before they die, so FLOW ranks them first and the book is
        # holding them on the delisting day (a wider window let the hold cap
        # sell them one rebalance too early in some seeds)
        for i in range(n_names - 3, n_names):
            t = f"{i + 1:06d}"
            flows_fixed[t][0][delist_at0 - 50:delist_at0] += 5e9
            flows_fixed[t][1][delist_at0 - 50:delist_at0] += 3e9
    # the last three names delist at 70% of the span: their bars simply end,
    # which is the path W9 requires the simulator to have exercised
    delist_at = int(n_days * 0.70)

    def emit():
        o.clear(); m.clear(); f.clear(); fl.clear()
        for i in range(n_names):
            t = f"{i + 1:06d}"; close = closes[t]
            n_live = delist_at if i >= n_names - 3 else n_days
            chg = np.r_[np.nan, close[1:] / close[:-1] - 1] * 100
            vol = np.random.default_rng(seed * 7 + i).integers(3e5, 3e6, n_days).astype(float)
            shares = 2e7 + 1e8 * (i / n_names)
            b_, e_, d_ = fixed_fund[t] if hetero else (0.8, 0.1, 0.02)
            bps = close * b_; eps = close * e_; dps = close * d_
            fnet, inet = flows_fixed[t]
            board = "KOSPI" if i % 2 == 0 else "KOSDAQ"
            for j, d in enumerate(idx[:n_live]):
                o.append((d, t, board, close[j] * 1.001, close[j] * 1.01, close[j] * 0.99, close[j], vol[j], close[j] * vol[j], chg[j]))
                m.append((d, t, board, close[j], close[j] * shares, vol[j], 0.0, shares))
                f.append((d, t, board, bps[j], 10.0, 1.0, eps[j], 1.0, dps[j]))
                fl.append((d, t, board, fnet[j], inet[j], 0.0, 0.0, 0.0))
    emit()
    O = pd.DataFrame(o, columns=["date", "ticker", "board", "open", "high", "low", "close", "volume", "value_krw", "chg_pct"])
    M = pd.DataFrame(m, columns=["date", "ticker", "board", "close", "mcap", "volume", "value_krw", "shares"])
    Fd = pd.DataFrame(f, columns=["date", "ticker", "board", "bps", "per", "pbr", "eps", "div", "dps"])
    Fl = pd.DataFrame(fl, columns=["date", "ticker", "board", "foreign_net", "inst_net", "pension_net", "indiv_net", "other_corp_net"])
    rb = KA.rebalance_dates(idx)
    uni = pd.DataFrame([dict(date=d, ticker=f"{i + 1:06d}", board="KOSPI", in_kospi200=1, in_kosdaq150=0, mcap_rank=i + 1)
                        for d in rb for i in range(n_names)])
    if mode == "positive":
        panel = KP.apply_kr_exclusions(KP.build_kr_panel(rb, O, M, Fd, Fl, universe=uni))
        sc = KP.arm_scores(panel, PRIMARY)
        top = sc[sc["score_pct"] >= 0.90]
        for t, g in top.groupby("ticker_krx"):
            close = closes[t]
            bump = np.zeros(n_days)
            for p_ in idx.searchsorted(g["date"].to_numpy()):
                bump[p_ + 1:min(p_ + 1 + 63, n_days)] += 0.0012
            un = bump == 0
            bump[un] -= bump.sum() / un.sum()
            closes[t] = close * np.exp(np.cumsum(bump))
        emit()
        O = pd.DataFrame(o, columns=O.columns); M = pd.DataFrame(m, columns=M.columns)
        Fd = pd.DataFrame(f, columns=Fd.columns); Fl = pd.DataFrame(fl, columns=Fl.columns)
    # The synthetic index is the equal-weight average of the names' price
    # relatives (rebased to 2500), not an independent random walk: "vs KOSPI"
    # (W2) then measures the same conditional effect as "vs RANDOM" (W1) and
    # an index that is unrelated to the universe cannot make W2 vacuous. The
    # planted bump is mean-preserving per name, so the index drift is
    # unchanged by it. Open follows the names' open convention (close*1.001).
    rel = np.column_stack([closes[t] / closes[t][0] for t in closes])
    ix_close = 2500 * rel.mean(axis=1)
    IX = pd.DataFrame({"Open": ix_close * 1.001, "High": ix_close * 1.01, "Low": ix_close * 0.99, "Close": ix_close}, index=idx)
    return dict(O=O, M=M, Fd=Fd, Fl=Fl, uni=uni, IX=IX, idx=idx)


def real_world(start: str) -> dict:
    O = KA.load_long("ohlcv", start=pd.Timestamp(start) - pd.Timedelta(days=500), turso_topup=True)
    M = KA.load_long("mcap", start=pd.Timestamp(start) - pd.Timedelta(days=500), turso_topup=True)
    Fd = KA.load_long("fund", start=pd.Timestamp(start) - pd.Timedelta(days=500), turso_topup=True)
    Fl = KA.load_long("flows", start=pd.Timestamp(start) - pd.Timedelta(days=500), turso_topup=True)
    keep = set(O["date"].unique())                  # ohlcv defines the sessions (phantoms dropped there)
    M, Fd, Fl = (x[x["date"].isin(keep)] for x in (M, Fd, Fl))
    uni = KA.universe_pit()
    ix_path = os.path.join(KA.ALT, "index_kospi.csv")
    IX = pd.read_csv(ix_path, index_col=0, parse_dates=True) if os.path.exists(ix_path) else None
    if IX is None:
        raise SystemExit(f"no KOSPI index bars at {ix_path}")
    idx = pd.DatetimeIndex(sorted(O["date"].unique()))
    return dict(O=O, M=M, Fd=Fd, Fl=Fl, uni=uni, IX=IX, idx=idx)


# ── helpers ───────────────────────────────────────────────────────────────────

def regime_from_index(IX: pd.DataFrame) -> pd.Series:
    c = IX["Close"].astype(float)
    sma = c.rolling(BEAR_SMA, min_periods=BEAR_SMA).mean()
    return pd.Series(np.where(c >= sma, "bull", "bear"), index=pd.DatetimeIndex(IX.index).normalize())


def index_o2o(IX: pd.DataFrame, index: pd.DatetimeIndex) -> pd.Series:
    o = IX["Open"].astype(float); o.index = pd.DatetimeIndex(o.index).normalize()
    return (o / o.shift(1) - 1.0).reindex(index).fillna(0.0)


def _cut(bars: dict, w0, w1, pad=25) -> dict:
    lo, hi = pd.Timestamp(w0), pd.Timestamp(w1)
    out = {}
    for t, df in bars.items():
        sub = df[df.index >= lo]
        after = sub[sub.index > hi]
        sub = pd.concat([sub[sub.index <= hi], after.iloc[:pad]])
        if len(sub):
            out[t] = sub
    return out


def run_arm(panel_scored: pd.DataFrame, bars: dict, w0, w1, **kw) -> PS.SimResult:
    p = panel_scored[(panel_scored["date"] >= pd.Timestamp(w0)) & (panel_scored["date"] <= pd.Timestamp(w1))]
    return PS.simulate(p, _cut(bars, w0, w1), cfg_base(**kw))


def _run_id() -> str:
    try:
        sha = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=P.REPO, text=True).strip()
    except Exception:
        sha = "nogit"
    return f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{sha}"


# ── the run ───────────────────────────────────────────────────────────────────

def run(args) -> tuple[dict, str]:
    if args.synthetic:
        W = synthetic_world(args.synthetic, seed=args.seed, n_days=args.n_days)
        idx = W["idx"]
        start = str(idx[KP.WARMUP + 30].date()); k = int(len(idx) * 0.78)
        train_end, test_start = str(idx[k].date()), str(idx[min(k + 25, len(idx) - 1)].date())
        today = idx[-1]
    else:
        W = real_world(args.start); idx = W["idx"]
        start, train_end, test_start = args.start, args.train_end, args.test_start
        today = pd.Timestamp(datetime.now(timezone.utc).date())
    rb_all = KA.rebalance_dates(idx)
    regime = regime_from_index(W["IX"])
    panel = KP.build_kr_panel(rb_all, W["O"], W["M"], W["Fd"], W["Fl"], universe=W["uni"], regime=regime)
    panel = KP.apply_kr_exclusions(panel, slot_krw=XC.CAPITAL_USD / TOP_N / XC.FX_TO_USD["KR"], max_participation=args.floor)
    bars = KA.kr_bars(W["O"], index_ohlcv=W["IX"])
    counts = KP.eligible_counts(panel)
    fresh_td = int(np.busday_count(pd.Timestamp(idx[-1]).date(), pd.Timestamp(today).date()))
    test_ok = fresh_td <= STALE_TD

    end = str(idx[-1].date())
    windows = {"WF": (start, train_end), "TEST": (test_start, end)}
    R: dict = {}
    scored = {arm: KP.arm_scores(panel, arm) for arm in ARMS}

    for w, (a, b) in windows.items():
        if w == "TEST" and not test_ok:
            continue
        for arm in ARMS:
            R[(arm, w, "base")] = run_arm(scored[arm], bars, a, b, slip_mult=args.slip_mult)
        prim = scored[PRIMARY]
        for var, kw in {"slip2": dict(slip_mult=2 * args.slip_mult), "floor1": dict(max_participation=0.01),
                        "hold1": dict(hold_rebalances=1), "holdNone": dict(hold_rebalances=None),
                        "top20": dict(top_n=20), "top30": dict(top_n=30)}.items():
            R[(PRIMARY, w, var)] = run_arm(prim, bars, a, b, **kw)
        # RANDOM distribution
        pw = prim[(prim["date"] >= pd.Timestamp(a)) & (prim["date"] <= pd.Timestamp(b))]
        bench = index_o2o(W["IX"], R[(PRIMARY, w, "base")].daily.index)
        mean_daily, per_seed, summ = RD.random_distribution(pw, _cut(bars, a, b), cfg_base(slip_mult=args.slip_mult), n_seeds=args.n_seeds, bench=bench)
        R[("RANDOM", w, "mean")] = (mean_daily, per_seed, summ)

    # permutation null on WF primary
    a, b = windows["WF"]
    pw = scored[PRIMARY][(scored[PRIMARY]["date"] >= pd.Timestamp(a)) & (scored[PRIMARY]["date"] <= pd.Timestamp(b))]
    bars_w = _cut(bars, a, b)
    bench_wf = index_o2o(W["IX"], R[(PRIMARY, "WF", "base")].daily.index)
    null_ir = []
    for s_ in range(args.n_perm):
        pp = PS.permute_scores_within_xs(pw, seed=5000 + s_)
        res = PS.simulate(pp, bars_w, cfg_base(slip_mult=args.slip_mult, seed=5000 + s_))
        null_ir.append(ST.information_ratio(res.daily["ret"], bench_wf))
    null_ir = np.array([x for x in null_ir if np.isfinite(x)])

    # ── gate ─────────────────────────────────────────────────────────────────
    G = {}
    def cond(k, ok, detail):
        G[k] = {"pass": (None if ok is None else bool(ok)), "detail": detail}

    prim = R[(PRIMARY, "WF", "base")]; port = prim.daily["ret"]
    rnd_mean, rnd_seed, rnd_summ = R[("RANDOM", "WF", "mean")]
    d1 = ST.paired_block_delta(port, rnd_mean, block=BLOCK)
    d2 = ST.paired_block_delta(port, bench_wf, block=BLOCK)
    eb = ST.effective_blocks(len(port), BLOCK)
    cond("W1", d1[1] > 0, f"vs RANDOM_mean {d1[0]:+.5f} [{d1[1]:+.5f},{d1[2]:+.5f}] (eff. blocks {eb:.0f})")
    cond("W2", d2[1] > 0, f"vs KOSPI o2o {d2[0]:+.5f} [{d2[1]:+.5f},{d2[2]:+.5f}]")
    ir_pt, ir_lo, ir_hi = ST.ir_block_ci(port, bench_wf, block=BLOCK, n_boot=1000)
    rb_wf = [d for d in rb_all if pd.Timestamp(a) <= d <= pd.Timestamp(b)]
    fold_irs = []
    for i, mask in WF.fold_slices(port.index, rb_wf, k=K_FOLDS, embargo_days=EMBARGO):
        fold_irs.append(ST.information_ratio(port[mask], bench_wf[mask]))
    n_pos = int(sum(1 for x in fold_irs if np.isfinite(x) and x > 0))
    cond("W3", (ir_pt > W3_IR) and (n_pos >= W3_FOLDS), f"IR {ir_pt:+.2f} [{ir_lo:+.2f},{ir_hi:+.2f}]; folds IR>0: {n_pos}/{len(fold_irs)} " + " ".join(f"{x:+.2f}" for x in fold_irs))
    rnd_ir = rnd_summ["ir"].to_numpy(float); rnd_ir = rnd_ir[np.isfinite(rnd_ir)]
    p95_r = float(np.percentile(rnd_ir, 95)) if len(rnd_ir) else np.nan
    p95_n = float(np.percentile(null_ir, 95)) if len(null_ir) else np.nan
    cond("W4", (ir_pt > p95_r) and (ir_pt > p95_n), f"IR {ir_pt:+.2f} vs RANDOM 95th {p95_r:+.2f} (n={len(rnd_ir)}) and permutation 95th {p95_n:+.2f} (n={len(null_ir)}, mean {np.mean(null_ir) if len(null_ir) else np.nan:+.2f})")
    ok5, det5 = [], []
    for v in ("slip2", "floor1"):
        pv = R[(PRIMARY, "WF", v)].daily["ret"]
        dv = ST.paired_block_delta(pv, rnd_mean, block=BLOCK); di = ST.paired_block_delta(pv, bench_wf, block=BLOCK)
        ok5.append(dv[1] > 0 and di[1] > 0); det5.append(f"{v}: vsRANDOM lo {dv[1]:+.5f}, vsKOSPI lo {di[1]:+.5f}")
    cond("W5", all(ok5), "; ".join(det5))
    s = prim.summary
    cond("W6", (s["turnover_per_rebalance"] <= W6_TURNOVER) and (s["cost_drag_per_year"] <= W6_COST),
         f"turnover/rebalance {s['turnover_per_rebalance']:.2f}; cost/yr {s['cost_drag_per_year']:.2%}")
    # W7: DSR over (arm x fold) daily Sharpes; BH over their boot p-values + primary's permutation p
    cells, pvals = [], []
    for arm in ARMS:
        r = R[(arm, "WF", "base")].daily["ret"]
        for i, mask in WF.fold_slices(r.index, rb_wf, k=K_FOLDS, embargo_days=EMBARGO):
            x = (r[mask] - bench_wf[mask]).to_numpy(float)
            cells.append(ST.sharpe(x))
            _, _, _, dist = ST.block_boot_ci(x, lambda z: ST.sharpe(z), block=BLOCK, n_boot=300)
            pvals.append(ST.boot_pvalue(dist, 0.0) if len(dist) else np.nan)
    prim_sr = ST.sharpe((port - bench_wf).to_numpy(float))
    # DSR arms must be statistics of the SAME kind and sample size as the one
    # being judged: the pooled excess Sharpe of every pooled-level trial (the
    # five arms' base books and the primary's six variants). Fold cells have
    # ~1/8 of the sample, so their dispersion is ~sqrt(8) wider and an
    # expected-max built from them deflated a planted IR of +4.7 to DSR 0.000
    # on the synthetic positive control (prereg amendment A1). The fold cells
    # still feed the BH set below.
    pooled = [ST.sharpe((R[k].daily["ret"] - bench_wf).to_numpy(float)) for k in R if k[1] == "WF" and k[0] != "RANDOM"]
    dsr = ST.dsr_from_arms(prim_sr, len(port), pooled)
    p_prim = float((np.sum(null_ir >= ir_pt) + 1) / (len(null_ir) + 1)) if len(null_ir) else np.nan
    rej = ST.bh_reject(pvals + [p_prim], q=0.10)
    cond("W7", (dsr > 0.5) and bool(rej[-1]), f"DSR {dsr:.3f} over {len(pooled)} pooled trials; BH over {len(cells)} (arm x fold) cells; primary permutation p {p_prim:.3f}; BH keeps primary: {bool(rej[-1])}")
    reg = regime.reindex(port.index).fillna("bull")
    bear = reg == "bear"
    exc_bear = float((port[bear] - bench_wf[bear]).mean()) if bear.sum() >= 20 else np.nan
    cond("W8", (exc_bear >= 0) if np.isfinite(exc_bear) else None, f"bear days {int(bear.sum())}; mean excess on bear days {exc_bear:+.5f}" if np.isfinite(exc_bear) else f"N/A ({int(bear.sum())} bear days)")
    part_ok = float((prim.trades["participation"] <= XC.MAX_PARTICIPATION).mean()) if len(prim.trades) else np.nan
    cw = counts[(counts["date"] >= pd.Timestamp(a)) & (counts["date"] <= pd.Timestamp(b))]
    share_ok = float((cw["n_eligible"] >= KP.MIN_NAMES_KR).mean()) if len(cw) else 0.0
    delisted = int(prim.trades["exit_reason"].str.contains("delisted|forced").sum()) if len(prim.trades) else 0
    cond("W9", (part_ok >= W9_PART) and (share_ok >= W9_SHARE) and (delisted >= 1),
         f"fills <=2% ADV {part_ok:.3f}; dates with >= {KP.MIN_NAMES_KR} eligible {share_ok:.2f}; delisted/forced exits {delisted}")
    bad_open = float(np.mean([__import__('openclock').open_quality(df)["bad"] for t, df in bars.items() if t != "IDX_KS11"])) if bars else np.nan
    pw_all = panel[(panel["date"] >= pd.Timestamp(a)) & (panel["date"] <= pd.Timestamp(b)) & panel["in_universe"]]
    cov_flow = float(pw_all["flow_f60"].notna().mean()) if len(pw_all) else 0.0
    cov_fund = float(pw_all["bp"].notna().mean()) if len(pw_all) else 0.0
    cond("W10", (bad_open < W10_BAD) and (cov_flow >= W10_COV) and (cov_fund >= W10_COV) and test_ok,
         f"bad opens {bad_open:.3f}; coverage flows {cov_flow:.2f} fund {cov_fund:.2f}; cache stale {fresh_td} td")

    contradiction = False
    if test_ok and (PRIMARY, "TEST", "base") in R:
        pt = R[(PRIMARY, "TEST", "base")].daily["ret"]
        rm, _, _ = R[("RANDOM", "TEST", "mean")]
        dt = ST.paired_block_delta(pt, rm, block=BLOCK)
        contradiction = np.isfinite(dt[2]) and dt[2] < 0
        G["TEST"] = {"pass": None, "detail": f"(not a condition) vs RANDOM_mean {dt[0]:+.5f} [{dt[1]:+.5f},{dt[2]:+.5f}]; IR vs KOSPI {ST.information_ratio(pt, index_o2o(W['IX'], pt.index)):+.2f}; rebalances {R[(PRIMARY,'TEST','base')].summary['n_rebalances']}" + (" — OOS CONTRADICTION" if contradiction else "")}

    fails_late = any(G[k]["pass"] is False for k in ("W4", "W5", "W6", "W7", "W8", "W9", "W10"))
    if not test_ok and not args.synthetic:
        verdict = "NOT EVALUATED"
    elif fails_late or d1[0] <= 0 or d2[0] <= 0:
        verdict = "SHIP NOTHING"
    elif all(G[k]["pass"] for k in ("W1", "W2", "W3")):
        verdict = "ADVANCE TO SHADOW"
    else:
        verdict = "EDGE UNCONFIRMED"

    run_id = _run_id()
    md = render(R, G, verdict, run_id, windows, args, fold_irs, rnd_ir, null_ir, counts, contradiction)
    _ledger(R, run_id)
    return {"verdict": verdict, "gate": G, "run_id": run_id, "results": R, "fold_irs": fold_irs}, md


def _ledger(R, run_id):
    import csv
    P.ensure_dirs()
    path = os.path.join(P.RESULTS, LEDGER); exists = os.path.exists(path)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["run_id", "logged_at", "arm", "window", "variant", "metric", "value"])
        if not exists:
            w.writeheader()
        for key, res in R.items():
            if key[0] == "RANDOM":
                continue
            for k in ("n_trades", "win_rate", "sharpe_ann", "max_dd", "mean_net", "turnover_per_rebalance", "cost_drag_per_year", "n_rebalances", "avg_hold_rebalances"):
                w.writerow(dict(run_id=run_id, logged_at=now, arm=key[0], window=key[1], variant=key[2], metric=k, value=res.summary.get(k)))


def render(R, G, verdict, run_id, windows, args, fold_irs, rnd_ir, null_ir, counts, contradiction) -> str:
    L = ["# Monthly KR book — pre-registered bake-off (v2)", "",
         f"run `{run_id}` · WF {windows['WF']} · TEST {windows['TEST']} · top_n {TOP_N} · hold cap {HOLD_CAP} · block {BLOCK} · "
         f"folds {K_FOLDS} (embargo {EMBARGO}d) · RANDOM seeds {args.n_seeds} · permutations {args.n_perm}"
         + (f" · **SYNTHETIC {args.synthetic}**" if args.synthetic else ""), "",
         f"## Verdict: **{verdict}**" + ("  ⚠ OOS CONTRADICTION" if contradiction else ""), "",
         "Gate text: research/results/monthly_kr_prereg.md. TEST is printed, never a pass condition.", "",
         "| condition | pass | detail |", "|---|:--:|---|"]
    for k, v in G.items():
        L.append(f"| {k} | {'N/A' if v['pass'] is None else ('✅' if v['pass'] else '❌')} | {v['detail']} |")
    def row(key):
        r = R.get(key)
        if r is None or key[0] == "RANDOM":
            return None
        s = r.summary
        return (f"| {key[0]} | {key[1]} | {key[2]} | {s['n_rebalances']} | {s['n_trades']} | {s['win_rate']:.3f} | {s['sharpe_ann']:+.2f} | "
                f"{s['max_dd']:.1%} | {s['mean_net']:+.4f} | {s['turnover_per_rebalance']:.2f} | {s['cost_drag_per_year']:.2%} | {s['avg_hold_rebalances']:.1f} |")
    for w in ("WF", "TEST"):
        L += ["", f"## {w} — books", "", "| arm | window | variant | rebalances | trades | net win | Sharpe | max DD | mean net | turnover/rb | cost/yr | avg hold (rb) |", "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for key in sorted(k for k in R if k[1] == w and k[0] != "RANDOM"):
            L.append(row(key))
        if ("RANDOM", w, "mean") in R:
            _, _, summ = R[("RANDOM", w, "mean")]
            L += ["", f"RANDOM ({len(summ)} seeds): win {summ['win_rate'].mean():.3f}, Sharpe mean {summ['sharpe_ann'].mean():+.2f}, "
                  f"IR mean {summ['ir'].mean():+.2f} / 95th {np.nanpercentile(summ['ir'], 95):+.2f}, max DD mean {summ['max_dd'].mean():.1%}"]
    L += ["", "## Fold IRs (COMPOSITE vs KOSPI, walk-forward)", "", " · ".join(f"F{i+1} {x:+.2f}" for i, x in enumerate(fold_irs))]
    if len(null_ir):
        L += ["", f"## Permutation null (within-date score shuffles through the full simulator, n={len(null_ir)}): IR mean {np.mean(null_ir):+.2f}, 95th {np.percentile(null_ir, 95):+.2f}, max {np.max(null_ir):+.2f}"]
    thin = counts[counts["thin"]]
    L += ["", f"## Eligibility: {len(counts)} decision dates, {len(thin)} below {KP.MIN_NAMES_KR} eligible; median eligible {counts['n_eligible'].median():.0f}", "",
          "## Reading this", "",
          "- `ADVANCE TO SHADOW` = W1–W10 all pass. `EDGE UNCONFIRMED` = W4–W10 pass and W1/W2 point estimates > 0 but a CI includes 0 or fold consistency < 6/8 — paper shadow, no capital decision. `SHIP NOTHING` = a W4–W10 condition failed or W1/W2 ≤ 0.",
          f"- Detectable excess is ≈ 5–7%/yr at this sample; an IR below ~0.6 cannot clear W1–W3 whether or not it is real. Ledger: research/results/{LEDGER}."]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=START)
    ap.add_argument("--train-end", default=TRAIN_END)
    ap.add_argument("--test-start", default=TEST_START)
    ap.add_argument("--n-perm", type=int, default=N_PERM)
    ap.add_argument("--n-seeds", type=int, default=N_SEEDS)
    ap.add_argument("--slip-mult", type=float, default=1.0)
    ap.add_argument("--floor", type=float, default=XC.MAX_PARTICIPATION)
    ap.add_argument("--synthetic", choices=["null", "positive"], default=None)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--n-days", type=int, default=2000)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out, md = run(args)
    P.ensure_dirs()
    path = args.out or os.path.join(P.RESULTS, "monthly_kr_bakeoff.md" if not args.synthetic else f"monthly_kr_bakeoff_synthetic_{args.synthetic}.md")
    with open(path, "w") as fh:
        fh.write(md)
    with open(path.replace(".md", ".json"), "w") as fh:
        json.dump({"verdict": out["verdict"], "run_id": out["run_id"], "fold_irs": out["fold_irs"],
                   "gate": {k: {"pass": v["pass"], "detail": v["detail"]} for k, v in out["gate"].items()}}, fh, indent=1)
    print(md); print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
