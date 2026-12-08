#!/bin/bash
# Shared setup for the Mac local runners (scripts/local/*.sh).
# Used while GitHub Actions is billing-blocked: the same steps as the
# collect-*.yml / cmp-book.yml / freshness-check.yml jobs, run on the Mac.
#
# Secrets come from ~/.signalpro/env (chmod 600), one `export NAME=value` per
# line: TURSO_DATABASE_URL, TURSO_AUTH_TOKEN required; ANTHROPIC_API_KEY,
# SEC_EDGAR_USER_AGENT, KRX_ID, KRX_PW, HANDOFF_REPO optional.
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO"
export PYTHON="${PYTHON:-$REPO/.venv-local/bin/python}"
LOG_DIR="${SIGNALPRO_LOG_DIR:-$HOME/Library/Logs/signalpro}"
mkdir -p "$LOG_DIR"
ENV_FILE="${SIGNALPRO_ENV:-$HOME/.signalpro/env}"

log() { echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') $*"; }

notify() {  # macOS notification; never fails the run
  /usr/bin/osascript -e "display notification \"$2\" with title \"Signal Pro: $1\"" >/dev/null 2>&1 || true
}

preflight() {
  [ -f "$ENV_FILE" ] || { log "FATAL no $ENV_FILE"; notify "setup" "missing $ENV_FILE"; exit 78; }
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  : "${TURSO_DATABASE_URL:?missing in $ENV_FILE}" "${TURSO_AUTH_TOKEN:?missing in $ENV_FILE}"
  [ -x "$PYTHON" ] || { log "FATAL no venv at $PYTHON"; notify "setup" "no venv"; exit 78; }
  # The 2026-12 lesson: launchd ran python3.14 without exchange_calendars and the
  # calendar code fell back silently. Refuse to run on anything but 3.11 with the deps.
  "$PYTHON" - <<'PY' || { log "FATAL interpreter check failed"; notify "setup" "venv broken (need 3.11 + deps)"; exit 78; }
import sys
assert sys.version_info[:2] == (3, 11), sys.version
import exchange_calendars, yfinance, pandas, numpy, ta  # noqa: F401
PY
  # Mac on a laptop schedule: wait for network after wake (max ~2 min).
  for _ in $(seq 1 24); do
    /usr/bin/curl -s -o /dev/null -m 5 https://query1.finance.yahoo.com && return 0
    sleep 5
  done
  log "WARN network not reachable after 2 min; continuing anyway"
}

# mkdir lock (macOS has no flock). Stale after 3 h.
with_lock() {
  local name="$1"; shift
  local lock="$LOG_DIR/.lock.$name"
  if ! mkdir "$lock" 2>/dev/null; then
    if [ -n "$(find "$lock" -maxdepth 0 -mmin +180 2>/dev/null)" ]; then
      log "stale lock $lock, taking it"; rmdir "$lock" 2>/dev/null; mkdir "$lock" || exit 75
    else
      log "another $name run holds the lock; exiting"; exit 0
    fi
  fi
  trap 'rmdir "'"$lock"'" 2>/dev/null' EXIT
  "$@"
}

step() {  # step NAME CMD... : run, log result, never abort the chain
  local name="$1"; shift
  log "── $name"
  if "$@"; then log "   ok: $name"; return 0
  else local rc=$?; log "   FAIL($rc): $name"; FAILED="${FAILED:-} $name"; return $rc; fi
}
