# Mac local runners (while GitHub Actions is billing-blocked)

Same steps as `.github/workflows/collect-*.yml`, `cmp-book.yml` and
`freshness-check.yml`, scheduled by launchd on the Mac. Each market runner reads
the checkout's own `collect-<m>.yml` and runs an optional step only while that
workflow still does, so it follows whatever is on the checked-out branch.

Setup (once):
1. Python 3.11 venv at `.venv-local` with `requirements.txt` + `scripts/requirements.txt`.
2. `~/.signalpro/env` (chmod 600): `export TURSO_DATABASE_URL=...`, `export TURSO_AUTH_TOKEN=...`
   (optional: ANTHROPIC_API_KEY, SEC_EDGAR_USER_AGENT, KRX_ID, KRX_PW).
3. `.venv-local/bin/python scripts/local/launchd.py install` (times are UTC in the
   file, converted to the Mac's zone). `status` / `uninstall` as needed.

Logs: `~/Library/Logs/signalpro/<job>.log`. Failures raise a macOS notification.
Tests (CI substitute, one process per file as CI): `scripts/local/run_tests.sh`.

When the Actions quota resets: `launchd.py uninstall`; the cloud jobs take over.
The Mac must be awake: on AC with "prevent automatic sleeping" on; a fire missed
while asleep runs once on wake, and `fill_gaps --recent 3` heals up to 3 sessions.
