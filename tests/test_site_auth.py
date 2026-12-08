"""Tests for lib/site_auth.py — the site-wide lock reuses the /files vault cookie."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import site_auth as A  # noqa: E402

# made by lib/vault.js (hashPassword("test-only-pw", 16 bytes of 7), makeSession(h, 1700000000000))
H = "scrypt$32768$8$1$BwcHBwcHBwcHBwcHBwcHBw==$wrBtD0zpGTm21jpSXe6YgeXnlvfOF3/I6IdNE82cJ2A="
S = "1702592000000.G1lb7l42xZTqWu5Hnmmon3zH0N5HyO1RhP1ZIeb69bw"


def test_accepts_a_cookie_made_by_vault_js():
    assert A.check_session(S, H, now_ms=1700000000001)


def test_rejects_expired_tampered_and_other_password():
    assert not A.check_session(S, H, now_ms=1702592000000)
    assert not A.check_session(S[:-1] + ("A" if S[-1] != "A" else "B"), H, now_ms=1700000000001)
    assert not A.check_session(S, H.replace("wrBt", "xrBt"), now_ms=1700000000001)
    assert not A.check_session(S, None) and not A.check_session(None, H)


def test_read_cookie():
    assert A.read_cookie("a=1; vault_session=%s; b=2" % S) == S
    assert A.read_cookie("a=1") is None


def test_exemptions():
    assert A.is_exempt("/api/cron/dispatch-asia")
    assert A.is_exempt("/api/signals/collect") and A.is_exempt("/api/signals/summary")
    assert not A.is_exempt("/api/signals/daily") and not A.is_exempt("/portfolio")
    assert not A.is_exempt("/api/signals/summary/x")


def test_flask_guard_redirects_pages_and_401s_api():
    from flask import Flask
    os.environ["FILES_PASSWORD_HASH"] = H
    page, api = Flask("p"), Flask("a")
    A.install(page, page=True)
    A.install(api)
    page.add_url_rule("/portfolio", "p", lambda: "ok")
    api.add_url_rule("/api/x", "x", lambda: "ok")
    api.add_url_rule("/api/health", "h", lambda: "ok")
    r = page.test_client().get("/portfolio?m=KR")
    assert r.status_code == 302 and r.headers["Location"].startswith("/pages?next=/portfolio")
    assert api.test_client().get("/api/x").status_code == 401
    assert api.test_client().get("/api/health").status_code == 200
    # a valid cookie opens it (expiry far in the future relative to now is needed: build one)
    import base64, hashlib, hmac, time
    exp = str(int(time.time() * 1000) + 3600_000)
    key = hashlib.sha256(f"vault-session|{H}".encode()).digest()
    sig = base64.urlsafe_b64encode(hmac.new(key, f"v1.{exp}".encode(), hashlib.sha256).digest()).decode().rstrip("=")
    c = api.test_client()
    c.set_cookie("vault_session", f"{exp}.{sig}")
    assert c.get("/api/x").status_code == 200
    del os.environ["FILES_PASSWORD_HASH"]
    assert c.get("/api/x").status_code == 401   # fails closed


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_") and callable(v):
            v()
            print("ok", k)
