#!/bin/bash
# run_book.sh — the hourly Phase 1 book backup (scripts/model_portfolio.py, all
# markets), replacing the older com.signalpro.model-portfolio job that ran an
# out-of-date checkout on Python 3.9. The per-market runs also decide right
# after collect; this catches a session that lands between them.
source "$(dirname "$0")/common.sh"
main() {
  preflight
  for M in US KR TW; do step "book_$M" "$PYTHON" scripts/model_portfolio.py --market "$M"; done
  [ -z "${FAILED:-}" ] || { notify book "failed:${FAILED}"; exit 1; }
}
with_lock book main
