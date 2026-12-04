"""FastAPI backend for the React frontend.

Run:  uv run uvicorn ai_pulse.api:app --reload --port 8000

Endpoints
  GET  /api/health                  liveness
  GET  /api/config                  models, publish mode, which platforms are configured
  GET  /api/runs                    run history
  POST /api/runs        {topic, sources}  start a run (returns its id); sources are searched first
  GET  /api/runs/{id}               full state snapshot (+ approval payload if paused)
  GET  /api/runs/{id}/events        Server-Sent Events: live progress
  POST /api/runs/{id}/decision      approve (all at once or one platform) / reject / finish / cancel
  DELETE /api/runs/{id}             remove a finished run from history
  GET  /api/linkedin                connection status (never the token)
  GET  /api/linkedin/connect        start "Connect LinkedIn" (redirects to LinkedIn)
  GET  /api/linkedin/callback       LinkedIn sends you back here
  DELETE /api/linkedin              disconnect
"""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import urlencode

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator

load_dotenv()

from ai_pulse.agents.fact_checker import MAX_RETRIES, PASS_THRESHOLD  # noqa: E402
from ai_pulse.agents.publisher import configured_platforms, publish_mode  # noqa: E402
from ai_pulse.graph import build_graph, demo_mode, make_checkpointer  # noqa: E402
from ai_pulse.llm import ROLES, model_id  # noqa: E402
from ai_pulse.runs import TERMINAL, RunManager, RunRegistry  # noqa: E402
from ai_pulse.sources import MAX_SOURCES, PRESET_SOURCES, TECH_SOURCES, normalize_sources  # noqa: E402
from ai_pulse.state import Platform, PublishMode  # noqa: E402
from ai_pulse.tools import linkedin_auth  # noqa: E402
from ai_pulse.tools.http_errors import PublishError  # noqa: E402


def create_manager(graph=None) -> RunManager:
    graph = graph or build_graph(make_checkpointer())
    registry = RunRegistry(os.getenv("RUNS_DB", "data/runs.sqlite"))
    return RunManager(graph, registry)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "manager"):  # tests inject their own
        app.state.manager = create_manager()
    yield


app = FastAPI(title="AI Pulse API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)


def manager(request: Request) -> RunManager:
    return request.app.state.manager


class StartRun(BaseModel):
    topic: str = Field(min_length=3, max_length=300)
    # Websites to search first: the ticked checkboxes plus any typed in.
    sources: list[str] = Field(default_factory=list, max_length=MAX_SOURCES * 2)

    @field_validator("topic")
    @classmethod
    def topic_not_blank(cls, v: str) -> str:
        if len(v.strip()) < 3:
            raise ValueError("Type a topic of at least 3 characters")
        return v.strip()

    @field_validator("sources")
    @classmethod
    def clean_sources(cls, v: list[str]) -> list[str]:
        return normalize_sources(v)


class Decision(BaseModel):
    # approve: publish now. mode="all" posts every platform in `platforms` and
    # ends the run; mode="single" posts one and comes back for the next.
    # finish: stop after posting one at a time.
    action: Literal["approve", "reject", "finish", "cancel"]
    mode: PublishMode = "all"
    linkedin_post: str | None = Field(default=None, max_length=3000)
    facebook_post: str | None = Field(default=None, max_length=5000)
    instagram_caption: str | None = Field(default=None, max_length=2200)
    contra_post: str | None = Field(default=None, max_length=3000)
    platforms: list[Platform] = Field(default_factory=list)
    image_url: str | None = None
    feedback: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def check(self):
        if self.action == "approve" and not self.platforms:
            raise ValueError("Choose at least one platform to publish to")
        if self.action == "approve" and self.mode == "single" and len(self.platforms) != 1:
            raise ValueError("Posting one at a time takes exactly one platform")
        if self.action == "reject" and not (self.feedback or "").strip():
            raise ValueError("Feedback is required when rejecting")
        if self.image_url and not self.image_url.startswith("https://"):
            raise ValueError("Image URL must be a public https:// link")
        return self

    def to_resume(self) -> dict:
        status = {"approve": "approved", "reject": "rejected", "finish": "finished", "cancel": "cancelled"}[self.action]
        return {
            "status": status,
            "mode": self.mode,
            "linkedin_post": self.linkedin_post,
            "facebook_post": self.facebook_post,
            "instagram_caption": self.instagram_caption,
            "contra_post": self.contra_post,
            "platforms": list(dict.fromkeys(self.platforms)),
            "image_url": self.image_url or None,
            "feedback": self.feedback,
        }


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def config():
    return {
        "demo_mode": demo_mode(),
        "models": {role: model_id(role) for role in ROLES},
        "publish_mode": publish_mode(),
        # {"linkedin": true, "facebook": false, ...}: which ones can really post
        "platforms": configured_platforms(),
        "linkedin_configured": configured_platforms()["linkedin"],
        "instagram_configured": configured_platforms()["instagram"],
        "search_configured": demo_mode() or bool(os.getenv("TAVILY_API_KEY")),
        "langsmith": {
            "tracing": os.getenv("LANGSMITH_TRACING", "").lower() == "true" and bool(os.getenv("LANGSMITH_API_KEY")),
            "project": os.getenv("LANGSMITH_PROJECT", "default"),
        },
        "fact_check": {"pass_threshold": PASS_THRESHOLD, "max_retries": MAX_RETRIES},
        # The checkboxes on the New run page: [{"domain": "bbc.com", "name": "BBC News", "group": "news"}, ...]
        "preset_sources": [
            {"domain": d, "name": n, "group": "tech" if d in TECH_SOURCES else "news"} for d, n in PRESET_SOURCES.items()
        ],
        "max_sources": MAX_SOURCES,
    }


@app.get("/api/runs")
def list_runs(request: Request, limit: int = 50):
    return manager(request).registry.list(limit)


@app.post("/api/runs", status_code=201)
def start_run(body: StartRun, request: Request):
    run_id = manager(request).start(body.topic, body.sources)
    return {"id": run_id}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, request: Request):
    snap = manager(request).snapshot(run_id)
    if not snap:
        raise HTTPException(404, "Run not found")
    return snap


@app.post("/api/runs/{run_id}/decision")
def decide(run_id: str, body: Decision, request: Request):
    try:
        manager(request).resume(run_id, body.to_resume())
    except KeyError:
        raise HTTPException(404, "Run not found")
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    return {"ok": True}


@app.delete("/api/runs/{run_id}", status_code=204)
def delete_run(run_id: str, request: Request):
    m = manager(request)
    run = m.registry.get(run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    if run["status"] not in TERMINAL:
        raise HTTPException(409, "Only finished runs can be deleted")
    m.registry.delete(run_id)


@app.get("/api/runs/{run_id}/events")
async def events(run_id: str, request: Request, after: int = 0):
    m = manager(request)
    if not m.registry.get(run_id):
        raise HTTPException(404, "Run not found")
    # EventSource sends Last-Event-ID when it reconnects.
    last_id = request.headers.get("last-event-id")
    cursor = int(last_id) + 1 if last_id and last_id.isdigit() else after

    async def stream():
        nonlocal cursor
        idle = 0.0
        while not await request.is_disconnected():
            batch = m.events_since(run_id, cursor)
            for e in batch:
                cursor = e["seq"] + 1
                yield f"id: {e['seq']}\nevent: message\ndata: {json.dumps(e)}\n\n"
            if batch:
                idle = 0.0
            else:
                idle += 0.4
                if idle >= 15:  # keep proxies from closing the connection
                    idle = 0.0
                    yield ": ping\n\n"
            await asyncio.sleep(0.4)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------- LinkedIn connection


def frontend_url(path: str) -> str:
    return os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/") + path


@app.get("/api/linkedin")
def linkedin_status():
    return linkedin_auth.status()


@app.get("/api/linkedin/connect")
def linkedin_connect():
    try:
        return RedirectResponse(linkedin_auth.authorization_url())
    except PublishError as exc:
        return RedirectResponse(frontend_url(f"/settings?{urlencode({'linkedin': 'error', 'message': str(exc)})}"))


@app.get("/api/linkedin/callback")
def linkedin_callback(code: str | None = None, state: str | None = None, error: str | None = None, error_description: str | None = None):
    if error or not code or not state:
        message = error_description or error or "LinkedIn didn't send a sign-in code"
        return RedirectResponse(frontend_url(f"/settings?{urlencode({'linkedin': 'error', 'message': message[:300]})}"))
    try:
        linkedin_auth.complete(code, state)
    except (PublishError, KeyError) as exc:
        return RedirectResponse(frontend_url(f"/settings?{urlencode({'linkedin': 'error', 'message': str(exc)[:300]})}"))
    return RedirectResponse(frontend_url("/settings?linkedin=connected"))


@app.delete("/api/linkedin", status_code=204)
def linkedin_disconnect():
    linkedin_auth.disconnect()
