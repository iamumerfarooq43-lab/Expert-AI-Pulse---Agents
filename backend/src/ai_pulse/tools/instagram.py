"""Publish an image post to Instagram with the Instagram Graph API.

Needs an Instagram Business/Creator account linked to a Facebook Page, a Meta
app, and a long-lived access token with `instagram_basic` and
`instagram_content_publish` (see README). Instagram posts must have an image,
given as a PUBLIC https URL (e.g. Cloudinary, S3, Imgur).
"""

import os
import time

import httpx

from ai_pulse.tools.http_errors import PublishError, raise_for_status


def _cfg() -> tuple[str, str, str]:
    user_id = os.getenv("INSTAGRAM_USER_ID")
    token = os.getenv("INSTAGRAM_ACCESS_TOKEN")
    if not user_id or not token:
        raise PublishError("INSTAGRAM_USER_ID and INSTAGRAM_ACCESS_TOKEN must be set")
    version = os.getenv("INSTAGRAM_GRAPH_VERSION", "v24.0")
    return f"https://graph.facebook.com/{version}", user_id, token


def publish_instagram_post(image_url: str, caption: str, wait_seconds: int = 60) -> str:
    """Create a media container, wait until it's ready, publish it, return the permalink."""
    base, user_id, token = _cfg()
    with httpx.Client(timeout=30) as client:
        resp = client.post(f"{base}/{user_id}/media", data={"image_url": image_url, "caption": caption, "access_token": token})
        raise_for_status(resp, "Instagram")
        creation_id = resp.json()["id"]

        deadline = time.monotonic() + wait_seconds
        while True:
            status = client.get(f"{base}/{creation_id}", params={"fields": "status_code", "access_token": token})
            raise_for_status(status, "Instagram")
            code = status.json().get("status_code")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED") or time.monotonic() > deadline:
                raise PublishError(f"Instagram media container not ready (status: {code})")
            time.sleep(2)

        resp = client.post(f"{base}/{user_id}/media_publish", data={"creation_id": creation_id, "access_token": token})
        raise_for_status(resp, "Instagram")
        media_id = resp.json()["id"]

        link = client.get(f"{base}/{media_id}", params={"fields": "permalink", "access_token": token})
        return link.json().get("permalink", "https://www.instagram.com/") if link.is_success else "https://www.instagram.com/"
