"""The demo graph exercises the real retry loop, interrupt and publisher."""

from langgraph.types import Command

from ai_pulse import demo
from ai_pulse.graph import build_graph, make_checkpointer


def test_demo_run_retries_then_waits_for_approval(monkeypatch, tmp_path):
    monkeypatch.setattr(demo, "DELAY", 0)
    monkeypatch.setattr(demo.time, "sleep", lambda s: None)
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "out"))
    graph = build_graph(make_checkpointer(str(tmp_path / "c.sqlite")), demo=True)
    cfg = {"configurable": {"thread_id": "demo"}}

    list(graph.stream({"topic": "demo", "today": "2026-12-03"}, cfg))
    state = graph.get_state(cfg)
    values = state.values
    assert state.next == ("approval",)
    assert values["retry_count"] == 1  # 4/7 verified < 70%, so one re-research round
    assert values["pass_rate"] >= 0.7
    assert all("$210 million" not in kp.point for kp in values["verified_report"].key_points)
    assert "https://example.com/" in values["drafts"].linkedin_post
    assert "https://example.com/" in values["drafts"].facebook_post and values["drafts"].contra_post

    list(graph.stream(Command(resume={"status": "approved", "platforms": ["linkedin"]}), cfg))
    assert graph.get_state(cfg).values["publish_results"][0].status == "dry_run"
