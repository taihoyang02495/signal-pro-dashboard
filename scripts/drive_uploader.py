#!/usr/bin/env python3
"""
drive_uploader.py — screening_v3 / Path I Drive uploader.

Uploads a local file to Google Drive via service-account auth. Idempotent:
if a file with the same name already exists in the target folder, this
script updates that file's media (preserves file ID + sharing); otherwise
creates a new file.

Used by .github/workflows/collect-us.yml to write today's digest into:
  - Investments Talks/screening/  (the digest archive — always)
  - INVESTMENTS/staging/          (the actionable proposal — when actionable)

Auth model: a service account JSON key is supplied via the GDRIVE_SA_JSON
env var (verbatim JSON content, not a file path — easier to wire through
GitHub Secrets). Scope: drive.file (least privilege — SA can only access
files it created or files explicitly shared with it; folder shares granted
in the user-side setup count as explicit access).

Subfolder resolution: the GitHub Action knows the parent folder ID
(GDRIVE_INVESTMENTS_FOLDER_ID) but not the staging subfolder ID. Rather
than burning a 4th GitHub Secret, we resolve the subfolder by name within
the parent. This works because the parent share grants the SA access to
all descendants implicitly. If the subfolder doesn't exist, we abort with
a clear error rather than auto-creating (auto-create would mask user-side
folder-rename mistakes).

CLI:
  python3 scripts/drive_uploader.py \
      --content-file /tmp/digest.md \
      --target-name screening_2026-04-26.md \
      --target-folder-id "$GDRIVE_TALKS_SCREENING_FOLDER_ID"

  python3 scripts/drive_uploader.py \
      --content-file /tmp/digest.md \
      --target-name proposal_2026-04-26_0500_screening.md \
      --target-folder-id "$GDRIVE_INVESTMENTS_FOLDER_ID" \
      --target-subfolder staging

  python3 scripts/drive_uploader.py ... --mime-type text/markdown

Exit codes:
  0  upload succeeded; file ID printed to stdout
  2  missing required env vars or args
  3  target folder / subfolder not accessible (permission or 404)
  1  other (network, auth refresh, etc.)
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger("drive_uploader")
if not logger.handlers:
    h = logging.StreamHandler(sys.stderr)
    h.setFormatter(logging.Formatter("[%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)

# drive.file scope: SA can only see/touch files it created or files explicitly
# shared with it. Folder-level share = explicit access, so files we create
# inside shared folders + files we update inside shared folders both work.
SCOPES = ["https://www.googleapis.com/auth/drive.file"]

FOLDER_MIME = "application/vnd.google-apps.folder"


def _build_service():
    """Build an authenticated Drive v3 service from GDRIVE_SA_JSON."""
    sa_json_raw = os.environ.get("GDRIVE_SA_JSON")
    if not sa_json_raw:
        logger.error("GDRIVE_SA_JSON env var is empty")
        sys.exit(2)

    try:
        info = json.loads(sa_json_raw)
    except json.JSONDecodeError as e:
        logger.error(f"GDRIVE_SA_JSON is not valid JSON: {e}")
        sys.exit(2)

    # Lazy imports — keep top-level cheap so --help works without deps.
    from google.oauth2 import service_account  # noqa: WPS433
    from googleapiclient.discovery import build  # noqa: WPS433

    creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    # cache_discovery=False suppresses noisy warnings + skips disk cache
    # (irrelevant in CI).
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _escape_q(s: str) -> str:
    """Escape a string for use in a Drive query 'name = "..."' clause."""
    return s.replace("\\", "\\\\").replace("'", "\\'")


def _resolve_subfolder(service, parent_id: str, subfolder_name: str) -> str:
    """Find a sub-folder by name within parent_id. Returns folder ID."""
    safe = _escape_q(subfolder_name)
    q = (
        f"'{parent_id}' in parents and "
        f"name = '{safe}' and "
        f"mimeType = '{FOLDER_MIME}' and "
        "trashed = false"
    )
    resp = service.files().list(
        q=q,
        fields="files(id, name)",
        pageSize=10,
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
    ).execute()
    matches = resp.get("files", [])
    if not matches:
        logger.error(
            f"subfolder '{subfolder_name}' not found in parent {parent_id} "
            "(check user-side share covers it; subfolders inherit parent's share)"
        )
        sys.exit(3)
    if len(matches) > 1:
        logger.warning(
            f"{len(matches)} subfolders named '{subfolder_name}' under {parent_id}; "
            f"picking the first ({matches[0]['id']})"
        )
    return matches[0]["id"]


def _find_existing(service, folder_id: str, name: str) -> str | None:
    """Return the file ID of an existing file with `name` in `folder_id`, or None."""
    safe = _escape_q(name)
    q = (
        f"'{folder_id}' in parents and "
        f"name = '{safe}' and "
        "trashed = false"
    )
    resp = service.files().list(
        q=q,
        fields="files(id, name, mimeType)",
        pageSize=10,
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
    ).execute()
    matches = resp.get("files", [])
    if not matches:
        return None
    if len(matches) > 1:
        # Same-name dupes are user-driven (manual upload); we update the first
        # one and warn so the user can clean up if undesired.
        logger.warning(
            f"{len(matches)} files named '{name}' in folder {folder_id}; "
            f"updating first ({matches[0]['id']}); cleanup the rest manually if unwanted"
        )
    return matches[0]["id"]


def upload(
    content_path: Path,
    target_name: str,
    target_folder_id: str,
    target_subfolder: str | None,
    mime_type: str,
) -> str:
    """Upload `content_path` as `target_name` into the resolved folder.

    Returns the Drive file ID. Idempotent: same name = update.
    """
    if not content_path.exists():
        logger.error(f"content file not found: {content_path}")
        sys.exit(2)

    # Build service first so missing GDRIVE_SA_JSON returns the right exit
    # code (2 = config) before we try to import the API libs (which would
    # otherwise hide the misconfig behind ModuleNotFoundError on dev boxes
    # without google-api-python-client installed).
    service = _build_service()

    from googleapiclient.errors import HttpError  # noqa: WPS433
    from googleapiclient.http import MediaFileUpload  # noqa: WPS433

    folder_id = target_folder_id
    if target_subfolder:
        folder_id = _resolve_subfolder(service, target_folder_id, target_subfolder)
        logger.info(f"resolved subfolder '{target_subfolder}' -> {folder_id}")

    media = MediaFileUpload(
        str(content_path),
        mimetype=mime_type,
        resumable=False,
    )

    try:
        existing_id = _find_existing(service, folder_id, target_name)
        if existing_id:
            file = service.files().update(
                fileId=existing_id,
                media_body=media,
                fields="id, name, modifiedTime, size",
                supportsAllDrives=True,
            ).execute()
            logger.info(
                f"updated existing file {existing_id}: "
                f"{file.get('name')} ({file.get('size')} bytes)"
            )
            return file["id"]
        else:
            metadata = {"name": target_name, "parents": [folder_id]}
            file = service.files().create(
                body=metadata,
                media_body=media,
                fields="id, name, modifiedTime, size",
                supportsAllDrives=True,
            ).execute()
            logger.info(
                f"created file {file['id']}: "
                f"{file.get('name')} ({file.get('size')} bytes) in folder {folder_id}"
            )
            return file["id"]
    except HttpError as e:
        # Most common: 403 (folder not shared with SA) or 404 (folder ID wrong).
        # Surface the Drive API's own error body so user can self-diagnose.
        try:
            err_body = e.content.decode("utf-8", errors="replace")
        except Exception:
            err_body = str(e)
        logger.error(f"Drive API HTTP {e.resp.status}: {err_body[:500]}")
        sys.exit(3 if e.resp.status in (403, 404) else 1)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Upload a local file to Google Drive (service-account auth, idempotent).",
    )
    parser.add_argument("--content-file", required=True, help="Local file to upload.")
    parser.add_argument("--target-name", required=True, help="File name in Drive.")
    parser.add_argument(
        "--target-folder-id",
        required=True,
        help="Drive folder ID. The folder (or its parent) must be shared with the SA.",
    )
    parser.add_argument(
        "--target-subfolder",
        help="Optional sub-folder name under --target-folder-id (resolved by Drive search).",
    )
    parser.add_argument(
        "--mime-type",
        default="text/markdown",
        help="MIME type for the upload (default text/markdown).",
    )
    args = parser.parse_args()

    file_id = upload(
        content_path=Path(args.content_file),
        target_name=args.target_name,
        target_folder_id=args.target_folder_id,
        target_subfolder=args.target_subfolder,
        mime_type=args.mime_type,
    )
    # stdout = the file ID (so workflow steps can capture it if needed).
    print(file_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
