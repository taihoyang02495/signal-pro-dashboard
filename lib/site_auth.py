"""Site-wide password lock (TY 2026-12-06: "암호로 잠거라").

Reuses the /pages (formerly /files) vault login: one password (Vercel env FILES_PASSWORD_HASH), one
session cookie (vault_session, set by POST /api/files/login, 30 days). This module
verifies that cookie exactly as lib/vault.js checkSession does, so a login on /pages
opens every page, and logging out or changing the password closes them all.

Pages without a valid cookie redirect to /pages?next=<path>; API calls get 401.
Exempt: machine endpoints with their own secret (cron dispatch, collect) and the
health/summary reads the watchdog workflow makes without a browser.
Fails closed: if FILES_PASSWORD_HASH is not set, nothing but the exempt paths opens.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import time
from urllib.parse import quote

COOKIE = "vault_session"
_SESSION_RE = re.compile(r"^(\d{13})\.([A-Za-z0-9_-]{43})$")
EXEMPT = (
    "/api/cron/",                # Vercel cron, checks CRON_SECRET itself
    "/api/signals/collect",      # checks COLLECT_KEY itself
    "/api/health",
    "/api/signals/health",
    "/api/signals/summary",      # .github/workflows/watchdog.yml reads it from GitHub Actions
)


def read_cookie(header: str | None, name: str = COOKIE) -> str | None:
    for part in (header or "").split(";"):
        k, sep, v = part.partition("=")
        if sep and k.strip() == name:
            return v.strip()
    return None


def check_session(value: str | None, password_hash: str | None, now_ms: int | None = None) -> bool:
    if not password_hash or not isinstance(value, str):
        return False
    m = _SESSION_RE.match(value)
    if not m:
        return False
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    if int(m.group(1)) <= now_ms:
        return False
    key = hashlib.sha256(f"vault-session|{password_hash}".encode()).digest()
    want = hmac.new(key, f"v1.{m.group(1)}".encode(), hashlib.sha256).digest()
    sig = m.group(2)
    got = base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4))
    return hmac.compare_digest(got, want)


def is_exempt(path: str) -> bool:
    """A trailing "/" in EXEMPT marks a prefix; otherwise the path must match exactly."""
    return any(path.startswith(p) if p.endswith("/") else path == p for p in EXEMPT)


def authed(cookie_header: str | None) -> bool:
    return check_session(read_cookie(cookie_header), os.environ.get("FILES_PASSWORD_HASH"))


def install(app, page: bool = False) -> None:
    """Guard a Flask app. page=True: unauthenticated requests redirect to the login."""
    from flask import jsonify, redirect, request

    @app.before_request
    def _lock():
        path = request.path or "/"
        if is_exempt(path) or authed(request.headers.get("Cookie")):
            return None
        if page:
            nxt = request.full_path.rstrip("?") if request.query_string else path
            return redirect("/pages?next=" + quote(nxt, safe="/?=&"), code=302)
        return jsonify({"error": "로그인이 필요합니다 (/pages)."}), 401
