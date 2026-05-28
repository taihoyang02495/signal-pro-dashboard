#!/usr/bin/env python3
"""
get_refresh_token.py — one-shot OAuth helper for Path I' (Drive uploads).

Run ONCE on your Mac to obtain a long-lived OAuth refresh token. The token
goes into a GitHub Secret (`GDRIVE_OAUTH_REFRESH_TOKEN`); the GitHub Action
uses it to upload to YOUR Drive as YOU (which fixes the SA-quota wall that
killed the original Path I).

Prerequisites:
  1. GCP Console → APIs & Services → Credentials → Create Credentials →
     OAuth client ID → Application type: **Desktop app** → name it (any).
     Download the JSON file (typically `client_secret_<id>.json`).
  2. GCP Console → APIs & Services → OAuth consent screen
       - User type: External (any non-Workspace Google account)
       - Add scope: https://www.googleapis.com/auth/drive.file
       - **Click "Publish App"** (no Google verification needed because
         drive.file is officially classified as non-sensitive — the app
         goes Production immediately, refresh tokens become long-lived).
  3. `pip install -r scripts/requirements.txt` (pulls google-auth-oauthlib).

Usage:
  python3 scripts/get_refresh_token.py path/to/client_secret_*.json

What happens:
  • Spins up a tiny local HTTP server on a random port (127.0.0.1:N)
  • Opens your default browser to Google's consent screen
  • You sign in with taeho.yang.02495@gmail.com (the account that owns the
    Drive folders) and click "Allow"
  • Google redirects back to localhost; the script catches the auth code,
    exchanges it for tokens, and prints the refresh token
  • Copy-paste the printed refresh token into GitHub Secrets as
    `GDRIVE_OAUTH_REFRESH_TOKEN`

Security:
  • The refresh token is a credential — never commit it, never share it.
    It only goes in two places: this terminal output (briefly) and GitHub
    Secrets (encrypted at rest, never logged).
  • If you ever suspect leakage, revoke at:
    https://myaccount.google.com/permissions
    Then re-run this script to mint a new one.

Why no `client_secret.json` in this repo: same reason — it's a credential
(though less sensitive than the refresh token). Keep it on your Mac only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Same scope drive_uploader.py uses. Must match exactly — Google won't
# issue a refresh token covering scopes you didn't request.
SCOPES = ["https://www.googleapis.com/auth/drive.file"]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One-shot OAuth flow to obtain a long-lived refresh token "
                    "for Drive uploads (Path I').",
    )
    parser.add_argument(
        "client_secret",
        help="Path to the client_secret_*.json downloaded from GCP Console.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="Local server port for the OAuth redirect. 0 (default) = random.",
    )
    args = parser.parse_args()

    cs_path = Path(args.client_secret)
    if not cs_path.exists():
        print(f"ERROR: client_secret file not found: {cs_path}", file=sys.stderr)
        return 2

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print(
            "ERROR: google-auth-oauthlib not installed. Run:\n"
            "  pip install -r scripts/requirements.txt",
            file=sys.stderr,
        )
        return 2

    print(f"[1/3] Loading OAuth client from {cs_path}...")
    flow = InstalledAppFlow.from_client_secrets_file(str(cs_path), SCOPES)

    print("[2/3] Spinning up local server + opening browser for consent...")
    print("       Sign in with the Google account that owns your Drive folders.")
    print("       (If your default browser is wrong, copy the URL printed below)")
    # access_type=offline + prompt=consent ensures we get a refresh token
    # (Google omits it on subsequent grants unless prompt=consent forces a
    # fresh user decision).
    creds = flow.run_local_server(
        port=args.port,
        access_type="offline",
        prompt="consent",
        open_browser=True,
    )

    if not creds.refresh_token:
        print(
            "ERROR: No refresh token was returned. This usually means the OAuth "
            "client is in 'Testing' status with refresh_token caching, OR you've "
            "already granted consent without revoking. Visit "
            "https://myaccount.google.com/permissions, revoke this app, then "
            "re-run.",
            file=sys.stderr,
        )
        return 1

    print("[3/3] Success!\n")
    print("=" * 70)
    print("REFRESH TOKEN (copy this into GitHub Secret GDRIVE_OAUTH_REFRESH_TOKEN):")
    print(creds.refresh_token)
    print("=" * 70)
    print()
    print("Also remember:")
    print(f"  • GDRIVE_OAUTH_CLIENT_JSON  = paste the entire contents of {cs_path}")
    print("  • Both secrets go at https://github.com/<your>/signal-pro-dashboard/")
    print("    settings/secrets/actions/new")
    print()
    print("Verify the refresh token doesn't expire by checking your OAuth")
    print("Consent Screen status is 'In production' (not 'Testing').")
    return 0


if __name__ == "__main__":
    sys.exit(main())
