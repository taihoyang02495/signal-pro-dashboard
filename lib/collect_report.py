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
                                               and UNPUBLISHED
  * the run confirmed nothing new to write  -> heartbeat (it ran and did its job)
  * the run found the session not published
    yet by Yahoo and had nothing stored     -> heartbeat + UNPUBLISHED warning
  * the run tried, wrote nothing, and had
    nothing already stored to fall back on  -> ZERO_PROCESSED page, no heartbeat

A heartbeat means "this step ran to completion", not "this step wrote data".
Whether the data itself is current is the freshness check's separate rule
(latest snapshot older than MAX_AGE_DAYS), so a collector stuck skipping a
session it never actually stored — or waiting forever on a close Yahoo never
publishes — is still caught there.
"""

from __future__ import annotations

import logging

from lib.alerts import ensure_tables, heartbeat, raise_alert, resolve_alert

log = logging.getLogger(__name__)


def report_run(market: str, *, processed: int, failed: int = 0, skipped: int = 0,
               inflections: int = 0, session: str | None = None, pending: int = 0) -> str:
    """Record the outcome of one collection run. Returns what was recorded:
    'heartbeat', 'noop', 'pending', 'page', or 'error' (the pager itself failed).

    Never raises — the pager must not be able to break the collector it watches.
    """
    where = f" for {session}" if session else ""
    try:
        ensure_tables()
        if processed > 0:
            heartbeat("collect", market, rows=processed, session=session,
                      note=f"{failed} failed, {inflections} inflections"
                           + (f", {pending} pending{where}" if pending else ""))
            resolve_alert("collect", "ZERO_PROCESSED", market)
            resolve_alert("collect", "UNPUBLISHED", market)
            return "heartbeat"
        if skipped > 0:
            # Nothing new, but the session is already stored — a completed run.
            # ZERO_PROCESSED is left alone: only a run that writes may clear it.
            heartbeat("collect", market, rows=0, session=session,
                      note=f"no new session: {skipped} tickers already stored{where}"
                           + (f", {pending} pending" if pending else "")
                           + (f", {failed} failed" if failed else ""))
            return "noop"
        if pending > 0:
            # Yahoo has not published a complete bar for the session yet. The run
            # did its job by NOT back-dating yesterday; the next run retries.
            heartbeat("collect", market, rows=0, session=session,
                      note=f"session{where} not published yet: {pending} pending"
                           + (f", {failed} failed" if failed else ""))
            raise_alert("collect", "UNPUBLISHED", market=market, severity="warn",
                        message=f"{market}: no complete bar{where} yet for {pending} "
                                f"tickers — nothing written; the next run retries",
                        context={"pending": pending, "session": session})
            return "pending"
        raise_alert("collect", "ZERO_PROCESSED", market=market,
                    message=f"{market}: 0 tickers processed, {failed} failed",
                    context={"failed": failed})
        return "page"
    except Exception as e:                      # noqa: BLE001
        log.warning(f"[{market}] heartbeat failed: {e}")
        return "error"
