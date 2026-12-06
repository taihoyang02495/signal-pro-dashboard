"""Live checklist scores for the checklist model portfolio (lib/cmp_book.py).

Same scoring as the research (fs_screen.py with the TRAIN parameters in
research/results/fs/train_choices.json), evaluated at one month-end:

    FS_DATA=/path/to/panel python research/harness/fs_live.py 2026-11-30 OUTDIR

Writes OUTDIR/{US,KR,TW}_checklist_YYYYMMDD.csv: every universe name with its
eight factor z-scores, the two layer scores, the composite, sector percentiles,
the investable flag and the Yahoo ticker the dashboard uses. Bloomberg-derived:
keep OUTDIR outside the repo (research/data is gitignored).
"""
from __future__ import annotations

import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import fs_panel  # noqa: E402
import fs_screen as fs  # noqa: E402

HERE = os.path.dirname(__file__)
PARAMS = json.load(open(os.path.join(HERE, "..", "results", "fs", "train_choices.json")))["params"]


def yahoo(ticker: str, mkt: str) -> str:
    code = ticker.split()[0]
    if mkt == "KR":
        return code + ".KS"
    if mkt == "TW":
        return code + ".TW"
    return code.replace("/", "-")


def score(P: pd.DataFrame, mkt: str, date: pd.Timestamp, n: int = 20) -> pd.DataFrame:
    P = P[P["date"] == date].reset_index(drop=True)
    if P.empty:
        raise SystemExit(f"{mkt}: no panel rows at {date.date()}")
    F = fs.factor_scores(P, PARAMS)
    df = P[["ticker", "sector", "mcap", "adv"]].copy()
    for c in F.columns:
        df[c] = F[c].values
    for layer, facs in fs.LAYERS.items():
        s = F[facs].mean(axis=1, skipna=True)
        df["F" if layer == "fundamental" else "S"] = ((s - s.mean()) / s.std()).values
    df["score"] = fs.composite(P, F, fs.CANDIDATES["FS"], None, None).values
    df["investable"] = fs.investable(P, n, mkt).values
    df["yticker"] = df["ticker"].map(lambda t: yahoo(t, mkt))
    df["F_pct"] = df.groupby("sector")["F"].rank(pct=True) * 100
    df["S_pct"] = df.groupby("sector")["S"].rank(pct=True) * 100
    ok = df["investable"] & df["score"].notna()
    df["rank"] = df.loc[ok, "score"].rank(ascending=False, method="first")
    return df


def main() -> None:
    date = pd.Timestamp(sys.argv[1])
    out = sys.argv[2]
    os.makedirs(out, exist_ok=True)
    st = fs_panel.static()
    names = st["NAME"] if "NAME" in st else None
    for m in ["US", "KR", "TW"]:
        pk = os.path.join(os.environ.get("FS_CACHE", ""), f"{m}.pkl")
        P = pd.read_pickle(pk) if os.environ.get("FS_CACHE") and os.path.exists(pk) else fs_panel.build(m)
        df = score(P, m, date)
        if names is not None:
            df["name"] = df["ticker"].map(names)
        p = os.path.join(out, f"{m}_checklist_{date:%Y%m%d}.csv")
        df.to_csv(p, index=False)
        print(m, len(df), "names,", int(df["rank"].notna().sum()), "ranked ->", p)


if __name__ == "__main__":
    main()
