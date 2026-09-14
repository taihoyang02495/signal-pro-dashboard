"""
open_bakeoff.py — the weekly screen's pre-registered bake-off.

THE GATE (verbatim from research/results/weekly_screen_prereg.md, committed
before this file existed; a change here is a new pre-registration):

  Primary arm R (1-week cross-sectional index-adjusted reversal), exit
  E-signal (hold >= 5 and pct < 0.50 -> next open; hold == 10 -> 11th open),
  exclusions on, bear hedge on, slippage x1, $1M / 10 slots.
  TRAIN 2018-06-01..2025-12-31, TEST >= 2026-01-22. TEST is looked at once.

  User's bar (reported as-is):
    B1 net trade win rate >= 60%            (Wilson CI alongside)
    B2 annualised Sharpe of the daily series >= 1.5   (block CI alongside;
       CI-lo > 0 NOT required — unpassable at this TEST length)
    B3 max drawdown <= 20% on TEST and on TRAIN, hedge on
  Edge conditions:
    E1 paired block delta vs the RANDOM eligible book, CI-lo > 0
    E2 paired block delta vs the index open-to-open series, CI-lo > 0
    E3 TEST Sharpe above the 95th percentile of N within-cross-section score
       permutations run through the full simulator
    E4 edge survives entry at Open t+2 (skip a day) and formation on
       (High+Low)/2 midpoints  [E1 holds for both variants]
    E5 E1 and E2 still hold at slippage x2 and at a 1%-of-ADV floor
    E6 the permutation canary collapses simulated win rate to <= 53% and
       Sharpe to <= 0.3 (means over the null runs)
    E7 DSR > 0.5 with sr_var across the (arm x market) TEST Sharpes, daily
       series only; the primary survives Benjamini-Hochberg q = 0.10
    E8 TRAIN bear-regime net mean daily return >= 0 in every market with
       >= 20 TRAIN bear days; TEST bear clause N/A if < 20 bear days (printed)
    E9 capacity: >= 95% of fills at participation <= 2% of ADV20; >= 30
       eligible names per market on >= 90% of dates
    E10 open_quality bad < 5% per market index and names; price cache
       max(date) within 10 trading days of the run
  Verdict: ADVANCE (B1-B3 point estimates AND E1-E10) / EDGE BELOW BAR (all
  E, B not met) / SHIP NOTHING (any E fails). N/A never counts as a pass or a
  fail; it is printed.

Arms V and RV run alongside for reporting and multiplicity.

Controls run through the SAME code path: --synthetic null must pass no edge
condition; --synthetic positive plants a per-trade effect after top-decile R
signals and reports which conditions detect it (the power curve).

Usage:
  python3 research/harness/open_bakeoff.py [--start 2018-06-01] [--train-end 2026-01-01]
      [--test-start 2026-01-22] [--markets US,KR,TW] [--n-perm 200] [--synthetic null|positive]
"""

from __future__ import annotations

import argparse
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
import openclock as OC  # noqa: E402
import paths as P  # noqa: E402
import portfolio_sim as PS  # noqa: E402
import short_panel as SP  # noqa: E402
import stats as ST  # noqa: E402
from costs import INDEX_PROXY  # noqa: E402
from walkforward import TEST_START, TRAIN_END  # noqa: E402

PRIMARY = "R"
ARMS = ("R", "V", "RV")
MARKETS = ("US", "KR", "TW")
START = "2018-06-01"
N_PERM = 200
BLOCK = 10
LEDGER = "open_bakeoff_ledger.csv"
STALE_TD = 10
QUALITY_BAR = 0.05
BEAR_MIN_DAYS = 20
PAD_BARS = 15                  # bars past a window's end so the last exits can fill

# Gate thresholds (from the prereg)
B1_WIN, B2_SHARPE, B3_DD = 0.60, 1.5, -0.20
E6_WIN, E6_SHARPE = 0.53, 0.30
E9_PART, E9_MIN_NAMES, E9_SHARE = 0.02, SP.MIN_NAMES, 0.90


# ── worlds ────────────────────────────────────────────────────────────────────

def synthetic_world(mode: str = "null", seed: int = 1, n_days: int = 700,
                    names=(40, 40, 36), effect: float = 0.004, horizon: int = 5) -> dict:
    """{market: {ticker: OHLCV}} incl. IDX_ keys.

    'positive' plants `effect` per day for `horizon` bars after days a name is
    in the top decile of R — and then removes the same total log-return evenly
    from that name's OTHER days, so the effect is CONDITIONAL on the signal and
    the unconditional drift is unchanged. Without that, the RANDOM book and
    the permutation null also ride the planted drift and the control cannot
    separate "the signal found it" from "every name went up"."""
    idx = pd.bdate_range("2023-06-01", periods=n_days)
    rng = np.random.default_rng(seed)
    out = {}

    # Price levels in local currency so the USD liquidity floor sees a
    # realistic dollar ADV for every market (KR ~50,000 KRW, TW ~300 TWD).
    LEVEL = {"US": 100.0, "KR": 50_000.0, "TW": 300.0}

    def bars(s, level=100.0):
        r = np.random.default_rng(s)
        close = level * np.exp(np.cumsum(r.normal(0.0002, 0.018, n_days)))
        open_ = close * (1 + r.normal(0, 0.004, n_days))
        return pd.DataFrame({"Open": open_, "High": np.maximum(open_, close) * (1 + np.abs(r.normal(0, 0.003, n_days))),
                             "Low": np.minimum(open_, close) * (1 - np.abs(r.normal(0, 0.003, n_days))),
                             "Close": close, "Volume": r.integers(3e5, 3e6, n_days).astype(float)}, index=idx)
    k = 0
    for m, n in zip(MARKETS, names):
        suffix = {"US": "", "KR": ".KS", "TW": ".TW"}[m]
        d = {INDEX_PROXY[m].replace("^", "IDX_"): bars(10_000 + k, LEVEL[m])}
        for i in range(n):
            d[f"{m}{i:02d}{suffix}"] = bars(seed * 1000 + k, LEVEL[m]); k += 1
        out[m] = d
    if mode == "positive":
        for m in MARKETS:
            panel = SP.build_short_panel(m, bars=out[m])
            top = SP.arm_scores(panel, "R")
            top = top[top["score_pct"] >= 0.90]
            for t, g in top.groupby("ticker"):
                b = out[m][t]
                bump = np.zeros(len(b))
                for p_ in b.index.searchsorted(g["date"].to_numpy()):
                    bump[p_ + 1:min(p_ + 1 + horizon, len(b))] += effect
                un = bump == 0
                if un.any():
                    bump[un] -= bump.sum() / un.sum()      # mean-preserving
                f = np.exp(np.cumsum(bump))
                for c in ("Open", "High", "Low", "Close"):
                    b[c] = b[c] * f
    return out


def real_world(markets) -> dict:
    out = {}
    for m in markets:
        if SP.universe(m):
            out[m] = SP.load_bars(m)
    return out


# ── pieces ────────────────────────────────────────────────────────────────────

def _cut(bars: dict, w0, w1) -> dict:
    lo, hi = pd.Timestamp(w0), pd.Timestamp(w1)
    out = {}
    for t, df in bars.items():
        sub = df[(df.index >= lo)]
        # keep PAD_BARS bars after w1 so exits scheduled at the window's end can fill
        after = sub[sub.index > hi]
        sub = pd.concat([sub[sub.index <= hi], after.iloc[:PAD_BARS]])
        if len(sub):
            out[t] = sub
    return out


def _index_o2o(bars_all: dict, markets, index: pd.DatetimeIndex) -> pd.Series:
    """Equal-weight average of the markets' index open-to-open daily returns."""
    cols = []
    for m in markets:
        k = INDEX_PROXY[m].replace("^", "IDX_")
        if k not in bars_all:
            continue
        o = bars_all[k]["Open"].astype(float)
        o = o.where(o > 0)
        cols.append((o / o.shift(1) - 1.0).reindex(index))
    if not cols:
        return pd.Series(np.nan, index=index)
    return pd.concat(cols, axis=1).mean(axis=1, skipna=True).fillna(0.0)


def run_sim(panel, bars_all, w0, w1, arm=None, markets=MARKETS, **cfg_kw) -> PS.SimResult:
    p = panel[(panel["date"] >= pd.Timestamp(w0)) & (panel["date"] <= pd.Timestamp(w1))]
    if arm is not None:
        p = SP.arm_scores(p, arm)
    cfg = PS.SimConfig(markets=tuple(markets), **cfg_kw)
    return PS.simulate(p, _cut(bars_all, w0, w1), cfg)


def sharpe_p_from_null(sr: float, null: np.ndarray) -> float:
    if not np.isfinite(sr) or len(null) == 0:
        return np.nan
    return float((np.sum(null >= sr) + 1) / (len(null) + 1))


def freshness(bars_by_m: dict, today=None) -> dict:
    today = pd.Timestamp(today or datetime.now(timezone.utc).date())
    out = {}
    for m, bars in bars_by_m.items():
        k = INDEX_PROXY[m].replace("^", "IDX_")
        last = pd.Timestamp(bars[k].index.max()) if k in bars else pd.NaT
        stale_td = int(np.busday_count(last.date(), today.date())) if pd.notna(last) else 10**6
        out[m] = {"max_date": str(last.date()) if pd.notna(last) else None, "stale_td": stale_td, "fresh": stale_td <= STALE_TD}
    return out


def quality(bars_by_m: dict) -> dict:
    out = {}
    for m, bars in bars_by_m.items():
        k = INDEX_PROXY[m].replace("^", "IDX_")
        q_ix = OC.open_quality(bars[k]) if k in bars else {"bad": np.nan}
        names = [OC.open_quality(df)["bad"] for t, df in bars.items() if t != k]
        out[m] = {"index_bad": q_ix["bad"], "names_bad": float(np.nanmean(names)) if names else np.nan}
    return out


# ── the run ───────────────────────────────────────────────────────────────────

def run(args) -> tuple[dict, str]:
    markets = tuple(m.strip().upper() for m in args.markets.split(",") if m.strip())
    if args.synthetic:
        bars_by_m = synthetic_world(args.synthetic, seed=args.seed, n_days=getattr(args, "n_days", 700))
        # windows derived from the data span: warm-up, 70/30 split, 15-bar embargo
        cal = next(iter(bars_by_m.values()))[INDEX_PROXY[next(iter(bars_by_m))].replace("^", "IDX_")].index
        start = str(cal[SP.WARMUP + 20].date())
        k = int(len(cal) * 0.70)
        train_end, test_start = str(cal[k].date()), str(cal[k + 15].date())
        today = max(b.index.max() for d in bars_by_m.values() for b in d.values())
    else:
        bars_by_m = real_world(markets)
        start, train_end, test_start = args.start, args.train_end, args.test_start
        today = None
    markets = tuple(m for m in markets if m in bars_by_m)
    if not markets:
        raise SystemExit("open_bakeoff: no market has a price cache")
    bars_all = {}
    for m in markets:
        bars_all.update(bars_by_m[m])
    end = str(max(b.index.max() for d in bars_by_m.values() for b in d.values()).date())

    fresh = freshness(bars_by_m, today)
    qual = quality(bars_by_m)
    test_ok = all(f["fresh"] for f in fresh.values())

    # panel, both universes, exclusions
    panel_seed = pd.concat([SP.build_short_panel(m, bars=bars_by_m[m], start=start) for m in markets], ignore_index=True)
    panel_seed = SP.apply_exclusions(panel_seed, max_participation=args.floor)
    panel_pit = SP.apply_exclusions(SP.point_in_time_universe(panel_seed), max_participation=args.floor)
    panel_mid = pd.concat([SP.build_short_panel(m, bars=bars_by_m[m], start=start, formation="mid") for m in markets], ignore_index=True)
    panel_mid = SP.apply_exclusions(panel_mid, max_participation=args.floor)
    panel_floor1 = SP.apply_exclusions(panel_seed, max_participation=0.01)

    counts = SP.eligible_counts(panel_seed)
    windows = {"TRAIN": (start, train_end), "TEST": (test_start, end)}
    bear = {}
    for w, (a, b) in windows.items():
        sub = panel_seed[(panel_seed["date"] >= a) & (panel_seed["date"] <= b)].drop_duplicates(["date", "market"])
        bear[w] = {m: int((sub[sub["market"] == m]["regime"] == "bear").sum()) for m in markets}
    thin = {m: float((counts[counts["market"] == m]["n_eligible"] >= E9_MIN_NAMES).mean()) if (counts["market"] == m).any() else 0.0 for m in markets}

    R = {}   # results
    def S(key, res):
        R[key] = res
        return res

    for w, (a, b) in windows.items():
        if w == "TEST" and not test_ok:
            continue
        for arm in ARMS:
            S((arm, w, "base"), run_sim(panel_seed, bars_all, a, b, arm, markets, slip_mult=args.slip_mult))
        S(("RANDOM", w, "base"), run_sim(panel_seed, bars_all, a, b, PRIMARY, markets, random_book=True, slip_mult=args.slip_mult))
        S((PRIMARY, w, "fixed5"), run_sim(panel_seed, bars_all, a, b, PRIMARY, markets, exit_rule="fixed", slip_mult=args.slip_mult))
        S((PRIMARY, w, "nohedge"), run_sim(panel_seed, bars_all, a, b, PRIMARY, markets, hedge=False, slip_mult=args.slip_mult))
        S((PRIMARY, w, "skip1"), run_sim(panel_seed, bars_all, a, b, PRIMARY, markets, entry_delay=2, slip_mult=args.slip_mult))
        S((PRIMARY, w, "mid"), run_sim(panel_mid, bars_all, a, b, PRIMARY, markets, slip_mult=args.slip_mult))
        S((PRIMARY, w, "slip2"), run_sim(panel_seed, bars_all, a, b, PRIMARY, markets, slip_mult=2.0 * args.slip_mult))
        S((PRIMARY, w, "slip4"), run_sim(panel_seed, bars_all, a, b, PRIMARY, markets, slip_mult=4.0 * args.slip_mult))
        S((PRIMARY, w, "floor1"), run_sim(panel_floor1, bars_all, a, b, PRIMARY, markets, max_participation=0.01, slip_mult=args.slip_mult))
        S((PRIMARY, w, "pit"), run_sim(panel_pit, bars_all, a, b, PRIMARY, markets, slip_mult=args.slip_mult))
        for arm in ARMS:
            for m in markets:
                S((arm, w, f"only:{m}"), run_sim(panel_seed[panel_seed["market"] == m], bars_all, a, b, arm, (m,), slip_mult=args.slip_mult))

    # permutation null on the primary, TEST (or TRAIN if TEST unavailable)
    nw = "TEST" if test_ok else "TRAIN"
    a, b = windows[nw]
    null_sr, null_wr = [], []
    base_p = panel_seed[(panel_seed["date"] >= a) & (panel_seed["date"] <= b)]
    base_p = SP.arm_scores(base_p, PRIMARY)
    bars_w = _cut(bars_all, a, b)
    for s_ in range(args.n_perm):
        pp = PS.permute_scores_within_xs(base_p, seed=1000 + s_)
        res = PS.simulate(pp, bars_w, PS.SimConfig(markets=markets, slip_mult=args.slip_mult, seed=1000 + s_))
        null_sr.append(res.summary["sharpe_ann"]); null_wr.append(res.summary["win_rate"])
    null_sr = np.array([x for x in null_sr if np.isfinite(x)]); null_wr = np.array([x for x in null_wr if np.isfinite(x)])

    # ── gate ──────────────────────────────────────────────────────────────────
    G = {}
    def cond(name, ok, detail):
        G[name] = {"pass": (None if ok is None else bool(ok)), "detail": detail}

    prim = R.get((PRIMARY, "TEST", "base")); train = R[(PRIMARY, "TRAIN", "base")]
    if prim is None:
        for c in ("B1", "B2", "B3", "E1", "E2", "E3", "E4", "E5", "E6", "E7"):
            cond(c, None, "TEST NOT EVALUATED — price cache stale")
    else:
        s = prim.summary
        cond("B1", s["win_rate"] >= B1_WIN, f"win {s['win_rate']:.3f} [{s['win_lo']:.3f},{s['win_hi']:.3f}] n={s['n_trades']}")
        sr_pt, sr_lo, sr_hi, _ = ST.block_boot_ci(prim.daily["ret"], lambda x: ST.sharpe_annualized(x), block=BLOCK, n_boot=1000)
        cond("B2", s["sharpe_ann"] >= B2_SHARPE, f"Sharpe {s['sharpe_ann']:+.2f} [{sr_lo:+.2f},{sr_hi:+.2f}]")
        cond("B3", (s["max_dd"] >= B3_DD) and (train.summary["max_dd"] >= B3_DD), f"DD TEST {s['max_dd']:.1%} / TRAIN {train.summary['max_dd']:.1%}")
        rnd = R[("RANDOM", "TEST", "base")]
        d1 = ST.paired_block_delta(prim.daily["ret"], rnd.daily["ret"], block=BLOCK)
        cond("E1", d1[1] > 0, f"vs RANDOM daily {d1[0]:+.5f} [{d1[1]:+.5f},{d1[2]:+.5f}]")
        ix = _index_o2o(bars_all, markets, prim.daily.index)
        d2 = ST.paired_block_delta(prim.daily["ret"], ix, block=BLOCK)
        cond("E2", d2[1] > 0, f"vs index o2o {d2[0]:+.5f} [{d2[1]:+.5f},{d2[2]:+.5f}]")
        p95 = float(np.percentile(null_sr, 95)) if len(null_sr) else np.nan
        cond("E3", s["sharpe_ann"] > p95, f"Sharpe {s['sharpe_ann']:+.2f} vs null 95th pct {p95:+.2f} (n_perm={len(null_sr)})")
        ok4 = []
        det4 = []
        for v in ("skip1", "mid"):
            dv = ST.paired_block_delta(R[(PRIMARY, "TEST", v)].daily["ret"], rnd.daily["ret"], block=BLOCK)
            ok4.append(dv[1] > 0); det4.append(f"{v}: vs RANDOM [{dv[1]:+.5f},{dv[2]:+.5f}]")
        cond("E4", all(ok4), "; ".join(det4))
        ok5, det5 = [], []
        for v in ("slip2", "floor1"):
            rv = R[(PRIMARY, "TEST", v)]
            dv = ST.paired_block_delta(rv.daily["ret"], rnd.daily["ret"], block=BLOCK)
            di = ST.paired_block_delta(rv.daily["ret"], ix, block=BLOCK)
            ok5.append(dv[1] > 0 and di[1] > 0); det5.append(f"{v}: vsRANDOM lo {dv[1]:+.5f}, vsIndex lo {di[1]:+.5f}")
        cond("E5", all(ok5), "; ".join(det5))
        cond("E6", (np.nanmean(null_wr) <= E6_WIN) and (np.nanmean(null_sr) <= E6_SHARPE) if len(null_sr) else None,
             f"null mean win {np.nanmean(null_wr):.3f}, mean Sharpe {np.nanmean(null_sr):+.2f}")
        # E7: DSR over the (arm x market) TEST daily Sharpes + BH over their bootstrap p-values plus the primary's null p
        cells = {(arm, m): R[(arm, "TEST", f"only:{m}")] for arm in ARMS for m in markets}
        daily_srs = [ST.sharpe(r.daily["ret"]) for r in cells.values()]
        prim_daily_sr = ST.sharpe(prim.daily["ret"])
        dsr = ST.dsr_from_arms(prim_daily_sr, len(prim.daily), daily_srs + [prim_daily_sr])
        pvals = []
        for r in cells.values():
            _, _, _, dist = ST.block_boot_ci(r.daily["ret"], lambda x: ST.sharpe(x), block=BLOCK, n_boot=500)
            pvals.append(ST.boot_pvalue(dist, 0.0) if len(dist) else np.nan)
        p_prim = sharpe_p_from_null(s["sharpe_ann"], null_sr)
        rej = ST.bh_reject(pvals + [p_prim], q=0.10)
        cond("E7", (dsr > 0.5) and bool(rej[-1]), f"DSR {dsr:.3f}; primary null-p {p_prim:.3f}; BH keeps primary: {bool(rej[-1])}")

    # E8 on TRAIN per-market books
    ok8, det8 = [], []
    for m in markets:
        nb = bear["TRAIN"].get(m, 0)
        if nb < BEAR_MIN_DAYS:
            det8.append(f"{m}: N/A ({nb} bear days)"); continue
        rm = R[(PRIMARY, "TRAIN", f"only:{m}")]
        pm = panel_seed[(panel_seed["market"] == m)].drop_duplicates("date").set_index("date")["regime"]
        bear_days = pm[pm == "bear"].index
        mean_bear = float(rm.daily["ret"].reindex(bear_days).dropna().mean())
        ok8.append(mean_bear >= 0); det8.append(f"{m}: bear mean {mean_bear:+.5f} over {nb} days")
    cond("E8", all(ok8) if ok8 else None, "; ".join(det8) + (f" | TEST bear days {bear.get('TEST')}" if test_ok else ""))
    # E9
    src = prim if prim is not None else train
    part_ok = float((src.trades["participation"] <= E9_PART).mean()) if len(src.trades) else np.nan
    cond("E9", (part_ok >= 0.95) and all(v >= E9_SHARE for v in thin.values()),
         f"fills at <=2% ADV: {part_ok:.3f}; share of dates with >= {E9_MIN_NAMES} eligible: " + ", ".join(f"{m} {v:.2f}" for m, v in thin.items()))
    # E10
    q_ok = all((q["index_bad"] < QUALITY_BAR) and (q["names_bad"] < QUALITY_BAR) for q in qual.values())
    cond("E10", q_ok and test_ok, "quality " + ", ".join(f"{m} ix {q['index_bad']:.3f}/names {q['names_bad']:.3f}" for m, q in qual.items())
         + " | freshness " + ", ".join(f"{m} {f['max_date']} ({f['stale_td']} td)" for m, f in fresh.items()))

    e_fail = any(G[k]["pass"] is False for k in G if k.startswith("E"))
    e_na = [k for k in G if k.startswith("E") and G[k]["pass"] is None]
    b_all = all(G[k]["pass"] for k in ("B1", "B2", "B3") if G[k]["pass"] is not None) and not any(G[k]["pass"] is None for k in ("B1", "B2", "B3"))
    if not test_ok:
        verdict = "NOT EVALUATED"
    elif e_fail:
        verdict = "SHIP NOTHING"
    elif b_all:
        verdict = "ADVANCE"
    else:
        verdict = "EDGE BELOW BAR"

    run_id = _run_id()
    md = render(R, G, verdict, run_id, windows, markets, fresh, qual, bear, thin, null_sr, null_wr, args, test_ok)
    _ledger(R, run_id, markets)
    return {"verdict": verdict, "gate": G, "run_id": run_id, "results": R}, md


def _run_id() -> str:
    try:
        sha = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=P.REPO, text=True).strip()
    except Exception:
        sha = "nogit"
    return f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{sha}"


def _ledger(R: dict, run_id: str, markets) -> None:
    import csv
    P.ensure_dirs()
    path = os.path.join(P.RESULTS, LEDGER)
    cols = ["run_id", "logged_at", "arm", "window", "variant", "metric", "value"]
    exists = os.path.exists(path)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(path, "a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        if not exists:
            w.writeheader()
        for (arm, win, var), res in R.items():
            for k in ("n_trades", "win_rate", "win_lo", "win_hi", "sharpe_ann", "max_dd", "mean_net", "exposure", "cost_drag_per_year"):
                w.writerow({"run_id": run_id, "logged_at": now, "arm": arm, "window": win, "variant": var, "metric": k, "value": res.summary.get(k)})


def render(R, G, verdict, run_id, windows, markets, fresh, qual, bear, thin, null_sr, null_wr, args, test_ok) -> str:
    L = [f"# Weekly screen — open-execution bake-off", "",
         f"run `{run_id}` · markets {list(markets)} · TRAIN {windows['TRAIN']} · TEST {windows['TEST']} · "
         f"slip x{args.slip_mult} · floor {args.floor:.0%} ADV · n_perm {args.n_perm}"
         + (f" · **SYNTHETIC {args.synthetic}**" if args.synthetic else ""), "",
         f"## Verdict: **{verdict}**", "",
         "Gate text: research/results/weekly_screen_prereg.md (committed before this code). "
         "TEST is looked at once; this run id is the look.", "",
         "| condition | pass | detail |", "|---|:--:|---|"]
    for k, v in G.items():
        mark = "N/A" if v["pass"] is None else ("✅" if v["pass"] else "❌")
        L.append(f"| {k} | {mark} | {v['detail']} |")
    L += ["", "## Data", "",
          "| market | cache max date | stale (td) | index bad | names bad | bear days TRAIN / TEST | dates with >=30 eligible |",
          "|---|---|---:|---:|---:|---|---:|"]
    for m in markets:
        L.append(f"| {m} | {fresh[m]['max_date']} | {fresh[m]['stale_td']} | {qual[m]['index_bad']:.3f} | {qual[m]['names_bad']:.3f} | "
                 f"{bear['TRAIN'].get(m, 0)} / {bear.get('TEST', {}).get(m, 'n/a')} | {thin[m]:.2f} |")
    if not test_ok:
        L += ["", "**TEST NOT EVALUATED** — the price cache is more than 10 trading days stale in at least one market. "
              "Refresh the cache (new cache key) and re-run; a TEST verdict on stale data would be a verdict on a window that ended before the run."]

    def row(key):
        r = R.get(key)
        if r is None:
            return None
        s = r.summary
        return (f"| {key[0]} | {key[1]} | {key[2]} | {s['n_trades']} | {s['win_rate']:.3f} [{s['win_lo']:.3f},{s['win_hi']:.3f}] | "
                f"{s['sharpe_ann']:+.2f} | {s['max_dd']:.1%} | {s['mean_net']:+.4f} | {s['avg_hold']:.1f} | {s['exposure']:.2f} | {s['cost_drag_per_year']:.2%} |")
    for w in ("TRAIN", "TEST"):
        L += ["", f"## {w} — books", "",
              "| arm | window | variant | trades | net win [CI] | Sharpe | max DD | mean net | hold | exposure | cost/yr |",
              "|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|"]
        for key in sorted(R):
            if key[1] == w and not key[2].startswith("only:"):
                L.append(row(key))
        L += ["", f"### {w} — single-market books (multiplicity cells)", "",
              "| arm | window | variant | trades | net win [CI] | Sharpe | max DD | mean net | hold | exposure | cost/yr |",
              "|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|"]
        for key in sorted(R):
            if key[1] == w and key[2].startswith("only:"):
                L.append(row(key))
    if len(null_sr):
        L += ["", "## Permutation null (score shuffled within each cross-section, full simulator)", "",
              f"- n = {len(null_sr)} · Sharpe mean {np.mean(null_sr):+.2f}, 95th pct {np.percentile(null_sr, 95):+.2f}, max {np.max(null_sr):+.2f}",
              f"- win rate mean {np.mean(null_wr):.3f}, 95th pct {np.percentile(null_wr, 95):.3f}"]
    L += ["", "## Reading this", "",
          "- `ADVANCE` = the user's bar at the point estimate AND every edge condition. `EDGE BELOW BAR` = the edge "
          "conditions hold but the bar does not — a distinct, honest outcome; shadow proceeds. `SHIP NOTHING` = an "
          "edge condition failed. N/A is neither.",
          "- TEST cannot confirm Sharpe 1.5 (SE ~1.25 at this length) or separate 60% from 55% (~600 trades). "
          "This run measures; the forward scorecard decides.",
          "- Ledger: research/results/open_bakeoff_ledger.csv (append-only, keyed by run id)."]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=START)
    ap.add_argument("--train-end", default=TRAIN_END)
    ap.add_argument("--test-start", default=TEST_START)
    ap.add_argument("--markets", default=",".join(MARKETS))
    ap.add_argument("--n-perm", type=int, default=N_PERM)
    ap.add_argument("--slip-mult", type=float, default=1.0)
    ap.add_argument("--floor", type=float, default=XC.MAX_PARTICIPATION)
    ap.add_argument("--synthetic", choices=["null", "positive"], default=None)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--n-days", type=int, default=700, help="synthetic mode only")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    out, md = run(args)
    P.ensure_dirs()
    path = args.out or os.path.join(P.RESULTS, "open_bakeoff.md" if not args.synthetic else f"open_bakeoff_synthetic_{args.synthetic}.md")
    with open(path, "w") as fh:
        fh.write(md)
    print(md)
    print(f"wrote {path}")
    with open(path.replace(".md", ".json"), "w") as fh:
        json.dump({"verdict": out["verdict"], "run_id": out["run_id"],
                   "gate": {k: {"pass": v["pass"], "detail": v["detail"]} for k, v in out["gate"].items()}}, fh, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
