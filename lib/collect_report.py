"""
How a collection run reports itself to the pager (lib/alerts.py).

One function, called from every exit of collect_market(), so no path can finish
without saying so. That was the gap found on 2026-09-27: a run that found every
ticker already stored for the session returned early, before the heartbeat, and
wrote nothing. Every weekend and holiday therefore read as silence, the
SILENT_collect alarm stayed open for reasons that were not failures, and an alarm
that is open for ordinary reasons is an alarm people learn to ignore — the
KR/TW stopgap was broken for four days while that one paged.

The rule:
  * the run wrote rows                      -> heartbeat, clear ZERO_PROCESSED
  * the run confirmed nothing new to write  -> heartbeat (it ran and did its job)
  * the run tried, wrote nothing, and had
    nothing already stored to fall back on  -> ZERO_PROCESSED page, no heartbeat

A heartbeat means "this step ran to completion", not "this step wrote data".
Whether the data itself is current is the freshness check's separate rule
(latest snapshot older than MAX_AGE_DAYS), so a collector stuck skipping a
session it never actually stored is still caught there.
"""

from __future__ import annotations

import logging

from lib.alerts import ensure_tables, heartbeat, raise_alert, resolve_alert

log = logging.getLogger(__name__)


def report_run(market: str, *, processed: int, failed: int = 0, skipped: int = 0,
               inflections: int = 0, session: str | None = None) -> str:
    """Record the outcome of one collection run. Returns what was recorded:
    'heartbeat', 'noop', 'page', or 'error' (the pager itself failed).

    Never raises — the pager must not be able to break the collector it watches.
    """
    try:
        ensure_tables()
        if processed > 0:
            heartbeat("collect", market, rows=processed,
                      note=f"{failed} failed, {inflections} inflections")
            resolve_alert("collect", "ZERO_PROCESSED", market)
            return "heartbeat"
        if skipped > 0:
            # Nothing new, but the session is already stored — a completed run.
            # ZERO_PROCESSED is left alone: only a run that writes may clear it.
            where = f" for {session}" if session else ""
            heartbeat("collect", market, rows=0,
                      note=f"no new session: {skipped} tickers already stored{where}"
                           + (f", {failed} failed" if failed else ""))
            return "noop"
        raise_alert("collect", "ZERO_PROCESSED", market=market,
                    message=f"{market}: 0 tickers processed, {failed} failed",
                    context={"failed": failed})
        return "page"
    except Exception as e:                      # noqa: BLE001
        log.warning(f"[{market}] heartbeat failed: {e}")
        return "error"
