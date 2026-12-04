"""Wires the six agents and the human approval step into one LangGraph.

                      ┌─> researcher (Q1) ─┐
    START -> planner ─┼─> researcher (Q2) ─┼─> compiler -> fact_checker
                      └─> researcher (Qn) ─┘                  │
         ▲  (failed claims, max 2 retries) ───────────────────┤
                                                              ▼
                     social <── reject + feedback ── approval (interrupt) <─┐
                       └──────────────────────────────>  │ approve            │ post one
                                                         ▼                    │ at a time
                                                     publisher ───────────────┘
                                                         │ all at once / finish
                                                         ▼
                                                        END

CLI:  uv run python -m ai_pulse.graph "Biggest AI model launches this week"
API:  uv run uvicorn ai_pulse.api:app --reload   (see api.py)
"""

import os
import sqlite3
import sys
import uuid
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send

from ai_pulse.agents.approval import approval_node, route_after_approval, route_after_publisher
from ai_pulse.agents.compiler import compiler_node, report_to_markdown
from ai_pulse.agents.fact_checker import fact_checker_node
from ai_pulse.agents.planner import planner_node
from ai_pulse.agents.publisher import publisher_node
from ai_pulse.agents.researcher import researcher_node
from ai_pulse.agents.social import social_node
from ai_pulse.state import PLATFORMS, SERIALIZABLE_TYPES, TEXT_FIELD, PulseState

def graph_concurrency() -> int:
    """How many graph tasks may run at once. Never below 2: LangGraph can
    stall with a limit of 1. To call the LLM one agent at a time, set
    MAX_CONCURRENCY=1; the researchers then take turns (see researcher.py)."""
    return max(2, int(os.getenv("MAX_CONCURRENCY", "2")))


def fan_out_research(state: PulseState) -> list[Send]:
    """Conditional edge: start one researcher per question, in parallel."""
    return [
        Send("researcher", {"question": q, "original_question": q, "today": state["today"], "sources": state.get("sources", [])})
        for q in state["questions"]
    ]


def route_after_fact_check(state: PulseState):
    """Retry failed claims, stop if nothing was verified, or go on to writing."""
    if state.get("retry_questions"):
        return [Send("researcher", {**q, "sources": state.get("sources", [])}) for q in state["retry_questions"]]
    if not state["verified_report"].key_points:
        return END
    return "social"


def demo_mode() -> bool:
    return os.getenv("DEMO_MODE", "").lower() == "true"


def build_graph(checkpointer=None, demo: bool | None = None):
    nodes = {
        "planner": planner_node,
        "researcher": researcher_node,
        "compiler": compiler_node,
        "fact_checker": fact_checker_node,
        "social": social_node,
    }
    if demo_mode() if demo is None else demo:
        from ai_pulse.demo import NODES

        nodes.update(NODES)

    builder = StateGraph(PulseState)
    for name, fn in nodes.items():
        builder.add_node(name, fn)
    builder.add_node("approval", approval_node)
    builder.add_node("publisher", publisher_node)

    builder.add_edge(START, "planner")
    builder.add_conditional_edges("planner", fan_out_research, ["researcher"])
    builder.add_edge("researcher", "compiler")  # waits for every parallel researcher
    builder.add_edge("compiler", "fact_checker")
    builder.add_conditional_edges("fact_checker", route_after_fact_check, ["researcher", "social", END])
    builder.add_edge("social", "approval")
    builder.add_conditional_edges("approval", route_after_approval, ["social", "publisher", END])
    builder.add_conditional_edges("publisher", route_after_publisher, ["approval", END])
    return builder.compile(checkpointer=checkpointer)


def serializer() -> JsonPlusSerializer:
    # Only our own schema classes may be rebuilt from the checkpoint DB.
    return JsonPlusSerializer(allowed_msgpack_modules=SERIALIZABLE_TYPES)


def make_checkpointer(path: str | None = None) -> SqliteSaver:
    """Persist every step in SQLite so paused runs survive a restart."""
    db_path = Path(path or os.getenv("CHECKPOINT_DB", "data/checkpoints.sqlite"))
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    return SqliteSaver(conn, serde=serializer())


def run_config(thread_id: str, topic: str) -> dict:
    return {
        "configurable": {"thread_id": thread_id},
        "max_concurrency": graph_concurrency(),
        "recursion_limit": 60,
        "run_name": f"ai-pulse: {topic[:60]}",
        "tags": ["ai-pulse"],
        "metadata": {"thread_id": thread_id, "topic": topic},
    }


# --------------------------------------------------------------------------
# CLI: approve in the terminal
# --------------------------------------------------------------------------


def _print_update(node: str, output: dict) -> None:
    if node == "planner":
        print("\n=== planner ===")
        for i, q in enumerate(output["questions"], 1):
            print(f"  Q{i}. {q}")
    elif node == "researcher":
        print(f"=== researcher: {len(output.get('facts', []))} facts ===")
        for err in output.get("errors", []):
            print(f"  ! {err}")
    elif node == "compiler":
        print(f"\n=== compiler: {len(output['unique_facts'])} unique facts ===")
    elif node == "fact_checker":
        print(f"=== fact_checker: {output['pass_rate']:.0%} verified ===")
        if output.get("retry_questions"):
            print(f"  -> re-researching {len(output['retry_questions'])} claims")
    elif node == "publisher":
        print("\n=== publisher ===")
        for r in output["publish_results"]:
            print(f"  {r.platform}: {r.status} {r.url or ''} {r.detail}")


def _ask_decision(payload: dict) -> dict:
    print("\n" + "=" * 70)
    print(f"DRAFTS (revision {payload['revision']})")
    print("=" * 70)
    for platform in PLATFORMS:
        print(f"\n--- {platform} ---\n" + payload[TEXT_FIELD[platform]])
    print("\n--- Image prompt ---\n" + payload["image_prompt"])
    choice = input("\n[a]pprove, [r]eject with feedback, [c]ancel? ").strip().lower()
    if choice.startswith("a"):
        raw = input(f"Platforms ({', '.join(PLATFORMS)}) [linkedin]: ").strip() or "linkedin"
        platforms = [p.strip() for p in raw.split(",") if p.strip() in PLATFORMS]
        wants_image = {"instagram", "facebook"} & set(platforms)
        image_url = input("Public image URL (needed for Instagram, optional for Facebook): ").strip() if wants_image else ""
        return {"status": "approved", "mode": "all", "platforms": platforms, "image_url": image_url or None}
    if choice.startswith("r"):
        return {"status": "rejected", "feedback": input("Feedback for the writer: ").strip() or "Make it better."}
    return {"status": "cancelled"}


def main() -> None:
    load_dotenv()
    topic = " ".join(sys.argv[1:]) or "Biggest AI model and product launches this week"
    graph = build_graph(make_checkpointer())
    config = run_config(f"cli-{uuid.uuid4().hex[:8]}", topic)

    # Date maths is done in code, not by the model (lesson from Rozi).
    payload = {"topic": topic, "today": date.today().isoformat()}
    while True:
        for update in graph.stream(payload, config, stream_mode="updates"):
            for node, output in update.items():
                if node != "__interrupt__":
                    _print_update(node, output)

        state = graph.get_state(config)
        if not state.interrupts:
            break
        payload = Command(resume=_ask_decision(state.interrupts[0].value))

    values = graph.get_state(config).values
    if values.get("verified_report"):
        print("\n" + report_to_markdown(values["verified_report"], values["unique_facts"]))
    print("\nDone.")


if __name__ == "__main__":
    main()
