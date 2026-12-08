#!/usr/bin/env python3
"""TW daily institutional (三大法人) net-buy by stock from TWSE T86, public data.

TWSE serves T86 from 2012-05-02. Column names changed over time (foreign
investors were split from foreign dealers later); this keeps every column
as published plus a normalised set:
  date,code,name,foreign_net,trust_net,dealer_net,total_net   (shares)
Polite: one request every --sleep seconds (TWSE throttles bursts).

  python scripts/flows/twse_t86_flows.py --start 2012-05-02 --end 2016-12-31 --out out/tw_flows_a.csv.gz
"""
from __future__ import annotations
import argparse, csv, datetime as dt, gzip, json, sys, time, urllib.request

URL = "https://www.twse.com.tw/rwd/zh/fund/T86?date={d}&selectType=ALLBUT0999&response=json"
UA = {"User-Agent": "Mozilla/5.0 (signal-pro research; low rate)"}


def n(s):
    try:
        return int(str(s).replace(",", "").strip())
    except ValueError:
        return None


def first(fields, row, names):
    """Value of the first column whose name starts with one of `names` (in order)."""
    for want in names:
        for f, v in zip(fields, row):
            if f.startswith(want):
                return n(v)
    return ""


FOREIGN = ("外陸資買賣超股數", "外資買賣超股數")   # excl. foreign dealers where split
TRUST = ("投信買賣超股數",)
DEALER = ("自營商買賣超股數",)                   # aggregate (first match = total column)
TOTAL = ("三大法人買賣超股數",)


def fetch(d, retries=4):
    for i in range(retries):
        try:
            req = urllib.request.Request(URL.format(d=d), headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"  {d} try {i+1}: {e}", file=sys.stderr)
            time.sleep(20 * (i + 1))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--sleep", type=float, default=2.5)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    import exchange_calendars as xc
    sessions = xc.get_calendar("XTAI").sessions_in_range(a.start, a.end)
    ok = bad = 0
    with gzip.open(a.out, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "code", "name", "foreign_net", "trust_net", "dealer_net", "total_net"])
        seen_fields = set()
        for s in sessions:
            d = s.strftime("%Y%m%d")
            j = fetch(d)
            time.sleep(a.sleep)
            if not j or j.get("stat") != "OK" or not j.get("data"):
                bad += 1
                print(f"{d}: {None if not j else j.get('stat')}", flush=True)
                continue
            fl = j["fields"]
            if tuple(fl) not in seen_fields:
                seen_fields.add(tuple(fl)); print(f"{d}: fields {fl}", flush=True)
            for row in j["data"]:
                foreign = first(fl, row, FOREIGN)
                trust = first(fl, row, TRUST)
                dealer = first(fl, row, DEALER)
                total = first(fl, row, TOTAL)
                w.writerow([d, row[0].strip(), row[1].strip(), foreign, trust, dealer, total])
            ok += 1
            if ok % 50 == 0:
                print(f"{d}: ok {ok}, bad {bad}, rows/day {len(j['data'])}", flush=True)
    print(f"done: {ok} sessions ok, {bad} not OK")


if __name__ == "__main__":
    main()
