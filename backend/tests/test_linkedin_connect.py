"""'Connect LinkedIn' OAuth flow, with LinkedIn's HTTP endpoints faked."""

import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from ai_pulse import api
from ai_pulse.tools import linkedin, linkedin_auth
from ai_pulse.tools.http_errors import PublishError


class Resp:
    is_success = True
    status_code = 200
    text = ""

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body


@pytest.fixture
def app_creds(monkeypatch):
    monkeypatch.setenv("LINKEDIN_CLIENT_ID", "cid")
    monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "csecret")


@pytest.fixture
def fake_linkedin(monkeypatch):
    sent = {}

    def post(url, data, timeout):
        sent["token_request"] = data
        return Resp({"access_token": "tok-123", "expires_in": 5184000})

    def get(url, headers, timeout):
        sent["userinfo_auth"] = headers["Authorization"]
        return Resp({"sub": "abc", "name": "Test Person"})

    monkeypatch.setattr(linkedin_auth.httpx, "post", post)
    monkeypatch.setattr(linkedin_auth.httpx, "get", get)
    return sent


def _state_from(url: str) -> str:
    query = parse_qs(urlparse(url).query)
    assert query["scope"] == ["openid profile w_member_social"]
    assert query["client_id"] == ["cid"]
    return query["state"][0]


def test_connect_saves_token_and_publisher_uses_it(app_creds, fake_linkedin):
    state = _state_from(linkedin_auth.authorization_url())
    status = linkedin_auth.complete("the-code", state)

    assert status["connected"] and status["name"] == "Test Person" and status["source"] == "connected"
    assert "tok-123" not in str(status)  # the browser never sees the token
    assert fake_linkedin["token_request"]["code"] == "the-code"
    assert fake_linkedin["userinfo_auth"] == "Bearer tok-123"
    assert linkedin._token() == "tok-123"
    assert linkedin.get_author_urn() == "urn:li:person:abc"
    assert linkedin.is_connected()

    linkedin_auth.disconnect()
    assert not linkedin.is_connected()


def test_state_is_single_use_and_checked(app_creds, fake_linkedin):
    state = _state_from(linkedin_auth.authorization_url())
    with pytest.raises(PublishError):
        linkedin_auth.complete("code", "forged-state")
    linkedin_auth.complete("code", state)
    with pytest.raises(PublishError):
        linkedin_auth.complete("code", state)  # replay


def test_expired_connection_is_ignored(monkeypatch):
    linkedin_auth.save_connection({"access_token": "old", "expires_at": time.time() - 1})
    assert linkedin_auth.load_connection() is None
    with pytest.raises(PublishError):
        linkedin._token()
    monkeypatch.setenv("LINKEDIN_ACCESS_TOKEN", "from-env")
    assert linkedin._token() == "from-env"


def test_connect_endpoints(app_creds, fake_linkedin, stub_graph, tmp_path):
    from ai_pulse.runs import RunManager, RunRegistry

    api.app.state.manager = RunManager(stub_graph, RunRegistry(str(tmp_path / "runs.sqlite")))
    try:
        with TestClient(api.app) as c:
            assert c.get("/api/linkedin").json()["connected"] is False

            r = c.get("/api/linkedin/connect", follow_redirects=False)
            assert r.status_code == 307 and r.headers["location"].startswith(linkedin_auth.AUTH_URL)
            state = _state_from(r.headers["location"])

            r = c.get(f"/api/linkedin/callback?code=abc&state={state}", follow_redirects=False)
            assert r.headers["location"].endswith("/settings?linkedin=connected")
            assert c.get("/api/linkedin").json()["name"] == "Test Person"
            assert c.get("/api/config").json()["platforms"]["linkedin"] is True

            r = c.get("/api/linkedin/callback?error=user_cancelled_login&error_description=You+cancelled", follow_redirects=False)
            assert "linkedin=error" in r.headers["location"] and "cancelled" in r.headers["location"]

            assert c.delete("/api/linkedin").status_code == 204
            assert c.get("/api/linkedin").json()["connected"] is False
    finally:
        del api.app.state.manager


def test_connect_without_app_credentials_explains(stub_graph, tmp_path):
    from ai_pulse.runs import RunManager, RunRegistry

    api.app.state.manager = RunManager(stub_graph, RunRegistry(str(tmp_path / "runs.sqlite")))
    try:
        with TestClient(api.app) as c:
            r = c.get("/api/linkedin/connect", follow_redirects=False)
            assert "linkedin=error" in r.headers["location"] and "LINKEDIN_CLIENT_ID" in r.headers["location"]
    finally:
        del api.app.state.manager
