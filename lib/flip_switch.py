"""flip_switch.py — one switch for the 12-strategy flip (inflection) pipeline.

TY 2026-12-09: stop generating 12-strategy flips. Off unless the environment
says FLIPS_ENABLED=true (the workflows do not set it, so the cloud runs are off). When off:
  * collect_signals.py still writes daily_snapshots, strategy rows and
    trend_states, but no inflection_events rows;
  * scripts/model_portfolio.py (the Phase 1 flip book, a step of collect-*.yml)
    exits 0 without deciding, so the book stays frozen as it stands;
  * lib/alerts.py does not expect a flip_book heartbeat, so the stopped book
    does not page.
Turn it back on by setting FLIPS_ENABLED=true in the collect and freshness
workflows' env (or reverting this change); nothing is deleted.
"""
import os


def flips_enabled() -> bool:
    return os.environ.get("FLIPS_ENABLED", "false").strip().lower() == "true"
