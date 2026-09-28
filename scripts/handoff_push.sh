#!/bin/bash
# handoff_push.sh MARKET [REF_DATE] — hand one market's screening over to INVESTMENTS.
#
# Enrich the session's flipped tickers, render its digest, and push it — plus
# the staging proposal when the digest is actionable — to the investments-handoff
# bridge repo, where the Mac's screening_fetch.py picks it up. Then record a
# `handoff` heartbeat, so a handoff that stops is paged like any other step.
#
# Why this is a script and not a workflow step any more: it lived only inside the
# hosted collect jobs. When those were billing-blocked (2026-09-16) the Mac
# stopgap kept the database current but nothing handed the screening over, and
# nothing said so — INVESTMENTS saw no new screening for 12 days while every
# status surface read "ok". One implementation now serves the cloud jobs and the
# Mac, and it beats.
#
# REF_DATE defaults to the newest session STORED for the market — never a
# session the collector is still waiting on (pending closes), which would render
# an empty digest.
#
# Environment:
#   TURSO_DATABASE_URL, TURSO_AUTH_TOKEN   required
#   PYTHON                                 interpreter (default: python3)
#   HANDOFF_REPO                           bridge URL (default: the user's repo, SSH)
#   INVESTMENTS_HANDOFF_DEPLOY_KEY         optional SSH deploy key (the cloud jobs);
#                                          without it the default SSH identity is used
#   ANTHROPIC_API_KEY, SEC_EDGAR_USER_AGENT  optional, passed to the enrichment
#   HANDOFF_SKIP_ENRICH=1                  skip the enrichment step
set -euo pipefail

MARKET="${1:?usage: handoff_push.sh US|KR|TW [REF_DATE]}"
REF="${2:-}"
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
BRIDGE="${HANDOFF_REPO:-git@github.com:taihoyang02495/investments-handoff.git}"

case "$MARKET" in
  US) TARGET_PREFIX="screening_";    PROPOSAL_SUFFIX="0500_screening" ;;
  KR) TARGET_PREFIX="screening_kr_"; PROPOSAL_SUFFIX="1530_screening_kr" ;;
  TW) TARGET_PREFIX="screening_tw_"; PROPOSAL_SUFFIX="1500_screening_tw" ;;
  *) echo "unknown market: $MARKET" >&2; exit 64 ;;
esac

WORK="$(mktemp -d "${TMPDIR:-/tmp}/handoff_${MARKET}.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

if [ -z "$REF" ]; then
  REF="$("$PY" -c "
import sys; sys.path.insert(0, '.')
from lib.turso_db import execute
print(execute('SELECT MAX(date) FROM daily_snapshots WHERE market=?', ['$MARKET']).rows[0][0] or '')")"
fi
[ -n "$REF" ] || { echo "no stored session for $MARKET" >&2; exit 1; }
echo "[$MARKET] handoff for session $REF"

# ── 1. enrich the session's flipped tickers (best effort, as in the cloud job) ──
if [ "${HANDOFF_SKIP_ENRICH:-0}" != "1" ]; then
  "$PY" scripts/preliminary_research_enrichment.py --market "$MARKET" --ensure-schema \
      --ref-date "$REF" > "$WORK/enrich.log" 2>&1 \
    || echo "[$MARKET] enrichment failed — rendering without it"
  grep -E "done in|nothing to enrich" "$WORK/enrich.log" | tail -1 || true
fi

# ── 2. render ──
"$PY" scripts/render_digest.py --market "$MARKET" --ref-date "$REF" --out "$WORK/digest.md"
RESOLVED="$(awk -F': ' '/^ref_date:/{print $2; exit}' "$WORK/digest.md")"
FLIPS="$(awk -F': ' '/^flip_count:/{print $2; exit}' "$WORK/digest.md")"
[ "$RESOLVED" = "$REF" ] || { echo "digest ref_date '$RESOLVED' != $REF" >&2; exit 1; }
echo "[$MARKET] rendered $REF: ${FLIPS:-?} flips"

# ── 3. clone the bridge ──
if [ -n "${INVESTMENTS_HANDOFF_DEPLOY_KEY:-}" ]; then
  mkdir -p ~/.ssh && chmod 700 ~/.ssh
  printf '%s\n' "$INVESTMENTS_HANDOFF_DEPLOY_KEY" > "$WORK/deploy_key" && chmod 600 "$WORK/deploy_key"
  ssh-keyscan -t ed25519,rsa github.com >> ~/.ssh/known_hosts 2>/dev/null
  export GIT_SSH_COMMAND="ssh -i $WORK/deploy_key -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes"
fi
git clone -q --depth=10 "$BRIDGE" "$WORK/bridge"
cd "$WORK/bridge"
mkdir -p screening staging

# ── 4. copy, never replacing a digest that had flips with a 0-flip re-render ──
# (Option X guard, 2026-05-26: a holiday re-emit once overwrote a 4-flip digest.)
TARGET="screening/${TARGET_PREFIX}${REF}.md"
wrote=yes
if [ -f "$TARGET" ] && [ "${FLIPS:-0}" = "0" ]; then
  had="$(awk -F': ' '/^flip_count:/{print $2; exit}' "$TARGET" | tr -dc '0-9')"
  if [ -n "$had" ] && [ "$had" -gt 0 ]; then
    echo "[$MARKET] GUARD: $TARGET has $had flips; not replacing it with a 0-flip render"
    wrote=no
  fi
fi
# A re-render of the same session differs only in its generation timestamps
# (frontmatter and the "_Generated ..." line); that is not news, and pushing it
# would add a commit to the bridge on every re-run.
_stamp() { sed -E 's/[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z/<ts>/g' "$1"; }
if [ "$wrote" = yes ] && [ -f "$TARGET" ] && diff -q <(_stamp "$TARGET") <(_stamp "$WORK/digest.md") >/dev/null; then
  echo "[$MARKET] bridge digest is identical apart from its timestamp"
  wrote=no
fi
if [ "$wrote" = yes ]; then
  cp "$WORK/digest.md" "$TARGET"
  if grep -Eq '^actionable: true$' "$WORK/digest.md"; then
    cp "$WORK/digest.md" "staging/proposal_${REF}_${PROPOSAL_SUFFIX}.md"
    echo "[$MARKET] actionable: staging/proposal_${REF}_${PROPOSAL_SUFFIX}.md"
  fi
fi

# ── 5. commit and push (retry on a concurrent push from another market) ──
git config user.email "code-side-automation@noreply.local"
git config user.name  "Signal Pro ${MARKET} handoff"
git add screening/ staging/
if git diff --cached --quiet; then
  echo "[$MARKET] bridge already has this — nothing to push"
else
  git commit -q -m "[${MARKET} ${REF}] Daily screening — ${FLIPS:-?} flips"
  pushed=no
  for attempt in 1 2 3; do
    if git push -q origin HEAD:main; then pushed=yes; break; fi
    echo "[$MARKET] push attempt $attempt failed; rebasing"
    git pull -q --rebase origin main || { git rebase --abort 2>/dev/null || true; }
    sleep $((attempt * 3))
  done
  [ "$pushed" = yes ] || { echo "[$MARKET] push failed after 3 attempts" >&2; exit 1; }
  echo "[$MARKET] pushed $TARGET"
fi

# ── 6. heartbeat: the handoff for this session is on the bridge ──
cd - >/dev/null
"$PY" -c "
import sys; sys.path.insert(0, '.')
from lib.alerts import ensure_tables, heartbeat
ensure_tables()
heartbeat('handoff', '$MARKET', rows=int('${FLIPS:-0}' or 0), session='$REF',
          note='bridge has ${TARGET_PREFIX}${REF}.md (${FLIPS:-?} flips)')"
echo "[$MARKET] handoff done"
