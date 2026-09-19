# KR alt-data v1 — point-in-time KRX cross-sections, 2017-01-02 → 2026-09-16

Built by `.github/workflows/kr_altdata_backfill.yml` (run 35110450735) plus a
local refill of 2017, from data.krx.co.kr through pykrx 1.2.x with a login.
This orphan branch is a data-only home: GitHub Release assets and Actions
artifacts could not be written from the session that built it, and the
Actions caches expire after 7 idle days. Move these files to a Release
(`data/kr-altdata-v1`) when convenient and delete the branch.

| file | contents |
|---|---|
| `kr-altdata-<year>.tar.gz` | `ohlcv_<year>.csv`, `mcap_<year>.csv`, `fund_<year>.csv`, `flows_<year>.csv` — both boards, every session |
| `universe_pit.csv` | month-end top-300 mcap ∪ KOSPI200 ∪ KOSDAQ150, delisted names kept (118 month-ends) |
| `index_kospi.csv` | KOSPI (1001) OHLCV |
| `SHA256SUMS` | checksums |

Known gaps: 2017 fundamentals lack the KOSDAQ half through 2017-02-28 and
flows through 2017-06-28 (row rail set too high at the time; fixed). Two
2026 dates the exchange calendar lists as sessions (06-03, 07-17) were
holidays and are present as zero-volume rows; the loader drops them.
KRX encodes losses as EPS = 0 and negative book as BPS = 0.

Restore:

    mkdir -p research/data/altdata/kr && cd research/data/altdata/kr
    for y in $(seq 2017 2026); do tar -xzf ../../../../kr-altdata-$y.tar.gz; done
    cp ../../../../universe_pit.csv ../../../../index_kospi.csv .
