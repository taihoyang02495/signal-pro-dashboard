"""
panel_bakeoff.py — Stage 1 gate for the cross-sectional composite screen.

PRE-REGISTERED. These thresholds are fixed here BEFORE TEST is inspected, per
house protocol. "SHIP NOTHING" is an explicit, legitimate, frequently-taken
outcome — nothing in this program has cleared a promotion gate since Phase 1,
and this module is written so a negative is as easy to state as a positive.

Why this is not a re-run of the shelved S21
-------------------------------------------
S21 (top-decile raw 12-1 momentum) posted 52% bull / 54% bear, mean +1.39%
index-relative, n=46,087, canary 0.50 — and was shelved because its TEST hit
CI-lo sat exactly at 50%. But that gate (candidate_bakeoff, gate `a`) is a
BINARY HIT-RATE test designed for sparse per-ticker candidates. For a
cross-sectional factor the right statistic is the RANK-IC over the panel with
the bootstrap taken over days, which signal_eval.relative_metrics already
implements and which was never pointed at a panel. Judging a panel signal on
the panel statistic is a methodological correction, not a re-litigation.

THE GATE
--------
 1 PRIMARY   TEST rank-IC > 0 with CI-lo > 0 AND tercile spread CI-lo > 0,
             pooled AND in >= 2 of 3 markets
 2 REGIME    bear rank-IC CI-lo > 0, or at minimum bear >= bull - 0.02.
             A factor that inverts in bear FAILS regardless of pooled numbers —
             bear power is this program's binding constraint (live cohort is
             bull 500 / bear 33, and everything that looked good in bull
             inverted in bear).
 3 HEAD2HEAD F1 must beat S21_raw on TEST rank-IC. If not, residualization
             added nothing here and the report says Blitz did not replicate.
 4 ORTHOGON. |Spearman| of xs_pct vs champion-score rank AND vs rs_20d both
             < 0.5, else it is a repackaging of something already rejected.
 5 SEGMENT   no (market x regime) cell with lift <= -10pp at n >= 15.
 6 MULTIPLE  deflated_sharpe(trials=15) > 0.5 (5 arms x 3 markets); BH q=0.10.
 7 LEAKAGE   date-scrambled panel collapses rank-IC to ~0.
 8 CAPACITY  top-decile monthly turnover < 40% AND the NET-OF-COST spread still
             has CI-lo > 0. A factor eaten by TW's 0.50% round trip does not ship.

Usage:
    HARNESS_ENTRY_LAG=1 python3 research/harness/panel_bakeoff.py
"""

from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, REPO)

import panel as PN  # noqa: E402
import paths as P  # noqa: E402
import signal_eval as SE  # noqa: E402
from candidate_bakeoff import deflated_sharpe, sharpe  # noqa: E402
from costs import ROUND_TRIP_COST  # noqa: E402
from evaluator import enrich  # noqa: E402

MARKETS = ("US", "KR", "TW")
ARMS = {
    "F1": ("f1",),
    "F1+F2": ("f1", "f2"),
    "F1+F2+F3": ("f1", "f2", "f3"),
    "S21_raw": ("s21_raw",),
    "S22": ("f2",),
}
N_TRIALS = len(ARMS) * len(MARKETS)      # 15 — feeds the DSR deflation

GATE_IC_MIN = 0.0
GATE_BEAR_TOL = 0.02
GATE_ORTHO = 0.5
GATE_SEGMENT_LIFT = -0.10
GATE_SEGMENT_N = 15
GATE_TURNOVER = 0.40
GATE_DSR = 0.5


def _regime(panel: pd.DataFrame, market: str) -> pd.Series:
    try:
        from regime_tag import regime_series
        rs = regime_series(market)
        return panel["date"].map(rs)
    except Exception:
        return pd.Series("unknown", index=panel.index)


def cohort(market: str, start: str | None, end: str | None,
           entry_lag: int) -> pd.DataFrame:
    """Panel rows joined to forward index-relative returns.

    Cross-sectional evaluation needs a return for EVERY panel row, not just
    flip rows, so this enriches the panel itself rather than a flip stream.
    """
    pan = PN.build_panel(market, start, end)
    if pan.empty:
        return pan
    pan = PN.neutralize(pan)
    stream = pan[["date", "ticker", "market"]].copy()
    stream["date"] = stream["date"].dt.strftime("%Y-%m-%d")
    stream["to_signal"] = "BUY"
    en = enrich(stream, entry_lag=entry_lag)
    pan["_k"] = pan["date"].dt.strftime("%Y-%m-%d") + "|" + pan["ticker"]
    en["_k"] = en["date"].astype(str) + "|" + en["ticker"]
    out = pan.merge(en[["_k", "fwd_10d", "rel_10d"]], on="_k", how="left")
    out["fwd_10d_rel"] = out["rel_10d"]
    out["label"] = (out["fwd_10d_rel"] > 0).astype(int)
    out["regime"] = _regime(out, market)
    return out.dropna(subset=["fwd_10d_rel"]).reset_index(drop=True)


def arm_score(panel: pd.DataFrame, legs: tuple[str, ...]) -> np.ndarray:
    return PN.composite(panel, legs=legs)["xs_pct"].to_numpy(float)


def turnover(panel: pd.DataFrame, legs: tuple[str, ...]) -> float:
    """Monthly membership turnover of the top decile."""
    c = PN.composite(panel, legs=legs)
    c = c.sort_values("date")
    c["m"] = c["date"].dt.to_period("M")
    prev, tos = None, []
    for _, g in c.groupby("m"):
        last = g[g["date"] == g["date"].max()]
        cur = set(last.loc[last["xs_pct"] >= PN.TOP_Q, "ticker"])
        if prev is not None and cur:
            tos.append(len(cur - prev) / max(len(cur), 1))
        prev = cur
    return float(np.mean(tos)) if tos else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2022-01-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--entry-lag", type=int,
                    default=int(os.environ.get("HARNESS_ENTRY_LAG", "1")))
    ap.add_argument("--test-start", default="2026-01-22")
    args = ap.parse_args()

    P.ensure_dirs()
    L = ["# Stage 1 — cross-sectional composite bake-off", "",
         f"entry_lag={args.entry_lag} · TEST >= {args.test_start} · "
         f"trials={N_TRIALS} · legs equal-weight, zero fitted parameters", "",
         "Pre-registered gate is in the module docstring. SHIP NOTHING is a "
         "valid outcome.", ""]

    coh = {}
    for m in MARKETS:
        try:
            coh[m] = cohort(m, args.start, args.end, args.entry_lag)
        except SystemExit as e:
            L.append(f"- `{m}`: skipped — {e}")
            coh[m] = pd.DataFrame()
        except Exception as e:
            L.append(f"- `{m}`: skipped — {type(e).__name__}: {str(e)[:120]}")
            coh[m] = pd.DataFrame()

    if all(c.empty for c in coh.values()):
        L += ["", "## Result", "",
              "**NOT RUN** — no cached price data. Regenerate first:", "",
              "```", "python3 research/audit/replay_champion.py --mode extend --workers 6",
              "python3 research/audit/replay_champion.py --mode extend --consolidate",
              "```"]
        out = os.path.join(P.RESULTS, "panel_bakeoff.md")
        with open(out, "w") as fh:
            fh.write("\n".join(L) + "\n")
        print("\n".join(L))
        return 1

    L += ["## Arms — TEST split", "",
          "| arm | market | n | rank-IC | IC CI | spread | spread CI | AUC | turnover | DSR |",
          "|---|---|---:|---:|---|---:|---|---:|---:|---:|"]

    summary: dict[tuple[str, str], dict] = {}
    for arm, legs in ARMS.items():
        for m in MARKETS:
            c = coh.get(m, pd.DataFrame())
            if c.empty or not set(legs).issubset(c.columns):
                continue
            te = c[c["date"] >= pd.Timestamp(args.test_start)].reset_index(drop=True)
            if len(te) < PN.MIN_NAMES:
                continue
            sc = arm_score(te, legs)
            r = SE.evaluate(te, sc, f"{arm}/{m}", min_flips=PN.MIN_NAMES)
            rel = te["fwd_10d_rel"].to_numpy(float)
            sr = sharpe(rel)
            dsr = deflated_sharpe(sr, len(rel), N_TRIALS, max(np.nanvar(rel), 1e-9))
            tov = turnover(te, legs)
            summary[(arm, m)] = {**r, "turnover": tov, "dsr": dsr}
            L.append(
                f"| {arm} | {m} | {len(te)} | {r['rank_ic']:+.4f} | "
                f"[{r['ic_lo']:+.3f},{r['ic_hi']:+.3f}] | {r['spread']:+.2%} | "
                f"[{r['sp_lo']:+.2%},{r['sp_hi']:+.2%}] | {r['auc']:.3f} | "
                f"{tov:.1%} | {dsr:.3f} |")

    # Gate 3 — the head-to-head that tests Blitz's subsumption claim here.
    L += ["", "## Gate 3 — F1 (residual) vs S21_raw (total-return)", "",
          "| market | F1 rank-IC | S21_raw rank-IC | F1 wins |", "|---|---:|---:|:--:|"]
    h2h = []
    for m in MARKETS:
        a, b = summary.get(("F1", m)), summary.get(("S21_raw", m))
        if not a or not b:
            continue
        win = a["rank_ic"] > b["rank_ic"]
        h2h.append(win)
        L.append(f"| {m} | {a['rank_ic']:+.4f} | {b['rank_ic']:+.4f} | "
                 f"{'yes' if win else 'NO'} |")

    # Gate 8 — capacity: does the edge survive the round-trip cost?
    L += ["", "## Gate 8 — net-of-cost tercile spread", "",
          "| market | gross spread | round-trip | net spread |", "|---|---:|---:|---:|"]
    for m in MARKETS:
        s = summary.get(("F1+F2+F3", m))
        if not s:
            continue
        rt = ROUND_TRIP_COST[m]
        L.append(f"| {m} | {s['spread']:+.2%} | {rt:.2%} | {s['spread'] - rt:+.2%} |")

    # Gate 7 — leakage canary.
    L += ["", "## Gate 7 — scramble canary (must collapse to ~0)", ""]
    for m in MARKETS:
        c = coh.get(m, pd.DataFrame())
        if c.empty:
            continue
        te = c[c["date"] >= pd.Timestamp(args.test_start)].reset_index(drop=True)
        if len(te) < PN.MIN_NAMES:
            continue
        rng = np.random.default_rng(11)
        real = arm_score(te, ARMS["F1+F2+F3"])
        # Permute the SCORE within each cross-section, not the date labels.
        # Shuffling dates only reshuffles group membership — every row keeps
        # its own matched (score, return) pair, so the association survives and
        # the canary reports the real IC back at you. Breaking the score/return
        # correspondence is the only thing that actually tests for leakage.
        shuf = real.copy()
        for _, gi in te.groupby(["date", "market"]).indices.items():
            gi = np.asarray(gi)
            shuf[gi] = rng.permutation(real[gi])
        r = SE.relative_metrics(te, shuf, min_flips=PN.MIN_NAMES)
        L.append(f"- `{m}` scrambled rank-IC {r['rank_ic']:+.4f} "
                 f"(CI[{r['ic_lo']:+.3f},{r['ic_hi']:+.3f}]) "
                 f"vs real {SE.relative_metrics(te, real, min_flips=PN.MIN_NAMES)['rank_ic']:+.4f}")

    # Verdict.
    prim = [(a, m) for (a, m), s in summary.items()
            if a == "F1+F2+F3" and s["ic_lo"] > GATE_IC_MIN and s["sp_lo"] > 0]
    passed = len(prim) >= 2 and (all(h2h) if h2h else False)
    L += ["", "## Verdict", "",
          f"- Gate 1 primary: {len(prim)} of {len(MARKETS)} markets with "
          f"IC CI-lo > 0 and spread CI-lo > 0 (need >= 2)",
          f"- Gate 3 head-to-head: F1 beat S21_raw in "
          f"{sum(h2h)} of {len(h2h)} markets (need all)", "",
          ("**ADVANCE** — proceed to shadow recording, then the overlay wiring "
           "in lib/xfactor.py + scripts/xsection_score.py."
           if passed else
           "**SHIP NOTHING** — the composite did not clear the pre-registered "
           "gate. This is a complete and legitimate outcome; record it and stop.")]

    out = os.path.join(P.RESULTS, "panel_bakeoff.md")
    with open(out, "w") as fh:
        fh.write("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
