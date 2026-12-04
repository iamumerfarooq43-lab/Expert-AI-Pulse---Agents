"""DEMO_MODE=true: scripted agents for trying the app without any API keys.

The LLM/web agents are replaced by scripted ones that use FICTIONAL
companies and example.com sources, with small delays so you can watch the
pipeline move. Routing, the fact-check retry loop, the approval interrupt and
the publisher are the real code.
"""

import time

from ai_pulse.agents.compiler import dedupe_facts
from ai_pulse.agents.fact_checker import run_fact_check
from ai_pulse.agents.social import cited_sources, finalize_drafts
from ai_pulse.progress import report_progress
from ai_pulse.state import Fact, FactCheck, KeyPoint, PulseState, Report, ResearcherInput, SocialDrafts, fact_key

DELAY = 1.2

QUESTIONS = [
    "Which new AI models did fictional labs release this week?",
    "How much funding did fictional AI start-ups raise this week?",
    "What new AI hardware was announced this week?",
]

# (claim, source title, url, date, verdict, explanation)
FACTS = {
    QUESTIONS[0]: [
        ("Lumen Labs released Nova-3 through its API, with a 400,000-token context window.", "Lumen Labs blog: Introducing Nova-3", "https://example.com/lumen/nova-3", "verified", "The post states the 400,000-token context window and API availability."),
        ("Nova-3 scores 71.2% on the HardMath benchmark, up from 58.9% for Nova-2.", "Lumen Labs blog: Introducing Nova-3", "https://example.com/lumen/nova-3", "verified", "Both benchmark figures appear in the announcement."),
        ("Nova-3 is already available in the free Lumen Chat app.", "TechDaily (demo)", "https://example.com/techdaily/nova-3", "unverified", "The source only says the free app gets it 'later this spring'."),
    ],
    QUESTIONS[1]: [
        ("Kraftwerk AI raised $210 million in a Series B round.", "Startup Wire (demo)", "https://example.com/startupwire/kraftwerk", "contradicted", "The source says $120 million, not $210 million."),
        ("The round values Kraftwerk AI at $1.1 billion.", "Startup Wire (demo)", "https://example.com/startupwire/kraftwerk", "verified", "The valuation of $1.1 billion is stated in the article."),
    ],
    QUESTIONS[2]: [
        ("Tessel's T9 accelerator delivers 2.5x the training performance of the T7 while using 30% less power.", "Tessel newsroom (demo)", "https://example.com/tessel/t9", "verified", "The press release gives both figures."),
        ("Tessel's T9 will cost $25,000 per unit.", "ChipTalk (demo)", "https://example.com/chiptalk/t9-price", "unverified", "The source doesn't mention pricing."),
    ],
}

RETRY_FACTS = {
    QUESTIONS[0]: ("Lumen says Nova-3 comes to the free Lumen Chat app later this spring.", "Lumen Labs blog: Introducing Nova-3", "https://example.com/lumen/nova-3-faq", "verified", "The FAQ says the free app gets Nova-3 'later this spring'."),
    QUESTIONS[1]: ("Kraftwerk AI raised $120 million in a Series B led by Northgate Capital.", "Kraftwerk AI press release (demo)", "https://example.com/kraftwerk/series-b", "verified", "The press release states $120 million, led by Northgate Capital."),
    QUESTIONS[2]: ("Tessel expects T9 shipments to cloud customers in the third quarter.", "Tessel newsroom (demo)", "https://example.com/tessel/t9", "verified", "The release says shipments begin in the third quarter."),
}

_VERDICTS = {fact_key(Fact(claim=c, source_url=u, source_title=t)): (v, e) for rows in FACTS.values() for c, t, u, v, e in rows}
_VERDICTS.update({fact_key(Fact(claim=c, source_url=u, source_title=t)): (v, e) for c, t, u, v, e in RETRY_FACTS.values()})


def planner(state: PulseState) -> dict:
    report_progress("planner", f"Planning research for: {state['topic']}")
    time.sleep(DELAY)
    report_progress("planner", f"Created {len(QUESTIONS)} research questions")
    return {"questions": QUESTIONS, "retry_count": 0, "revision": 0}


def researcher(state: ResearcherInput) -> dict:
    original = state.get("original_question") or state["question"]
    retry = original != state["question"]
    report_progress("researcher", f"{'Re-checking' if retry else 'Researching'}: {original}")
    time.sleep(DELAY * (1.5 if retry else 1 + QUESTIONS.index(original) * 0.6))
    rows = [RETRY_FACTS[original]] if retry else FACTS[original]
    facts = [Fact(claim=c, source_title=t, source_url=u, published_date=state["today"], question=original) for c, t, u, _, _ in rows]
    report_progress("researcher", f"Found {len(facts)} facts for: {original}")
    return {"facts": facts}


def compiler(state: PulseState) -> dict:
    facts = dedupe_facts(state.get("facts", []), exclude=set(state.get("rejected", [])))
    report_progress("compiler", f"Compiling report from {len(facts)} unique facts")
    time.sleep(DELAY)
    points = [KeyPoint(point=f.claim, fact_ids=[i]) for i, f in enumerate(facts)]
    report = Report(
        headline="Demo: new models, a funding round and faster chips from fictional AI companies",
        summary="This is a demo run with fictional companies. Three researchers looked at models, funding and hardware; the fact-checker then compared each claim with its source.",
        key_points=points,
    )
    return {"unique_facts": facts, "report": report}


def _demo_checks(facts: list[Fact]) -> dict[str, FactCheck]:
    out = {}
    for f in facts:
        time.sleep(0.25)
        verdict, explanation = _VERDICTS.get(fact_key(f), ("unverified", "No matching text in the source."))
        out[fact_key(f)] = FactCheck(
            fact_key=fact_key(f), claim=f.claim, source_url=f.source_url, verdict=verdict,
            confidence=0.92 if verdict == "verified" else 0.81, explanation=explanation,
        )
    return out


def fact_checker(state: PulseState) -> dict:
    return run_fact_check(state, _demo_checks)


def social(state: PulseState) -> dict:
    revision = state.get("revision", 0) + 1
    approval = state.get("approval")
    report_progress("social", f"Writing drafts (revision {revision})")
    time.sleep(DELAY)
    report, facts = state["verified_report"], state["unique_facts"]
    points = "\n".join(f"✅ {kp.point}" for kp in report.key_points[:5])
    note = f"\n\n(Revised after your feedback: “{approval.feedback}”)" if approval and approval.status == "rejected" else ""
    drafts = SocialDrafts(
        linkedin_post=(
            "This week in (fictional) AI: three stories, every claim checked against its source.\n\n"
            f"{points}\n\nOne claim was dropped because the source said something different. "
            f"That's why fact-checking matters.\n\nWhich of these matters most for your work?{note}"
        ),
        facebook_post=(
            "Here's what happened in (fictional) AI this week, and yes, we checked every claim 👇\n\n"
            f"{points}\n\nOne headline number turned out to be wrong, so we left it out. "
            f"Which story surprised you most?{note}"
        ),
        instagram_caption=f"AI news, fact-checked ✨\n\n{points}\n\nSave this for later 📌{note}",
        contra_post=(
            "For independents building with AI: three (fictional) updates worth knowing this week.\n\n"
            f"{points}\n\nBigger context windows and cheaper chips mean more of your client work can run on "
            f"AI tools. Every claim here was checked against its source.{note}"
        ),
        hashtags=["AI", "GenerativeAI", "LLM", "AIChips", "Startups", "FactChecked"],
        image_prompt="A clean isometric illustration of a glowing AI chip, a rising chart and a newspaper, cool blue tones, no text",
    )
    return {"drafts": finalize_drafts(drafts, cited_sources(report, facts)), "revision": revision}


NODES = {
    "planner": planner,
    "researcher": researcher,
    "compiler": compiler,
    "fact_checker": fact_checker,
    "social": social,
}
