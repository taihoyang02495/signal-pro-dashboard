#!/bin/bash
# run_market.sh US|KR|TW — one market's collect job, step for step as
# .github/workflows/collect-<m>.yml, on the Mac. Safe to run repeatedly:
# the collector skips tickers already stored for the session (skip-gate) and
# only a closed session is ever collected (lib/collect_session.py), so the
# extra fires that replace watchdog.yml are no-ops once a session is complete.
source "$(dirname "$0")/common.sh"
M="${1:?usage: run_market.sh US|KR|TW}"
case "$M" in US) N=250;; KR) N=150;; TW) N=100;; *) echo "bad market"; exit 64;; esac

main() {
  preflight
  log "=== $M local run (repo $(git rev-parse --short HEAD 2>/dev/null))"
  # Collect is the one hard step; the rest are continue-on-error in the workflow too.
  step collect "$PYTHON" scripts/collect_signals.py --market "$M" --n "$N" --skip-trades
  # Mirror the checkout's own workflow: a step a later PR drops from
  # collect-<m>.yml (#93 drops handoff, shadow_emit, xsection, kr_altdata)
  # drops here too, so the Mac never runs more than the cloud job would.
  WF=".github/workflows/collect-$(echo "$M" | tr '[:upper:]' '[:lower:]').yml"
  if grep -q "handoff_push.sh" "$WF"; then step handoff bash scripts/handoff_push.sh "$M"; fi
  if grep -q "shadow_emit.py" "$WF"; then step shadow_emit "$PYTHON" scripts/shadow_emit.py --market "$M"; fi
  if grep -q "xsection_score.py" "$WF"; then
    step xsection "$PYTHON" scripts/xsection_score.py --market "$M"
  fi
  if [ "$M" = KR ] && [ -n "${KRX_ID:-}" ] && grep -q "kr_altdata_daily.py" "$WF"; then
    step kr_altdata "$PYTHON" scripts/kr_altdata_daily.py
  fi
  step fill_gaps "$PYTHON" scripts/fill_gaps.py --market "$M" --recent 3
  step model_portfolio "$PYTHON" scripts/model_portfolio.py --market "$M"
  # SignalDB daily stats (draft PR #93): runs only once that script is on this checkout.
  if [ -f scripts/signaldb_daily.py ]; then
    step signaldb_daily "$PYTHON" scripts/signaldb_daily.py --market "$M"
  fi
  if [ -n "${FAILED:-}" ]; then notify "$M" "failed:${FAILED}"; log "=== $M done with failures:${FAILED}"; exit 1; fi
  log "=== $M done"
}
with_lock "market_$M" main
