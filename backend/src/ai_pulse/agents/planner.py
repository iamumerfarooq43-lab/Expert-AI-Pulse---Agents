"""Agent 1 - Planner: turns a topic into focused research questions.

No tools: a single LLM call with structured output (a Pydantic schema), so
the result is always a clean list of questions.
"""

import os

from ai_pulse.llm import get_structured
from ai_pulse.progress import report_progress
from ai_pulse.state import PulseState, ResearchPlan

# Every question costs one researcher plus a fact-check of its claims, so
# this is the biggest lever on a run's token use. 3 covers most topics.
MAX_QUESTIONS = max(1, min(5, int(os.getenv("MAX_QUESTIONS", "3"))))

SYSTEM_PROMPT = """You are the research planner for an AI news team.
Today's date is {today}. Resolve relative dates ("this week", "this month")
against today's date and put explicit dates or months into the questions.

The topic may contain typos: write names correctly in the questions (for
example "cluade" is Claude, "open ai" is OpenAI, "nvidea" is NVIDIA).

Break the user's topic into {max_questions} specific, web-searchable questions.
Each question should target concrete facts: product launches, release dates,
benchmark numbers, funding, adoption or market-growth statistics.
Avoid overlapping questions."""


def planner_node(state: PulseState) -> dict:
    report_progress("planner", f"Planning research for: {state['topic']}")
    model = get_structured("planner", ResearchPlan)
    plan: ResearchPlan = model.invoke(
        [
            ("system", SYSTEM_PROMPT.format(today=state["today"], max_questions=f"at most {MAX_QUESTIONS}")),
            ("human", f"Topic: {state['topic']}"),
        ],
        {"tags": ["planner"]},
    )
    questions = [q.strip() for q in plan.questions if q.strip()][:MAX_QUESTIONS]
    report_progress("planner", f"Created {len(questions)} research questions")
    return {"questions": questions, "retry_count": 0, "revision": 0}
