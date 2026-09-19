"""
paths.py — one place that knows where the research data and the signal DB live.

Why this exists
---------------
Four modules hard-coded an absolute macOS path to a local SQLite file
(`~/.../signals.db`): `regime_tag`, `retrospective_gate3`,
`audit/replay_champion`, `audit/forward_returns_audit`. Anywhere but that one
laptop they raise `sqlite3.OperationalError` at import-of-main, so the whole
harness is unrunnable in CI, in a container, or on a second machine.

Resolution order is deliberate — local first, cloud second:

  data dir   $SIGNAL_PRO_RESEARCH_DATA  →  <repo>/research/data
  signal DB  $SIGNAL_PRO_DB  →  legacy macOS path (if it happens to exist)  →
             Turso over HTTP  →  raise with a message naming the fix

The Turso leg is not a nicety. `research/data/` is gitignored and regenerable,
so a fresh checkout has NO local SQLite at all, and the cloud DB is then the
only source for the ticker universe and the live flip cohort. Credentials come
from `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN`, falling back to a
`research/data/.env.turso` dotfile — the same two-step `scripts/daily_screening.py`
uses, so one set of credentials serves both.

`snapshots()` / `inflections()` return identical DataFrames whichever leg
served them, so callers never branch on the source.
"""

from __future__ import annotations

import os
import sqlite3
import sys

import pandas as pd

HARNESS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HARNESS))

DATA = os.environ.get("SIGNAL_PRO_RESEARCH_DATA",
                      os.path.join(REPO, "research", "data"))

PRICES_REPLAY = os.path.join(DATA, "prices_replay")
PRICES = os.path.join(DATA, "prices")
REPLAY = os.path.join(DATA, "replay")
AUDIT = os.path.join(DATA, "audit")
ALTDATA = os.path.join(DATA, "altdata")
RESULTS = os.path.join(REPO, "research", "results")

# Kept only so an existing laptop checkout keeps working unchanged.
# expanduser: os.path.exists / sqlite3.connect do not expand "~" themselves.
_LEGACY_DB = os.path.expanduser("~/ClaudeTY/Signal Pro Batch/data/signals.db")

_ENV_FILE = os.path.join(DATA, ".env.turso")


def ensure_dirs() -> None:
    for d in (DATA, PRICES_REPLAY, PRICES, REPLAY, AUDIT, ALTDATA, RESULTS):
        os.makedirs(d, exist_ok=True)


def local_db() -> str | None:
    """Path to a readable local SQLite signals DB, or None."""
    cand = os.environ.get("SIGNAL_PRO_DB") or _LEGACY_DB
    return cand if cand and os.path.exists(cand) else None


def _load_env_file() -> None:
    """Populate TURSO_* from research/data/.env.turso if not already set."""
    if os.environ.get("TURSO_DATABASE_URL") or not os.path.exists(_ENV_FILE):
        return
    try:
        with open(_ENV_FILE) as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))
    except OSError:
        pass


def have_turso() -> bool:
    _load_env_file()
    return bool(os.environ.get("TURSO_DATABASE_URL")
                and os.environ.get("TURSO_AUTH_TOKEN"))


def _turso_query(sql: str, args: list | None = None) -> pd.DataFrame:
    """Run a read query against Turso via the production HTTP client."""
    _load_env_file()
    if REPO not in sys.path:
        sys.path.insert(0, REPO)
    from lib.turso_db import _rows_to_dicts, execute  # noqa: PLC0415

    return pd.DataFrame(_rows_to_dicts(execute(sql, args or [])))


def _sqlite_query(sql: str, args: list | None = None) -> pd.DataFrame:
    con = sqlite3.connect(local_db())
    try:
        return pd.read_sql_query(sql, con, params=args or [])
    finally:
        con.close()


def query(sql: str, args: list | None = None) -> pd.DataFrame:
    """Read from local SQLite if present, else Turso. Same shape either way."""
    if local_db():
        return _sqlite_query(sql, args)
    if have_turso():
        return _turso_query(sql, args)
    raise RuntimeError(
        "No signal DB available. Set SIGNAL_PRO_DB to a local signals.db, or "
        "set TURSO_DATABASE_URL + TURSO_AUTH_TOKEN (or create "
        f"{_ENV_FILE}) to read the cloud DB."
    )


def _where(market: str | None, since: str | None) -> tuple[str, list]:
    cl, args = [], []
    if market:
        cl.append("market = ?")
        args.append(market)
    if since:
        cl.append("date >= ?")
        args.append(since)
    return (" WHERE " + " AND ".join(cl) if cl else ""), args


def snapshots(market: str | None = None, since: str | None = None,
              columns: str = "*") -> pd.DataFrame:
    w, args = _where(market, since)
    return query(f"SELECT {columns} FROM daily_snapshots{w}", args)


def inflections(market: str | None = None, since: str | None = None) -> pd.DataFrame:
    w, args = _where(market, since)
    return query(f"SELECT * FROM inflection_events{w}", args)


def universe(min_days: int = 0) -> pd.DataFrame:
    """ticker | market | days | live_days — the replay/panel universe."""
    df = query(
        """SELECT ticker, market, COUNT(*) AS days,
                  SUM(CASE WHEN date >= '2026-02-02' THEN 1 ELSE 0 END) AS live_days
           FROM daily_snapshots GROUP BY ticker, market""")
    for c in ("days", "live_days"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)
    return df[df["days"] >= min_days] if min_days else df


def source() -> str:
    """Which leg query() will use — for report headers and debugging."""
    if local_db():
        return f"sqlite:{local_db()}"
    if have_turso():
        return "turso:" + os.environ.get("TURSO_DATABASE_URL", "")[:48]
    return "none"


if __name__ == "__main__":
    print(f"REPO   {REPO}")
    print(f"DATA   {DATA}  (exists={os.path.isdir(DATA)})")
    print(f"source {source()}")
    if source() != "none":
        u = universe()
        print(f"universe {len(u)} tickers, markets={sorted(u.market.unique())}")
