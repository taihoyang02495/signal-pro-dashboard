#!/usr/bin/env python3
"""KR daily investor net-buy history from Naver's mobile stock API.

Source: m.stock.naver.com/api/stock/{code}/trend (unofficial; robots.txt
disallows automated access -- TY chose this source knowingly on 2026-12-06).
Be polite: one request at a time, >= --sleep seconds apart, stop on errors.

Output (long CSV, one row per code x session):
  code,date,close,foreign_net_qty,organ_net_qty,individual_net_qty,foreign_hold_pct,volume
Quantities are shares; value = qty * close (approximation: close, not VWAP).

  python scripts/flows/naver_kr_flows.py --tickers research/flows/kr_universe.txt \
      --shard 0 --shards 4 --start 2010-01-01 --out out/kr_flows_0.csv.gz
"""
from __future__ import annotations
import argparse, csv, gzip, json, sys, time, urllib.request

URL = "https://m.stock.naver.com/api/stock/{code}/trend?pageSize={n}{biz}"
UA = {"User-Agent": "Mozilla/5.0 (signal-pro research; low rate)"}
COLS = ["code", "date", "close", "foreign_net_qty", "organ_net_qty",
        "individual_net_qty", "foreign_hold_pct", "volume"]


def num(s):
    if s is None:
        return ""
    s = str(s).replace(",", "").replace("%", "").replace("+", "").strip()
    return s


def fetch(code, n, bizdate, retries=3):
    biz = f"&bizdate={bizdate}" if bizdate else ""
    for i in range(retries):
        try:
            req = urllib.request.Request(URL.format(code=code, n=n, biz=biz), headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"  {code} {bizdate} try {i+1}: {e}", file=sys.stderr)
            time.sleep(5 * (i + 1))
    return None


def history(code, start, n, sleep):
    rows, biz, seen = [], None, set()
    while True:
        data = fetch(code, n, biz)
        time.sleep(sleep)
        if not data:
            break
        new = [d for d in data if d.get("bizdate") and d["bizdate"] not in seen]
        if not new:
            break
        for d in new:
            seen.add(d["bizdate"])
            rows.append([code, d["bizdate"], num(d.get("closePrice")),
                         num(d.get("foreignerPureBuyQuant")), num(d.get("organPureBuyQuant")),
                         num(d.get("individualPureBuyQuant")), num(d.get("foreignerHoldRatio")),
                         num(d.get("accumulatedTradingVolume"))])
        oldest = min(d["bizdate"] for d in new)
        if oldest <= start:
            break
        biz = oldest
    return [r for r in rows if r[1] >= start]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", required=True)
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--start", default="2010-01-01")
    ap.add_argument("--page-size", type=int, default=100)
    ap.add_argument("--sleep", type=float, default=0.7)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    start = a.start.replace("-", "")
    codes = [c.strip() for c in open(a.tickers) if c.strip() and not c.startswith("#")]
    codes = [c for i, c in enumerate(sorted(set(codes))) if i % a.shards == a.shard]
    # page size: the API may cap it; measure once
    probe = fetch(codes[0], a.page_size, None) or []
    n = a.page_size if len(probe) >= a.page_size else max(len(probe), 10)
    print(f"shard {a.shard}/{a.shards}: {len(codes)} codes, page size used {n} (asked {a.page_size}, got {len(probe)})")
    t0, empty = time.time(), []
    with gzip.open(a.out, "wt", newline="") as f:
        w = csv.writer(f); w.writerow(COLS)
        for i, c in enumerate(codes, 1):
            rows = history(c, start, n, a.sleep)
            w.writerows(rows)
            if not rows:
                empty.append(c)
            first = min((r[1] for r in rows), default="-")
            print(f"[{i}/{len(codes)}] {c}: {len(rows)} rows, from {first}, {time.time()-t0:.0f}s", flush=True)
    print(f"done. empty: {len(empty)} {empty[:50]}")


if __name__ == "__main__":
    main()
