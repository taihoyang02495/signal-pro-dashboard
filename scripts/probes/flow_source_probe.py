"""One-off probe: can GitHub runners reach KR/TW investor-flow sources, and how deep is history?
Prints facts only; writes nothing. Thread: per-market technical signal redesign (2026-12-06)."""
import json, re, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (research probe)"}

def get(url):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
    except Exception as e:
        return getattr(e, "code", "ERR"), str(e)[:200]

print("== robots.txt")
for u in ["https://finance.naver.com/robots.txt", "https://m.stock.naver.com/robots.txt"]:
    s, t = get(u); print(u, s); print(t[:600])

print("== Naver frgn (005930) depth")
for page in [1, 50, 100, 200, 300, 500]:
    s, t = get(f"https://finance.naver.com/item/frgn.naver?code=005930&page={page}")
    dates = re.findall(r"(\d{4}\.\d{2}\.\d{2})", t)
    print(page, s, len(t), dates[:1], dates[-1:] if dates else None)
    time.sleep(1)

print("== Naver mobile API")
for u in ["https://m.stock.naver.com/api/stock/005930/trend?pageSize=5",
          "https://m.stock.naver.com/api/stock/005930/trend?pageSize=5&bizdate=20150105"]:
    s, t = get(u); print(u, s, t[:400])

print("== TWSE T86")
for d in ["20251205", "20120502", "20100104", "20040401"]:
    s, t = get(f"https://www.twse.com.tw/rwd/zh/fund/T86?date={d}&selectType=ALLBUT0999&response=json")
    try:
        j = json.loads(t); print(d, s, j.get("stat"), len(j.get("data", [])), j.get("fields", [])[:6])
    except Exception:
        print(d, s, t[:200])
    time.sleep(3)
