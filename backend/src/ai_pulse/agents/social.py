"""Agent 5 - Social Content: turns the VERIFIED report into posts for
LinkedIn, Facebook, Instagram and Contra.

If you rejected the previous drafts, your feedback and the old drafts are
included so the agent revises instead of starting over. Source links and
hashtags are added in code, so they are always real.
"""

import os
from urllib.parse import urlparse

from ai_pulse.llm import get_structured
from ai_pulse.progress import report_progress
from ai_pulse.state import Fact, PulseState, Report, SocialDrafts

LINKEDIN_LIMIT = 3000
INSTAGRAM_LIMIT = 2200
FACEBOOK_LIMIT = 5000  # Facebook allows far more; long posts just get cut off with "See more"
CONTRA_LIMIT = 3000  # Contra publishes no limit, so stay LinkedIn-sized

DEFAULT_PERSONA = "a software engineer who shares clear, honest updates about AI with their network"

SYSTEM_PROMPT = """You write social media posts for {persona}.
Today's date is {today}. Write in first person, clear and engaging, never
clickbait. Use ONLY the verified points given; do not add facts, numbers or
predictions of your own.

LinkedIn post: a strong first line (hook), then 3-6 short points (emojis as
bullets are fine), then one line inviting discussion. Max ~1800 characters.
Do NOT include links or hashtags; they are added automatically.

Facebook post: friendly and conversational for a Facebook Page audience,
2-4 short paragraphs, end with a question. Max ~1200 characters. Do NOT
include links or hashtags; they are added automatically.

Instagram caption: shorter and more visual, 3-5 short paragraphs, max ~900
characters. Do NOT include hashtags; they are added automatically.

Contra post: for independent professionals and freelancers on Contra. Lead
with what the news means for their work, then 2-4 short points. Max ~1200
characters. Do NOT include links or hashtags.

hashtags: 5-10 relevant hashtags without '#'.
image_prompt: a description of an eye-catching, text-free illustration."""


def cited_sources(report: Report, facts: list[Fact]) -> list[Fact]:
    seen, out = set(), []
    for kp in report.key_points:
        for i in kp.fact_ids:
            if facts[i].source_url not in seen:
                seen.add(facts[i].source_url)
                out.append(facts[i])
    return out


def format_points(report: Report, facts: list[Fact]) -> str:
    lines = [f"Headline: {report.headline}", f"Summary: {report.summary}", "Verified points:"]
    for kp in report.key_points:
        sources = ", ".join(sorted({facts[i].source_title for i in kp.fact_ids}))
        lines.append(f"- {kp.point} (sources: {sources})")
    return "\n".join(lines)


def clean_hashtags(tags: list[str]) -> list[str]:
    out = []
    for t in tags:
        t = "".join(ch for ch in t.replace("#", "") if ch.isalnum() or ch == "_")
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:10]


def _fit(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def finalize_drafts(drafts: SocialDrafts, sources: list[Fact]) -> SocialDrafts:
    tags = clean_hashtags(drafts.hashtags)
    hashtag_line = " ".join(f"#{t}" for t in tags)

    source_lines = "\n".join(f"🔗 {f.source_title}: {f.source_url}" for f in sources[:6])
    li_tail = f"\n\nSources:\n{source_lines}\n\n{hashtag_line}".rstrip()
    linkedin = _fit(drafts.linkedin_post.strip(), LINKEDIN_LIMIT - len(li_tail)) + li_tail

    domains = ", ".join(dict.fromkeys(urlparse(f.source_url).netloc.removeprefix("www.") for f in sources[:5]))
    ig_tail = f"\n\nSources: {domains}\n\n{hashtag_line}".rstrip()
    instagram = _fit(drafts.instagram_caption.strip(), INSTAGRAM_LIMIT - len(ig_tail)) + ig_tail

    # Facebook and Contra show plain links fine. If the model skipped one of
    # them, start from the LinkedIn body rather than leaving it empty.
    fb_tags = " ".join(f"#{t}" for t in tags[:5])
    fb_tail = f"\n\nSources:\n{source_lines}\n\n{fb_tags}".rstrip()
    facebook = _fit((drafts.facebook_post or drafts.linkedin_post).strip(), FACEBOOK_LIMIT - len(fb_tail)) + fb_tail

    contra_tail = f"\n\nSources:\n{source_lines}".rstrip()
    contra = _fit((drafts.contra_post or drafts.linkedin_post).strip(), CONTRA_LIMIT - len(contra_tail)) + contra_tail

    return drafts.model_copy(
        update={
            "linkedin_post": linkedin,
            "facebook_post": facebook,
            "instagram_caption": instagram,
            "contra_post": contra,
            "hashtags": tags,
        }
    )


def social_node(state: PulseState) -> dict:
    report = state["verified_report"]
    facts = state["unique_facts"]
    revision = state.get("revision", 0) + 1
    approval = state.get("approval")
    report_progress("social", f"Writing drafts (revision {revision})")

    messages = [
        ("system", SYSTEM_PROMPT.format(persona=os.getenv("AUTHOR_PERSONA") or DEFAULT_PERSONA, today=state["today"])),
        ("human", format_points(report, facts)),
    ]
    previous = state.get("drafts")
    if approval and approval.status == "rejected" and previous:
        messages.append(
            (
                "human",
                "Revise your previous drafts using this feedback.\n"
                f"FEEDBACK: {approval.feedback}\n\n"
                f"PREVIOUS LINKEDIN POST:\n{previous.linkedin_post}\n\n"
                f"PREVIOUS FACEBOOK POST:\n{previous.facebook_post}\n\n"
                f"PREVIOUS INSTAGRAM CAPTION:\n{previous.instagram_caption}\n\n"
                f"PREVIOUS CONTRA POST:\n{previous.contra_post}",
            )
        )

    model = get_structured("social", SocialDrafts, temperature=0.6)
    drafts: SocialDrafts = model.invoke(messages, {"tags": ["social"]})
    return {"drafts": finalize_drafts(drafts, cited_sources(report, facts)), "revision": revision}
