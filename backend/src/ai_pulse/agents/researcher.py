"""Agent 2 - Researcher: searches the web, reads pages, and returns facts
with their sources. Two ways, set with RESEARCH_MODE in .env:

  fast  (default) code runs one search and reads the top pages, then ONE
        LLM call extracts the facts. Cheapest: about a fifth of the tokens.
  agent a ReAct tool-loop agent decides what to search and read. Smarter
        on vague questions, but every step resends the whole conversation.

Either way one structured call turns what was read into facts.

The graph starts one copy of this node per question, in parallel, using
`Send`. Each copy gets only its own `ResearcherInput`, not the whole state,
and returns facts that the `facts` reducer merges. The fact-checker can also
send failed claims back here for a second look.
"""

import json
import os
import re
import threading

from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain_core.messages import AIMessage, ToolMessage

from ai_pulse.llm import RETRYABLE_CODES, get_model, get_structured, is_daily_limit
from ai_pulse.progress import report_progress
from ai_pulse.state import Fact, ResearcherInput, ResearchFindings
from ai_pulse.tools.fetch import fetch_page, fetch_text
from ai_pulse.tools.search import make_search_tool

SYSTEM_PROMPT = """You are a careful web researcher for an AI news team.
Today's date is {today}.

You have exactly two tools: web_search(query) and fetch_page(url). Call only
these two; there is no browser, repo_browser or any other tool.

For the research question you are given:
1. Search the web with web_search (prefer recent, reputable sources: official blogs,
   company announcements, major tech press, research papers).
2. Read the most relevant pages with fetch_page when the snippet is not enough.
   Keep it short: at most 2 searches and 2 page reads.
3. Finish with a short plain-text note: 3 to 5 specific facts, each with the
   exact source URL and title, and the publication date when the page shows
   one. Each claim must be stated in the source you cite, not just implied.

Rules: never invent facts, numbers, dates or URLs. If you cannot find a
reliable source for something, leave it out."""

SOURCES_RULE = """

The user asked you to use these sites first: {sources}. web_search
already looks there first. Prefer facts and pages from these sites; use
other sources only for what they don't cover."""


# Hard caps so one researcher's whole conversation stays under a free
# Groq model's 8,000 tokens per minute: 2 searches, 2 page reads, and a
# bounded answer length. Going over a cap ends the agent early; the facts
# are extracted from what it already read either way.
MAX_SEARCHES = 2
MAX_PAGE_READS = 2
MAX_ANSWER_TOKENS = 2000


def build_researcher(today: str, sources: list[str] | None = None):
    prompt = SYSTEM_PROMPT.format(today=today)
    if sources:
        prompt += SOURCES_RULE.format(sources=", ".join(sources))
    return create_agent(
        model=get_model("researcher", max_tokens=MAX_ANSWER_TOKENS),
        # "end" rather than "continue": some models keep calling a refused
        # tool until the step limit, so stop them and extract instead.
        middleware=[
            ToolCallLimitMiddleware(tool_name="web_search", run_limit=MAX_SEARCHES, exit_behavior="end"),
            ToolCallLimitMiddleware(tool_name="fetch_page", run_limit=MAX_PAGE_READS, exit_behavior="end"),
        ],
        tools=[make_search_tool(sources=sources), fetch_page],
        system_prompt=prompt,
        # No response_format on purpose. A structured final answer forces a
        # tool call (tool_choice=required), and Groq's gpt-oss models
        # sometimes reply in plain text instead, which Groq rejects with
        # "Tool choice is required, but model did not call a tool". The
        # agent ends in plain text and extract_findings() does the rest.
        name="researcher",
    )


ATTEMPTS = 3

# MAX_CONCURRENCY researchers work at the same time; the rest wait their
# turn. On a free Groq key (8,000 tokens/min) 1 avoids most rate limits.
_slots = threading.BoundedSemaphore(max(1, int(os.getenv("MAX_CONCURRENCY", "2"))))
# Groq error codes for a malformed model reply: random, so worth a retry.
RETRYABLE = RETRYABLE_CODES


def research_mode() -> str:
    return "agent" if os.getenv("RESEARCH_MODE", "fast").lower() == "agent" else "fast"


FAST_RESULTS = 5  # search results whose snippets the extractor sees
FAST_PAGES = 2  # of those, how many full pages are read


def gather_fast(question: str, sources: list[str] | None = None) -> list[ToolMessage]:
    """No LLM: one search, then read the top pages. Returns the same kind of
    messages the agent would have collected, so extraction is shared."""
    # A re-check question ends with the claim in quotes: search the claim
    # itself. Tavily also refuses queries over 400 characters.
    recheck = re.search(r'"(.+)"\s*$', question) if " -- Re-check" in question else None
    query = (recheck.group(1) if recheck else question)[:380]
    raw = make_search_tool(max_results=FAST_RESULTS, sources=sources).invoke({"query": query})
    messages = [ToolMessage(content=raw, tool_call_id="search")]
    try:
        urls = [r["url"] for r in json.loads(raw) if r.get("url")]
    except ValueError:  # "No results for ..."
        return messages
    for i, url in enumerate(urls[:FAST_PAGES]):
        if text := fetch_text(url):
            messages.append(ToolMessage(content=f"PAGE {url}\n{text}", tool_call_id=f"page{i}"))
    return messages


def research_question(question: str, today: str, sources: list[str] | None = None) -> list[Fact]:
    if research_mode() == "fast":
        messages = gather_fast(question, sources)
        return keep_seen_sources(extract_findings(question, today, messages).facts, messages)
    agent = build_researcher(today, sources)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            result = agent.invoke(
                {"messages": [("human", f"Research question: {question}")]},
                {"recursion_limit": 30, "tags": ["researcher"]},
            )
            break
        except Exception as exc:
            # The provider rejected a malformed reply (e.g. the model
            # invented a tool name). That is random, so simply try again.
            if not any(code in str(exc) for code in RETRYABLE) or attempt == ATTEMPTS:
                raise
            report_progress("researcher", f"Retrying after a malformed model reply ({attempt}/{ATTEMPTS - 1})")
    return keep_seen_sources(extract_findings(question, today, result["messages"]).facts, result["messages"])


def keep_seen_sources(facts: list[Fact], messages: list) -> list[Fact]:
    """A URL that never appeared in the search results or pages is made up: drop the fact."""
    seen = gathered_text(messages).lower()
    return [f for f in facts if f.source_url.startswith("http") and f.source_url.rstrip("/").lower() in seen]


EXTRACT_PROMPT = """Today's date is {today}. Below are web search results and page
texts gathered for a research question. Extract 3 to 5 specific facts that
answer it. Every fact must be stated in the text and cite the exact URL and
title it came from. Never invent facts, numbers, dates or URLs; if the text
doesn't answer the question, return fewer facts or none. The researcher's
note, if there is one, says which facts it found most relevant; still take
every fact and URL from the gathered text itself."""


def gathered_text(messages: list) -> str:
    """Everything the search and page tools returned (errors left out)."""
    return "\n\n---\n\n".join(
        str(m.content)
        for m in messages
        if isinstance(m, ToolMessage) and not str(m.content).startswith(("ERROR", "Tool call limit", "No results"))
    )


def extract_findings(question: str, today: str, messages: list) -> ResearchFindings:
    """Turn the tool outputs the agent collected into facts, in one call."""
    gathered = gathered_text(messages)[:12000]
    if not gathered.strip():
        return ResearchFindings(facts=[])
    final = next((m for m in reversed(messages) if isinstance(m, AIMessage) and m.content and not m.tool_calls), None)
    note = f"\n\nRESEARCHER'S NOTE:\n{str(final.content)[:3000]}" if final else ""
    model = get_structured("researcher", ResearchFindings, max_tokens=MAX_ANSWER_TOKENS)
    return model.invoke(
        [
            ("system", EXTRACT_PROMPT.format(today=today)),
            ("human", f"Research question: {question}\n\nGATHERED TEXT:\n{gathered}{note}"),
        ],
        {"tags": ["researcher"]},
    )


def researcher_node(state: ResearcherInput) -> dict:
    question = state["question"]
    original = state.get("original_question") or question
    report_progress("researcher", f"Queued: {question}")
    try:
        with _slots:
            report_progress("researcher", f"Researching: {question}")
            facts = research_question(question, state["today"], state.get("sources"))
    except Exception as exc:  # one failed researcher must not sink the whole run
        if is_daily_limit(exc):
            # ...unless the daily allowance is gone: every other agent would
            # fail the same way, so stop the run with a clear reason.
            raise
        report_progress("researcher", f"Failed: {question}")
        return {"facts": [], "errors": [f"Researcher failed on {question!r}: {exc}"]}
    report_progress("researcher", f"Found {len(facts)} facts for: {original}")
    # Link every fact to the planner question it answers.
    return {"facts": [f.model_copy(update={"question": original}) for f in facts]}
