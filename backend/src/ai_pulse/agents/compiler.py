"""Agent 3 - Compiler: merges the parallel researchers' facts into one
structured report.

Two parts:
1. Code deduplicates the facts and drops any the fact-checker rejected.
2. The LLM groups them into key points and cites them by numeric ID.
   Source URLs are attached afterwards in code, so they can't be invented.
"""

from ai_pulse.llm import get_structured
from ai_pulse.progress import report_progress
from ai_pulse.state import Fact, PulseState, Report, fact_key

SYSTEM_PROMPT = """You are the editor of an AI news team. Today's date is {today}.
You receive a numbered list of facts gathered by several researchers about
the topic "{topic}".

Write a structured report:
- headline: short and factual, no hype
- summary: 2-3 sentences
- key_points: 4 to 8 points, most important first. Merge facts that say the
  same thing. Each point must cite the IDs of the facts that support it.

Use ONLY the facts provided. Do not add knowledge of your own, and keep
numbers and dates exactly as written in the facts."""


def dedupe_facts(facts: list[Fact], exclude: set[str] | None = None) -> list[Fact]:
    """Drop repeated facts (same claim from the same source) and excluded keys."""
    seen: set[str] = set(exclude or ())
    unique: list[Fact] = []
    for fact in facts:
        key = fact_key(fact)
        if key not in seen:
            seen.add(key)
            unique.append(fact)
    return unique


def format_facts(facts: list[Fact]) -> str:
    return "\n".join(
        f"[{i}] {f.claim} (source: {f.source_title}, {f.published_date or 'date unknown'})"
        for i, f in enumerate(facts)
    )


def clean_report(report: Report, n_facts: int) -> Report:
    """Remove fact IDs that don't exist, and points left with no support."""
    points = []
    for kp in report.key_points:
        ids = sorted({i for i in kp.fact_ids if 0 <= i < n_facts})
        if ids:
            points.append(kp.model_copy(update={"fact_ids": ids}))
    return report.model_copy(update={"key_points": points})


def compiler_node(state: PulseState) -> dict:
    facts = dedupe_facts(state.get("facts", []), exclude=set(state.get("rejected", [])))
    report_progress("compiler", f"Compiling report from {len(facts)} unique facts")
    if not facts:
        empty = Report(headline="No facts found", summary="The researchers returned no usable facts.", key_points=[])
        return {"unique_facts": [], "report": empty}

    model = get_structured("compiler", Report)
    report: Report = model.invoke(
        [
            ("system", SYSTEM_PROMPT.format(today=state["today"], topic=state["topic"])),
            ("human", format_facts(facts)),
        ],
        {"tags": ["compiler"]},
    )
    return {"unique_facts": facts, "report": clean_report(report, len(facts))}


def report_to_markdown(report: Report, facts: list[Fact]) -> str:
    """Render the report with numbered citations and a source list."""
    cited = sorted({i for kp in report.key_points for i in kp.fact_ids})
    number = {fact_id: n for n, fact_id in enumerate(cited, 1)}
    lines = [f"# {report.headline}", "", report.summary, ""]
    for kp in report.key_points:
        refs = "".join(f"[{number[i]}]" for i in kp.fact_ids)
        lines.append(f"- {kp.point} {refs}")
    lines += ["", "## Sources"]
    for fact_id in cited:
        f = facts[fact_id]
        lines.append(f"{number[fact_id]}. {f.source_title} ({f.published_date or 'n.d.'}) - {f.source_url}")
    return "\n".join(lines)
