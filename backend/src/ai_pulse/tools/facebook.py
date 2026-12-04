"""Publish a post to a Facebook Page with the Graph API (Pages API).

Facebook only allows apps to post to Pages, not to personal profiles. Needs
a Meta app and a Page access token with `pages_manage_posts` and
`pages_read_engagement`, from someone who can create content on the Page
(see README: "Connecting Facebook").

With an image URL it makes a photo post (POST /{page-id}/photos), otherwise
a text post (POST /{page-id}/feed). Links in the text are kept as written.
"""

import os

import httpx

from ai_pulse.tools.http_errors import PublishError, raise_for_status


def _cfg() -> tuple[str, str, str]:
    page_id = os.getenv("FACEBOOK_PAGE_ID")
    token = os.getenv("FACEBOOK_PAGE_ACCESS_TOKEN")
    if not page_id or not token:
        raise PublishError("FACEBOOK_PAGE_ID and FACEBOOK_PAGE_ACCESS_TOKEN must be set")
    version = os.getenv("FACEBOOK_GRAPH_VERSION") or os.getenv("INSTAGRAM_GRAPH_VERSION", "v24.0")
    return f"https://graph.facebook.com/{version}", page_id, token


def publish_facebook_post(text: str, image_url: str | None = None) -> str:
    """Publish to the Page and return the post URL."""
    base, page_id, token = _cfg()
    if image_url:
        resp = httpx.post(f"{base}/{page_id}/photos", data={"url": image_url, "caption": text, "access_token": token}, timeout=60)
    else:
        resp = httpx.post(f"{base}/{page_id}/feed", data={"message": text, "access_token": token}, timeout=30)
    raise_for_status(resp, "Facebook")
    body = resp.json()
    # Feed posts return {"id": "<page>_<post>"}; photos return {"id", "post_id"}.
    post_id = body.get("post_id") or body.get("id")
    return f"https://www.facebook.com/{post_id}" if post_id else "https://www.facebook.com/"
