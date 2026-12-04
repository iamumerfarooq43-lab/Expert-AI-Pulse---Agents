"""Publish a text post to LinkedIn with the Posts API.

Needs a LinkedIn developer app with the "Share on LinkedIn" and
"Sign In with LinkedIn using OpenID Connect" products. The token comes from
the "Connect LinkedIn" button (see linkedin_auth.py) or, if you prefer, a
LINKEDIN_ACCESS_TOKEN in .env with `openid profile w_member_social`.
"""

import os
import re
from datetime import date

import httpx

from ai_pulse.tools.http_errors import PublishError, raise_for_status
from ai_pulse.tools.linkedin_auth import load_connection

POSTS_URL = "https://api.linkedin.com/rest/posts"
USERINFO_URL = "https://api.linkedin.com/v2/userinfo"

# LinkedIn "little text format": these characters must be escaped, or the
# post is silently cut off at the first one.
_RESERVED = re.compile(r"([\\|{}@\[\]()<>*_~#])")
_HASHTAG = re.compile(r"#(\w+)")


def default_api_version(today: date | None = None) -> str:
    """LinkedIn versions are YYYYMM and stay active ~1 year; use 2 months ago."""
    d = today or date.today()
    month = d.month - 2
    year = d.year + (month <= 0) * -1
    month = month + 12 if month <= 0 else month
    return f"{year}{month:02d}"


def to_little_text(text: str) -> str:
    """Escape reserved characters, turning #words into real LinkedIn hashtags."""
    out, last = [], 0
    for m in _HASHTAG.finditer(text):
        out.append(_RESERVED.sub(r"\\\1", text[last : m.start()]))
        out.append(f"{{hashtag|\\#|{m.group(1)}}}")
        last = m.end()
    out.append(_RESERVED.sub(r"\\\1", text[last:]))
    return "".join(out)


def _token() -> str:
    # The "Connect LinkedIn" connection wins: it is the newest one you made.
    conn = load_connection()
    token = (conn or {}).get("access_token") or os.getenv("LINKEDIN_ACCESS_TOKEN")
    if not token:
        raise PublishError("LinkedIn isn't connected. Press Connect LinkedIn on the Setup page.")
    return token


def is_connected() -> bool:
    return bool(load_connection() or os.getenv("LINKEDIN_ACCESS_TOKEN"))


def get_author_urn() -> str:
    conn = load_connection()
    if conn and conn.get("author_urn"):
        return conn["author_urn"]
    urn = os.getenv("LINKEDIN_AUTHOR_URN")
    if urn:
        return urn
    resp = httpx.get(USERINFO_URL, headers={"Authorization": f"Bearer {_token()}"}, timeout=20)
    raise_for_status(resp, "LinkedIn")
    return f"urn:li:person:{resp.json()['sub']}"


def publish_linkedin_post(text: str) -> str:
    """Publish and return the post URL."""
    headers = {
        "Authorization": f"Bearer {_token()}",
        "LinkedIn-Version": os.getenv("LINKEDIN_API_VERSION") or default_api_version(),
        "X-Restli-Protocol-Version": "2.0.0",
        "Content-Type": "application/json",
    }
    body = {
        "author": get_author_urn(),
        "commentary": to_little_text(text),
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    resp = httpx.post(POSTS_URL, headers=headers, json=body, timeout=30)
    raise_for_status(resp, "LinkedIn")
    post_urn = resp.headers.get("x-restli-id", "")
    return f"https://www.linkedin.com/feed/update/{post_urn}/" if post_urn else "https://www.linkedin.com/feed/"
