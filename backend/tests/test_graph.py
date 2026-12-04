"""Graph wiring: fan-out, retry routing, interrupt/resume, approval paths."""

from langgraph.types import Command

from ai_pulse import graph as graph_module
from ai_pulse.state import KeyPoint, Report

from conftest import make_fact

CFG = {"configurable": {"thread_id": "t1"}}
START_INPUT = {"topic": "AI launches", "today": "2026-12-03"}


def _run(graph, payload):
    list(graph.stream(payload, CFG))
    return graph.get_state(CFG)


def test_graph_has_all_agents():
    nodes = set(graph_module.build_graph().get_graph().nodes)
    assert {"planner", "researcher", "compiler", "fact_checker", "social", "approval", "publisher"} <= nodes


def test_fan_out_sends_one_researcher_per_question():
    sends = graph_module.fan_out_research({"questions": ["q1", "q2", "q3"], "today": "d"})
    assert [s.node for s in sends] == ["researcher"] * 3
    assert [s.arg["original_question"] for s in sends] == ["q1", "q2", "q3"]


def test_route_after_fact_check():
    full = Report(headline="h", summary="s", key_points=[KeyPoint(point="p", fact_ids=[0])])
    empty = Report(headline="h", summary="s", key_points=[])
    retry = [{"question": "again", "original_question": "q", "today": "d"}]

    sends = graph_module.route_after_fact_check({"retry_questions": retry, "verified_report": full})
    assert [s.node for s in sends] == ["researcher"]
    assert graph_module.route_after_fact_check({"retry_questions": [], "verified_report": empty}) == "__end__"
    assert graph_module.route_after_fact_check({"retry_questions": [], "verified_report": full}) == "social"


def test_pauses_for_approval_then_publishes(stub_graph, tmp_path):
    state = _run(stub_graph, START_INPUT)
    assert state.next == ("approval",)
    assert state.interrupts[0].value["linkedin_post"] == "LI v1"
    assert len(state.values["facts"]) == 2  # both parallel researchers merged

    state = _run(stub_graph, Command(resume={"status": "approved", "platforms": ["linkedin"], "linkedin_post": "Edited!"}))
    assert state.next == ()
    [result] = state.values["publish_results"]
    assert result.status == "dry_run"
    files = list((tmp_path / "out" / "posts").glob("*_linkedin.md"))
    assert len(files) == 1 and "Edited!" in files[0].read_text(encoding="utf-8")


def test_reject_rewrites_drafts_then_pauses_again(stub_graph, stub_agents):
    _run(stub_graph, START_INPUT)
    state = _run(stub_graph, Command(resume={"status": "rejected", "feedback": "shorter"}))
    assert stub_agents["social"] == 2
    assert state.next == ("approval",)
    assert state.interrupts[0].value["linkedin_post"] == "LI v2"
    assert state.values["approval"].feedback == "shorter"


def test_cancel_ends_without_publishing(stub_graph):
    _run(stub_graph, START_INPUT)
    state = _run(stub_graph, Command(resume={"status": "cancelled"}))
    assert state.next == () and not state.values.get("publish_results")


def test_approve_without_platform_is_treated_as_cancel(stub_graph):
    _run(stub_graph, START_INPUT)
    state = _run(stub_graph, Command(resume={"status": "approved", "platforms": []}))
    assert state.values["approval"].status == "cancelled"
    assert not state.values.get("publish_results")


def test_fact_check_retry_loop(monkeypatch, stub_agents, tmp_path):
    """First check fails and asks for a retry; second check passes."""
    rounds = []

    def checker(s):
        rounds.append(len(s["facts"]))
        if len(rounds) == 1:
            return {
                "verified_report": s["report"], "pass_rate": 0.0, "retry_count": 1,
                "retry_questions": [{"question": "recheck", "original_question": "q1", "today": s["today"]}],
            }
        return {"verified_report": s["report"], "pass_rate": 1.0, "retry_questions": []}

    monkeypatch.setattr(graph_module, "fact_checker_node", checker)
    graph = graph_module.build_graph(graph_module.make_checkpointer(str(tmp_path / "c.sqlite")))
    state = _run(graph, START_INPUT)
    assert rounds == [2, 3]  # the retry researcher added one more fact
    assert stub_agents["researcher"][-1] == "recheck"
    assert state.next == ("approval",)


def test_no_verified_facts_ends_run(monkeypatch, stub_agents, tmp_path):
    monkeypatch.setattr(
        graph_module, "fact_checker_node",
        lambda s: {"verified_report": Report(headline="h", summary="s", key_points=[]), "pass_rate": 0.0, "retry_questions": []},
    )
    graph = graph_module.build_graph(graph_module.make_checkpointer(str(tmp_path / "c.sqlite")))
    state = _run(graph, START_INPUT)
    assert state.next == () and stub_agents["social"] == 0
    assert make_fact("x").claim == "x"


def test_post_one_platform_at_a_time_then_finish(stub_graph, tmp_path):
    _run(stub_graph, START_INPUT)
    one = {"status": "approved", "mode": "single", "platforms": ["linkedin"], "linkedin_post": "Edited LI"}
    state = _run(stub_graph, Command(resume=one))

    # Back on the review screen, with the LinkedIn result and your edit kept.
    assert state.next == ("approval",)
    review = state.interrupts[0].value
    assert [r["platform"] for r in review["publish_results"]] == ["linkedin"]
    assert review["linkedin_post"] == "Edited LI"
    assert review["facebook_post"] == "LI v1"  # stub drafts have no Facebook text: falls back to LinkedIn

    state = _run(stub_graph, Command(resume={"status": "approved", "mode": "single", "platforms": ["facebook"]}))
    assert state.next == ("approval",)
    assert {r.platform for r in state.values["publish_results"]} == {"linkedin", "facebook"}

    state = _run(stub_graph, Command(resume={"status": "finished"}))
    assert state.next == ()
    assert state.values["approval"].linkedin_post == "Edited LI"
    assert len(list((tmp_path / "out" / "posts").glob("*.md"))) == 2


def test_post_to_all_platforms_at_once(stub_graph, tmp_path):
    _run(stub_graph, START_INPUT)
    everything = {"status": "approved", "mode": "all", "platforms": ["linkedin", "facebook", "instagram", "contra"]}
    state = _run(stub_graph, Command(resume=everything))
    assert state.next == ()
    assert [r.platform for r in state.values["publish_results"]] == ["linkedin", "facebook", "instagram", "contra"]
    assert all(r.status == "dry_run" for r in state.values["publish_results"])


def test_max_concurrency_1_does_not_hang(stub_graph, monkeypatch):
    """LangGraph can stall with max_concurrency=1, so the graph keeps >= 2."""
    import threading

    monkeypatch.setenv("MAX_CONCURRENCY", "1")
    assert graph_module.graph_concurrency() == 2
    cfg = graph_module.run_config("t-conc", "topic")
    done = []
    worker = threading.Thread(target=lambda: (list(stub_graph.stream(START_INPUT, cfg)), done.append(True)), daemon=True)
    worker.start()
    worker.join(15)
    assert done and stub_graph.get_state(cfg).next == ("approval",)


def test_sources_reach_every_researcher_including_retries():
    sends = graph_module.fan_out_research({"questions": ["q1"], "today": "d", "sources": ["bbc.com"]})
    assert sends[0].arg["sources"] == ["bbc.com"]
    full = Report(headline="h", summary="s", key_points=[KeyPoint(point="p", fact_ids=[0])])
    retry = [{"question": "again", "original_question": "q", "today": "d"}]
    sends = graph_module.route_after_fact_check({"retry_questions": retry, "verified_report": full, "sources": ["cnn.com"]})
    assert sends[0].arg["sources"] == ["cnn.com"]
