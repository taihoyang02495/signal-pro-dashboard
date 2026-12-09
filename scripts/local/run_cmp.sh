#!/bin/bash
# run_cmp.sh — .github/workflows/cmp-book.yml on the Mac (live weekly + shadow monthly).
# The whole history is replayed each run, so extra runs are harmless.
source "$(dirname "$0")/common.sh"
main() {
  preflight
  step cmp_live "$PYTHON" scripts/cmp_book.py
  step cmp_shadow "$PYTHON" scripts/cmp_book.py --book shadow
  [ -z "${FAILED:-}" ] || { notify cmp "failed:${FAILED}"; exit 1; }
}
with_lock cmp main
