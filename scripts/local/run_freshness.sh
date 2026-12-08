#!/bin/bash
# run_freshness.sh — scripts/freshness_check.py (dead-man's switch) on the Mac.
# In the cloud a failure mailed via GitHub; here it raises a macOS notification.
source "$(dirname "$0")/common.sh"
main() {
  preflight
  if ! "$PYTHON" scripts/freshness_check.py; then notify freshness "stale or thin data: see $LOG_DIR/freshness.log"; exit 1; fi
}
with_lock freshness main
