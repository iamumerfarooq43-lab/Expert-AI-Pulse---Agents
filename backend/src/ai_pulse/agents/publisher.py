"""Agent 6 - Publisher: posts the approved text. Plain code, no LLM: side
effects should be predictable.

Safety: it refuses to run unless the checkpointed state holds an approval
with status "approved". PUBLISH_MODE=dry_run (the default) writes the posts
to files in output/posts instead of calling the APIs.

Contra has no public API for creating posts, so in live mode its result is
"manual": the approved text is ready, and the UI copies it and opens Contra.
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

from ai_pulse.progress import report_progress
from ai_pulse.state import Approval, Platform, PublishResult, PulseState
from ai_pulse.tools.facebook import publish_facebook_post
from ai_pulse.tools.instagram import publish_instagram_post
from ai_pulse.tools.linkedin import is_connected as linkedin_connected
from ai_pulse.tools.linkedin import publish_linkedin_post

CONTRA_URL = "https://contra.com/"

# Results that mean "this platform is done": never post it again.
DONE = {"published", "manual"}


def publish_mode() -> str:
    return "live" if os.getenv("PUBLISH_MODE", "dry_run").lower() == "live" else "dry_run"


def output_dir() -> Path:
    return Path(os.getenv("OUTPUT_DIR", "output")) / "posts"


def configured_platforms() -> dict[Platform, bool]:
    """Which platforms can really be posted to (never exposes the tokens)."""
    return {
        "linkedin": linkedin_connected(),
        "facebook": bool(os.getenv("FACEBOOK_PAGE_ID") and os.getenv("FACEBOOK_PAGE_ACCESS_TOKEN")),
        "instagram": bool(os.getenv("INSTAGRAM_ACCESS_TOKEN") and os.getenv("INSTAGRAM_USER_ID")),
        "contra": True,  # copy-and-paste, nothing to configure
    }


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "post"


def _dry_run(platform: Platform, text: str, topic: str, approval: Approval) -> PublishResult:
    folder = output_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = folder / f"{stamp}_{_slug(topic)}_{platform}.md"
    meta = {"platform": platform, "topic": topic, "image_url": approval.image_url}
    path.write_text(f"<!-- {json.dumps(meta)} -->\n\n{text}\n", encoding="utf-8")
    return PublishResult(platform=platform, status="dry_run", detail=f"Saved to {path.resolve()}")


def _live(platform: Platform, text: str, approval: Approval) -> PublishResult:
    if platform == "linkedin":
        url = publish_linkedin_post(text)
        return PublishResult(platform=platform, status="published", url=url, detail="Posted to LinkedIn")
    if platform == "facebook":
        url = publish_facebook_post(text, approval.image_url)
        return PublishResult(platform=platform, status="published", url=url, detail="Posted to your Facebook Page")
    if platform == "contra":
        return PublishResult(
            platform=platform, status="manual", url=CONTRA_URL,
            detail="Contra has no posting API. The text was copied for you: paste it into a new post on Contra.",
        )
    if not approval.image_url:
        return PublishResult(platform=platform, status="skipped", detail="Instagram needs a public image URL")
    url = publish_instagram_post(approval.image_url, text)
    return PublishResult(platform=platform, status="published", url=url, detail="Posted to Instagram")


def publisher_node(state: PulseState) -> dict:
    approval = state.get("approval")
    if not approval or approval.status != "approved":
        raise PermissionError("Publishing requires human approval")

    done = {r.platform for r in state.get("publish_results", []) if r.status in DONE}
    mode = publish_mode()
    results: list[PublishResult] = list(state.get("publish_results", []))

    for platform in approval.platforms:
        if platform in done:  # never post twice, even if the step is retried
            continue
        report_progress("publisher", f"Publishing to {platform} ({mode})")
        text = approval.text_for(platform)
        try:
            result = _dry_run(platform, text, state["topic"], approval) if mode == "dry_run" else _live(platform, text, approval)
        except Exception as exc:
            result = PublishResult(platform=platform, status="failed", detail=str(exc)[:500])
        report_progress("publisher", f"{platform}: {result.status}")
        results = [r for r in results if r.platform != platform] + [result]

    return {"publish_results": results}
