"""Connect LinkedIn with one click (OAuth 2.0, "3-legged" member flow).

1. /api/linkedin/connect sends you to LinkedIn to approve the app.
2. LinkedIn redirects to /api/linkedin/callback with a one-time code.
3. We swap the code for an access token, look up who you are, and save
   both in data/linkedin.json (git-ignored, like .env). The publisher then
   uses it.

Needs LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET from your LinkedIn app,
whose Auth tab must list LINKEDIN_REDIRECT_URI as an authorized redirect URL.
LinkedIn member tokens last about 60 days; connect again when it expires.
"""

import json
import os
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

from ai_pulse.tools.http_errors import PublishError, raise_for_status

AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
SCOPES = "openid profile w_member_social"
STATE_TTL = 600  # seconds you have to finish signing in

_states: dict[str, float] = {}
_lock = threading.Lock()


def client_id() -> str | None:
    return os.getenv("LINKEDIN_CLIENT_ID") or None


def redirect_uri() -> str:
    return os.getenv("LINKEDIN_REDIRECT_URI") or "http://localhost:8000/api/linkedin/callback"


def can_connect() -> bool:
    return bool(client_id() and os.getenv("LINKEDIN_CLIENT_SECRET"))


def _path() -> Path:
    return Path(os.getenv("LINKEDIN_CONNECTION_FILE", "data/linkedin.json"))


# ---------------------------------------------------------------- stored connection


def load_connection() -> dict | None:
    """The saved connection, or None if missing or expired."""
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not data.get("access_token") or data.get("expires_at", 0) <= time.time():
        return None
    return data


def save_connection(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)


def disconnect() -> None:
    _path().unlink(missing_ok=True)


def status() -> dict:
    """Safe to send to the browser: never includes the token."""
    conn = load_connection()
    if conn:
        return {"connected": True, "source": "connected", "name": conn.get("name"), "expires_at": conn["expires_at"], "can_connect": can_connect()}
    if os.getenv("LINKEDIN_ACCESS_TOKEN"):
        return {"connected": True, "source": "env", "name": None, "expires_at": None, "can_connect": can_connect()}
    return {"connected": False, "source": None, "name": None, "expires_at": None, "can_connect": can_connect()}


# ---------------------------------------------------------------- OAuth flow


def authorization_url() -> str:
    if not can_connect():
        raise PublishError("Set LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET in backend/.env first")
    state = secrets.token_urlsafe(24)  # protects the callback from forged requests
    now = time.time()
    with _lock:
        for s, t in list(_states.items()):
            if now - t > STATE_TTL:
                del _states[s]
        _states[state] = now
    query = {"response_type": "code", "client_id": client_id(), "redirect_uri": redirect_uri(), "state": state, "scope": SCOPES}
    return f"{AUTH_URL}?{urlencode(query)}"


def complete(code: str, state: str) -> dict:
    """Swap the code for a token, look up the member, save. Returns status()."""
    with _lock:
        started = _states.pop(state, None)
    if started is None or time.time() - started > STATE_TTL:
        raise PublishError("The sign-in link expired or was already used. Press Connect LinkedIn again.")

    resp = httpx.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri(),
            "client_id": client_id(),
            "client_secret": os.getenv("LINKEDIN_CLIENT_SECRET"),
        },
        timeout=30,
    )
    raise_for_status(resp, "LinkedIn")
    token = resp.json()
    access_token = token["access_token"]

    me = httpx.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}, timeout=20)
    raise_for_status(me, "LinkedIn")
    info = me.json()

    save_connection(
        {
            "access_token": access_token,
            "expires_at": time.time() + int(token.get("expires_in", 60 * 24 * 3600)),
            "author_urn": f"urn:li:person:{info['sub']}",
            "name": info.get("name") or " ".join(filter(None, [info.get("given_name"), info.get("family_name")])) or None,
            "connected_at": time.time(),
        }
    )
    return status()
