"""Shared state and schemas for the AI Pulse graph.

Every agent reads from and writes to `PulseState`. Pydantic models give the
LLMs a strict output shape (structured output) so we never parse free text.
"""

import operator
import re
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field

# --------------------------------------------------------------------------
# Agent 1 - Planner
# --------------------------------------------------------------------------


class ResearchPlan(BaseModel):
    """Planner output: focused questions for the researchers."""

    questions: list[str] = Field(
        description="Specific, searchable research questions about the topic."
    )


# --------------------------------------------------------------------------
# Agent 2 - Researcher
# --------------------------------------------------------------------------


class Fact(BaseModel):
    """One claim found on the web, always tied to its source."""

    claim: str = Field(description="A single, specific factual statement.")
    source_url: str = Field(description="URL of the page the claim came from.")
    source_title: str = Field(description="Title of the source page.")
    published_date: str | None = Field(
        default=None, description="Publication date of the source (YYYY-MM-DD) if known."
    )
    question: str = Field(default="", description="The research question this fact answers.")


class ResearchFindings(BaseModel):
    """Researcher output for one question."""

    facts: list[Fact] = Field(description="Facts found, each with its source.")


def fact_key(fact: Fact) -> str:
    """Stable identity of a fact: normalised claim + source URL."""
    claim = re.sub(r"[^a-z0-9]+", " ", fact.claim.lower()).strip()
    return f"{claim}|{fact.source_url.rstrip('/').lower()}"


# --------------------------------------------------------------------------
# Agent 3 - Compiler
# --------------------------------------------------------------------------


class KeyPoint(BaseModel):
    point: str = Field(description="One clear key point for the report.")
    fact_ids: list[int] = Field(
        description="IDs of the facts (from the numbered list) that support this point."
    )


class Report(BaseModel):
    """Compiler output. The LLM cites fact IDs only; the source URLs are
    attached in code, so the model can never invent a link."""

    headline: str = Field(description="Short, factual headline for the report.")
    summary: str = Field(description="2-3 sentence overview of the findings.")
    key_points: list[KeyPoint] = Field(description="4 to 8 key points, most important first.")


# --------------------------------------------------------------------------
# Agent 4 - Fact-Checker
# --------------------------------------------------------------------------

Verdict = Literal["verified", "unverified", "contradicted"]


class FactVerdict(BaseModel):
    """What the fact-checker LLM returns for one claim."""

    verdict: Verdict = Field(
        description=(
            "verified = the source text clearly states or directly supports the claim; "
            "contradicted = the source states something different (other number, date, name); "
            "unverified = the source does not mention it or is too vague."
        )
    )
    confidence: float = Field(ge=0, le=1, description="Confidence in the verdict, 0 to 1.")
    explanation: str = Field(description="One sentence quoting or pointing to the evidence.")


class FactCheck(FactVerdict):
    fact_key: str
    claim: str
    source_url: str


# --------------------------------------------------------------------------
# Agent 5 - Social Content
# --------------------------------------------------------------------------


class SocialDrafts(BaseModel):
    linkedin_post: str = Field(description="LinkedIn post body (no source list; it is added in code).")
    instagram_caption: str = Field(description="Instagram caption, short paragraphs, emojis allowed.")
    # Defaults keep drafts saved before Facebook/Contra existed loadable.
    facebook_post: str = Field(default="", description="Facebook Page post body, conversational (no links or hashtags).")
    contra_post: str = Field(default="", description="Contra post for a freelance/independent audience (no links or hashtags).")
    hashtags: list[str] = Field(description="5 to 10 relevant hashtags without the # sign.")
    image_prompt: str = Field(description="A prompt for an image generator to make the post visual.")

    def text_for(self, platform: "Platform") -> str:
        # Older drafts have no Facebook/Contra text: fall back to the LinkedIn post.
        return getattr(self, TEXT_FIELD[platform]) or self.linkedin_post


# --------------------------------------------------------------------------
# Human approval + Agent 6 - Publisher
# --------------------------------------------------------------------------

Platform = Literal["linkedin", "facebook", "instagram", "contra"]
PLATFORMS: tuple[Platform, ...] = ("linkedin", "facebook", "instagram", "contra")

# Which text field holds each platform's post (same names in drafts and approval).
TEXT_FIELD: dict[Platform, str] = {
    "linkedin": "linkedin_post",
    "facebook": "facebook_post",
    "instagram": "instagram_caption",
    "contra": "contra_post",
}

# "all": publish every chosen platform in one go, then finish.
# "single": publish one platform, then come back to the review screen.
PublishMode = Literal["all", "single"]


class Approval(BaseModel):
    status: Literal["approved", "rejected", "cancelled", "finished"]
    linkedin_post: str | None = None
    instagram_caption: str | None = None
    facebook_post: str | None = None
    contra_post: str | None = None
    platforms: list[Platform] = Field(default_factory=list)
    mode: PublishMode = "all"
    image_url: str | None = None
    feedback: str | None = None

    def text_for(self, platform: Platform) -> str:
        return getattr(self, TEXT_FIELD[platform]) or ""


class PublishResult(BaseModel):
    platform: Platform
    # manual = there is no posting API (Contra): the text is ready to paste.
    status: Literal["published", "dry_run", "manual", "skipped", "failed"]
    url: str | None = None
    detail: str = ""


# --------------------------------------------------------------------------
# Graph state
# --------------------------------------------------------------------------


class ResearcherInput(TypedDict, total=False):
    """The private input each parallel researcher receives via `Send`."""

    question: str  # what to search for (may include a re-check hint)
    original_question: str  # the planner question the facts belong to
    today: str
    sources: list[str]  # websites to search first, e.g. ["bbc.com"]


def merge_dicts(left: dict | None, right: dict | None) -> dict:
    return {**(left or {}), **(right or {})}


class PulseState(TypedDict, total=False):
    topic: str
    today: str
    sources: list[str]  # websites the user asked to search first (may be empty)
    questions: list[str]

    # Reducers: parallel researchers each return lists; LangGraph merges them.
    facts: Annotated[list[Fact], operator.add]
    errors: Annotated[list[str], operator.add]

    unique_facts: list[Fact]  # deduplicated by the compiler; Report.fact_ids index into this
    report: Report

    # Fact-checker. `fact_checks` is a cache keyed by fact_key, so a retry
    # only checks facts that are new.
    fact_checks: Annotated[dict[str, FactCheck], merge_dicts]
    rejected: Annotated[list[str], operator.add]  # fact_keys the compiler must ignore
    verified_report: Report
    pass_rate: float
    retry_count: int
    retry_questions: list[ResearcherInput]

    drafts: SocialDrafts
    revision: int
    approval: Approval
    publish_results: list[PublishResult]


# Classes the SQLite checkpointer is allowed to rebuild when loading state.
SERIALIZABLE_TYPES = [
    ResearchPlan, Fact, ResearchFindings, KeyPoint, Report, FactVerdict, FactCheck,
    SocialDrafts, Approval, PublishResult,
]
