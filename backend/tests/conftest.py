"""Shared fixtures: a graph whose LLM agents are replaced by stubs, so tests
run offline. Routing, reducers, interrupts, checkpointing and the publisher
are the real code."""

import pytest

from ai_pulse import graph as graph_module
from ai_pulse.state import Fact, KeyPoint, Report, SocialDrafts


def make_fact(claim: str, url: str = "https://a.test/x", question: str = "q") -> Fact:
    return Fact(claim=claim, source_url=url, source_title="Source", question=question)


@pytest.fixture(autouse=True)
def isolated_linkedin(monkeypatch, tmp_path):
    """Never read or write your real LinkedIn connection in tests, and never
    send test runs to LangSmith (api.py loads your .env)."""
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LINKEDIN_CONNECTION_FILE", str(tmp_path / "linkedin.json"))
    for var in ("LINKEDIN_ACCESS_TOKEN", "LINKEDIN_AUTHOR_URN", "LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def stub_agents(monkeypatch, tmp_path):
    calls = {"social": 0, "researcher": []}
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("PUBLISH_MODE", "dry_run")

    monkeypatch.setattr(graph_module, "planner_node", lambda s: {"questions": ["q1", "q2"], "retry_count": 0, "revision": 0})

    def researcher(s):
        calls["researcher"].append(s["question"])
        return {"facts": [make_fact(f"fact {s['question']}", f"https://{abs(hash(s['question']))}.test")]}

    def compiler(s):
        facts = s["facts"]
        return {
            "unique_facts": facts,
            "report": Report(headline="H", summary="S", key_points=[KeyPoint(point="p", fact_ids=list(range(len(facts))))]),
        }

    def fact_checker(s):
        return {"verified_report": s["report"], "pass_rate": 1.0, "retry_questions": []}

    def social(s):
        calls["social"] += 1
        return {
            "drafts": SocialDrafts(linkedin_post=f"LI v{calls['social']}", instagram_caption="IG", hashtags=["AI"], image_prompt="img"),
            "revision": s.get("revision", 0) + 1,
        }

    monkeypatch.setattr(graph_module, "researcher_node", researcher)
    monkeypatch.setattr(graph_module, "compiler_node", compiler)
    monkeypatch.setattr(graph_module, "fact_checker_node", fact_checker)
    monkeypatch.setattr(graph_module, "social_node", social)
    return calls


@pytest.fixture
def stub_graph(stub_agents, tmp_path):
    return graph_module.build_graph(graph_module.make_checkpointer(str(tmp_path / "ckpt.sqlite")))
