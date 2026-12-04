"""API tests with the stubbed graph (no LLMs, no network)."""

import pytest
from fastapi.testclient import TestClient

from ai_pulse import api
from ai_pulse.runs import RunManager, RunRegistry


@pytest.fixture
def client(stub_graph, tmp_path):
    mgr = RunManager(stub_graph, RunRegistry(str(tmp_path / "runs.sqlite")))
    api.app.state.manager = mgr
    with TestClient(api.app) as c:
        yield c, mgr
    del api.app.state.manager


def _start(c, mgr):
    run_id = c.post("/api/runs", json={"topic": "AI launches this week"}).json()["id"]
    mgr.wait_idle(run_id)
    return run_id


def test_config_hides_secrets(client, monkeypatch):
    c, _ = client
    monkeypatch.setenv("LINKEDIN_ACCESS_TOKEN", "secret-token")
    body = c.get("/api/config").json()
    assert body["linkedin_configured"] is True and "secret-token" not in str(body)


def test_run_pauses_for_approval(client):
    c, mgr = client
    run_id = _start(c, mgr)
    snap = c.get(f"/api/runs/{run_id}").json()
    assert snap["status"] == "awaiting_approval"
    assert snap["interrupt"]["linkedin_post"] == "LI v1"
    assert snap["state"]["questions"] == ["q1", "q2"]
    assert [r["id"] for r in c.get("/api/runs").json()] == [run_id]

    kinds = [e["type"] for e in mgr.events_since(run_id, 0)]
    assert "node" in kinds and kinds[-1] == "status"


def test_decision_validation(client):
    c, mgr = client
    run_id = _start(c, mgr)
    assert c.post(f"/api/runs/{run_id}/decision", json={"action": "approve", "platforms": []}).status_code == 422
    assert c.post(f"/api/runs/{run_id}/decision", json={"action": "reject"}).status_code == 422
    bad_img = {"action": "approve", "platforms": ["instagram"], "image_url": "http://x"}
    assert c.post(f"/api/runs/{run_id}/decision", json=bad_img).status_code == 422
    assert c.post("/api/runs/nope/decision", json={"action": "cancel"}).status_code == 404
    two_singles = {"action": "approve", "mode": "single", "platforms": ["linkedin", "facebook"]}
    assert c.post(f"/api/runs/{run_id}/decision", json=two_singles).status_code == 422
    assert c.post(f"/api/runs/{run_id}/decision", json={"action": "approve", "platforms": ["tiktok"]}).status_code == 422


def test_config_lists_platforms(client, monkeypatch):
    c, _ = client
    monkeypatch.setenv("FACEBOOK_PAGE_ID", "1")
    monkeypatch.setenv("FACEBOOK_PAGE_ACCESS_TOKEN", "secret-fb")
    body = c.get("/api/config").json()
    assert body["platforms"]["facebook"] is True and body["platforms"]["contra"] is True
    assert "secret-fb" not in str(body)


def test_post_one_at_a_time_then_finish(client):
    c, mgr = client
    run_id = _start(c, mgr)
    c.post(f"/api/runs/{run_id}/decision", json={"action": "approve", "mode": "single", "platforms": ["contra"]})
    mgr.wait_idle(run_id)
    snap = c.get(f"/api/runs/{run_id}").json()
    assert snap["status"] == "awaiting_approval"
    assert snap["interrupt"]["publish_results"][0]["platform"] == "contra"

    c.post(f"/api/runs/{run_id}/decision", json={"action": "finish"})
    mgr.wait_idle(run_id)
    assert c.get(f"/api/runs/{run_id}").json()["status"] == "completed"


def test_approve_publishes_and_blocks_second_decision(client):
    c, mgr = client
    run_id = _start(c, mgr)
    r = c.post(f"/api/runs/{run_id}/decision", json={"action": "approve", "platforms": ["linkedin"], "linkedin_post": "Final"})
    assert r.status_code == 200
    mgr.wait_idle(run_id)
    snap = c.get(f"/api/runs/{run_id}").json()
    assert snap["status"] == "completed"
    assert snap["state"]["publish_results"][0]["status"] == "dry_run"
    assert c.post(f"/api/runs/{run_id}/decision", json={"action": "cancel"}).status_code == 409


def test_reject_then_cancel_and_delete(client):
    c, mgr = client
    run_id = _start(c, mgr)
    c.post(f"/api/runs/{run_id}/decision", json={"action": "reject", "feedback": "More detail"})
    mgr.wait_idle(run_id)
    snap = c.get(f"/api/runs/{run_id}").json()
    assert snap["status"] == "awaiting_approval" and snap["interrupt"]["revision"] == 2

    assert c.delete(f"/api/runs/{run_id}").status_code == 409  # still active
    c.post(f"/api/runs/{run_id}/decision", json={"action": "cancel"})
    mgr.wait_idle(run_id)
    assert c.get(f"/api/runs/{run_id}").json()["status"] == "cancelled"
    assert c.delete(f"/api/runs/{run_id}").status_code == 204
    assert c.get(f"/api/runs/{run_id}").status_code == 404


def test_failed_run_is_reported(client, monkeypatch):
    c, mgr = client
    from ai_pulse import graph as graph_module

    def boom(s):
        raise RuntimeError("Groq is down")

    monkeypatch.setattr(graph_module, "planner_node", boom)
    mgr.graph = graph_module.build_graph(mgr.graph.checkpointer)
    run_id = _start(c, mgr)
    snap = c.get(f"/api/runs/{run_id}").json()
    assert snap["status"] == "failed" and "Groq is down" in snap["error"]


def test_sources_are_cleaned_and_stored(client):
    c, mgr = client
    body = {"topic": "AI launches this week", "sources": ["bbc.com", "https://www.CNN.com/world", "bbc.com", " "]}
    run_id = c.post("/api/runs", json=body).json()["id"]
    mgr.wait_idle(run_id)
    assert c.get(f"/api/runs/{run_id}").json()["state"]["sources"] == ["bbc.com", "cnn.com"]


def test_bad_source_is_rejected(client):
    c, _ = client
    r = c.post("/api/runs", json={"topic": "AI launches", "sources": ["not a website"]})
    assert r.status_code == 422 and "website address" in r.text
    assert c.post("/api/runs", json={"topic": "   "}).status_code == 422


def test_config_lists_preset_sources(client):
    c, _ = client
    presets = c.get("/api/config").json()["preset_sources"]
    groups = {g: [s["name"] for s in presets if s["group"] == g] for g in ("news", "tech")}
    assert len(groups["news"]) == 5 and "BBC News" in groups["news"]
    assert len(groups["tech"]) == 5 and "OpenAI" in groups["tech"]
