"""Agent 4 - Fact-Checker: verifies every cited claim against its source.

How it works:
1. Code downloads each source page itself (it doesn't trust the researcher's
   reading of it).
2. A (preferably stronger) LLM judges each claim against that source text:
   verified / unverified / contradicted, with a confidence score.
3. Code builds a `verified_report` that keeps only verified facts.
4. If too few claims pass, it plans a retry: the failed claims go back to the
   researchers (at most MAX_RETRIES times). The routing itself is a
   conditional edge in graph.py.

Results are cached in state by fact_key, so a retry only checks new facts.
"""

import os
import re
from concurrent.futures import ThreadPoolExecutor

from ai_pulse.llm import get_structured, is_daily_limit
from ai_pulse.progress import report_progress
from ai_pulse.state import (
    Fact,
    FactCheck,
    FactVerdict,
    PulseState,
    Report,
    ResearcherInput,
    fact_key,
)
from ai_pulse.tools.fetch import fetch_text

PASS_THRESHOLD = float(os.getenv("FACT_CHECK_PASS_THRESHOLD", "0.7"))
# Each retry re-runs researchers and checks again, so keep it to one.
MAX_RETRIES = int(os.getenv("FACT_CHECK_MAX_RETRIES", "1"))
MIN_CONFIDENCE = 0.6
# How much of each source the judge reads: the passages that mention the
# claim's names and numbers, not just the start of the page. This is most
# of the fact-checker's tokens, so keep it small.
SOURCE_CHARS = int(os.getenv("FACT_CHECK_SOURCE_CHARS", "2500"))
# How much of each page is downloaded to look for those passages (no LLM).
DOWNLOAD_CHARS = 40000

SYSTEM_PROMPT = """You are a strict fact-checker. You get ONE claim and the text
of the source it was taken from. Judge the claim ONLY against that source
text, never against your own knowledge (the news may be newer than you).

- verified: the source clearly states the claim, or directly supports it,
  including the same numbers, dates and names.
- contradicted: the source says something different (another number, date,
  name, or the opposite).
- unverified: the source does not mention the claim, or is too vague.

Be strict about numbers and dates. Give a confidence from 0 to 1 and one
sentence of evidence."""


STOP_WORDS = {"that", "this", "with", "from", "were", "have", "been", "their", "which", "will", "also", "than", "about", "into"}


def _keywords(claim: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9.,%$-]*[a-z0-9%]|[0-9]", claim.lower())
    return {w for w in words if (len(w) >= 4 and w not in STOP_WORDS) or any(c.isdigit() for c in w)}


def relevant_passages(claim: str, text: str, budget: int | None = None) -> str:
    """The parts of a page that can confirm or contradict the claim, within
    `budget` characters: the start (title, date) plus the passages sharing
    the most names and numbers with the claim, each with its neighbours."""
    budget = budget or SOURCE_CHARS
    if len(text) <= budget:
        return text
    chunks = [c.strip() for c in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z0-9\"'“])", text) if c.strip()]
    words = _keywords(claim)
    score = [sum(w in c.lower() for w in words) for c in chunks]
    keep: set[int] = {0}
    used = len(chunks[0])
    for i in sorted(range(len(chunks)), key=lambda i: -score[i]):
        if score[i] == 0:
            break
        for j in (i, i - 1, i + 1):
            if 0 <= j < len(chunks) and j not in keep and used + len(chunks[j]) <= budget:
                keep.add(j)
                used += len(chunks[j]) + 1
    out, last = [], -1
    for i in sorted(keep):
        if last >= 0 and i != last + 1:
            out.append("[...]")
        out.append(chunks[i])
        last = i
    return "\n".join(out)[: budget + 200]


def judge_messages(claim: str, source_text: str) -> list[tuple[str, str]]:
    passages = relevant_passages(claim, source_text)
    return [
        ("system", SYSTEM_PROMPT),
        ("human", f"CLAIM:\n{claim}\n\nSOURCE TEXT (the relevant passages):\n{passages}"),
    ]


def judge_claims(pairs: list[tuple[str, str]]) -> list[FactVerdict]:
    """Judge many (claim, source_text) pairs concurrently. Also used by evals."""
    if not pairs:
        return []
    model = get_structured("fact_checker", FactVerdict)
    outputs = model.batch(
        [judge_messages(c, s) for c, s in pairs],
        {"max_concurrency": int(os.getenv("MAX_CONCURRENCY", "2")), "tags": ["fact_checker"]},
        return_exceptions=True,
    )
    verdicts = []
    for out in outputs:
        if isinstance(out, Exception) and is_daily_limit(out):
            # Not the claim's fault: stop the run instead of rejecting claims
            # (and re-researching them) just because the quota ran out.
            raise out
        if isinstance(out, FactVerdict):
            verdicts.append(out)
        else:
            verdicts.append(FactVerdict(verdict="unverified", confidence=0.0, explanation=f"Check failed: {out}"))
    return verdicts


def fetch_sources(urls: set[str]) -> dict[str, str | None]:
    with ThreadPoolExecutor(max_workers=5) as pool:
        return dict(zip(urls, pool.map(fetch_text, urls, [DOWNLOAD_CHARS] * len(urls))))


def check_facts(facts: list[Fact]) -> dict[str, FactCheck]:
    sources = fetch_sources({f.source_url for f in facts})
    results: dict[str, FactCheck] = {}
    to_judge: list[Fact] = []
    for f in facts:
        if sources.get(f.source_url):
            to_judge.append(f)
        else:
            results[fact_key(f)] = FactCheck(
                fact_key=fact_key(f), claim=f.claim, source_url=f.source_url,
                verdict="unverified", confidence=0.0,
                explanation="Source page could not be downloaded, so the claim can't be checked.",
            )
    if not to_judge:
        return results
    verdicts = judge_claims([(f.claim, sources[f.source_url]) for f in to_judge])
    for f, v in zip(to_judge, verdicts):
        results[fact_key(f)] = FactCheck(fact_key=fact_key(f), claim=f.claim, source_url=f.source_url, **v.model_dump())
    return results


def is_verified(check: FactCheck | None) -> bool:
    return bool(check and check.verdict == "verified" and check.confidence >= MIN_CONFIDENCE)


def build_verified_report(report: Report, facts: list[Fact], checks: dict[str, FactCheck]) -> Report:
    """Keep only verified fact IDs; drop key points left with none."""
    points = []
    for kp in report.key_points:
        ids = [i for i in kp.fact_ids if is_verified(checks.get(fact_key(facts[i])))]
        if ids:
            points.append(kp.model_copy(update={"fact_ids": ids}))
    return report.model_copy(update={"key_points": points})


def plan_retry(failed: list[Fact], today: str, limit: int = 3) -> list[ResearcherInput]:
    return [
        {
            "question": (
                f"{f.question} -- Re-check this claim with a reliable primary source, "
                f"and correct it if it is wrong: \"{f.claim}\""
            ),
            "original_question": f.question,
            "today": today,
        }
        for f in failed[:limit]
    ]


def fact_checker_node(state: PulseState) -> dict:
    return run_fact_check(state, check_facts)


def run_fact_check(state: PulseState, checker) -> dict:
    """The fact-check step; `checker` turns facts into FactChecks (demo mode swaps it)."""
    facts = state.get("unique_facts", [])
    report = state["report"]
    cache = state.get("fact_checks", {}) or {}

    cited = sorted({i for kp in report.key_points for i in kp.fact_ids})
    cited_facts = [facts[i] for i in cited]
    todo = [f for f in cited_facts if fact_key(f) not in cache]
    report_progress("fact_checker", f"Checking {len(todo)} claims against their sources")

    new_checks = checker(todo)
    checks = {**cache, **new_checks}

    failed = [f for f in cited_facts if not is_verified(checks.get(fact_key(f)))]
    pass_rate = 1 - len(failed) / len(cited_facts) if cited_facts else 0.0
    retry_count = state.get("retry_count", 0)
    needs_retry = bool(failed) and pass_rate < PASS_THRESHOLD and retry_count < MAX_RETRIES

    report_progress(
        "fact_checker",
        f"{len(cited_facts) - len(failed)}/{len(cited_facts)} claims verified ({pass_rate:.0%})"
        + (" - sending failed claims back to research" if needs_retry else ""),
    )
    return {
        "fact_checks": new_checks,
        "rejected": [fact_key(f) for f in failed] if needs_retry else [],
        "verified_report": build_verified_report(report, facts, checks),
        "pass_rate": pass_rate,
        "retry_count": retry_count + 1 if needs_retry else retry_count,
        "retry_questions": plan_retry(failed, state["today"]) if needs_retry else [],
    }
