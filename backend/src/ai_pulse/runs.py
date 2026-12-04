"""Run manager for the API: starts graph runs in background threads, keeps a
live event log for the UI, and records each run in a small SQLite table.

The graph state itself lives in the LangGraph checkpointer; this module
only tracks metadata (topic, status, timestamps) and recent events.
"""

import sqlite3
import threading
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from langgraph.types import Command
from pydantic import BaseModel

from ai_pulse.graph import run_config

RunStatus = Literal["running", "awaiting_approval", "completed", "cancelled", "no_results", "failed"]
TERMINAL = {"completed", "cancelled", "no_results", "failed"}


def to_jsonable(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(v) for v in obj]
    return obj


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunRegistry:
    """Tiny SQLite table of runs (id, topic, status, ...)."""

    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock, self.conn:
            self.conn.execute(
                """CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, topic TEXT NOT NULL, status TEXT NOT NULL,
                    error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"""
            )
            # A server restart kills background threads: mark them failed.
            self.conn.execute(
                "UPDATE runs SET status='failed', error='Server restarted while running' WHERE status='running'"
            )

    def create(self, run_id: str, topic: str) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO runs VALUES (?, ?, 'running', NULL, ?, ?)", (run_id, topic, _now(), _now())
            )

    def update(self, run_id: str, status: RunStatus, error: str | None = None) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "UPDATE runs SET status=?, error=?, updated_at=? WHERE id=?", (status, error, _now(), run_id)
            )

    def get(self, run_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return dict(row) if row else None

    def list(self, limit: int = 50) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def delete(self, run_id: str) -> None:
        with self.lock, self.conn:
            self.conn.execute("DELETE FROM runs WHERE id=?", (run_id,))


class RunManager:
    def __init__(self, graph, registry: RunRegistry, max_events: int = 500):
        self.graph = graph
        self.registry = registry
        self.max_events = max_events
        self._events: dict[str, list[dict]] = {}
        self._seq: dict[str, int] = {}
        self._lock = threading.Lock()
        self._active: set[str] = set()

    # ---- events -----------------------------------------------------------

    def emit(self, run_id: str, event: dict) -> None:
        with self._lock:
            seq = self._seq.get(run_id, 0)
            self._seq[run_id] = seq + 1
            log = self._events.setdefault(run_id, [])
            log.append({"seq": seq, "time": _now(), **event})
            del log[: -self.max_events]

    def events_since(self, run_id: str, after: int) -> list[dict]:
        with self._lock:
            return [e for e in self._events.get(run_id, []) if e["seq"] >= after]

    # ---- lifecycle --------------------------------------------------------

    def start(self, topic: str, sources: list[str] | None = None) -> str:
        run_id = uuid.uuid4().hex[:12]
        sources = list(sources or [])
        self.registry.create(run_id, topic)
        message = f"Run started: {topic}" + (f" (searching {', '.join(sources)} first)" if sources else "")
        self.emit(run_id, {"type": "status", "status": "running", "message": message})
        inputs = {"topic": topic, "today": date.today().isoformat(), "sources": sources}
        self._spawn(run_id, topic, inputs)
        return run_id

    def resume(self, run_id: str, decision: dict) -> None:
        run = self.registry.get(run_id)
        if not run:
            raise KeyError(run_id)
        if run["status"] != "awaiting_approval" or run_id in self._active:
            raise ValueError(f"Run is {run['status']}, not awaiting approval")
        self.registry.update(run_id, "running")
        self.emit(run_id, {"type": "status", "status": "running", "message": f"Decision: {decision['status']}"})
        self._spawn(run_id, run["topic"], Command(resume=decision))

    def _spawn(self, run_id: str, topic: str, payload: Any) -> None:
        with self._lock:
            self._active.add(run_id)
        threading.Thread(target=self._execute, args=(run_id, topic, payload), daemon=True).start()

    def _execute(self, run_id: str, topic: str, payload: Any) -> None:
        config = run_config(run_id, topic)
        try:
            for mode, chunk in self.graph.stream(payload, config, stream_mode=["updates", "custom"]):
                if mode == "custom":
                    self.emit(run_id, {"type": "progress", **chunk})
                    continue
                for node, output in chunk.items():
                    if node != "__interrupt__":
                        self.emit(run_id, {"type": "node", "node": node, "data": to_jsonable(output)})

            snapshot = self.graph.get_state(config)
            status, message = self._final_status(snapshot)
            self.registry.update(run_id, status)
            self.emit(run_id, {"type": "status", "status": status, "message": message})
        except Exception as exc:
            self.registry.update(run_id, "failed", str(exc)[:1000])
            self.emit(run_id, {"type": "status", "status": "failed", "message": f"Run failed: {exc}"})
        finally:
            with self._lock:
                self._active.discard(run_id)

    @staticmethod
    def _final_status(snapshot) -> tuple[RunStatus, str]:
        values = snapshot.values
        if snapshot.interrupts:
            if values.get("publish_results"):
                return "awaiting_approval", "Posted. Choose the next platform, or finish"
            return "awaiting_approval", "Drafts are ready for your review"
        approval = values.get("approval")
        if values.get("publish_results"):
            return "completed", "Published"
        if approval is not None and approval.status in ("cancelled", "rejected", "finished"):
            return "cancelled", "Run cancelled"
        if values.get("verified_report") is not None and not values["verified_report"].key_points:
            return "no_results", "No claims could be verified, so nothing was drafted"
        return "completed", "Run finished"

    # ---- read -------------------------------------------------------------

    def snapshot(self, run_id: str) -> dict | None:
        run = self.registry.get(run_id)
        if not run:
            return None
        state = self.graph.get_state({"configurable": {"thread_id": run_id}})
        interrupt = state.interrupts[0].value if state.interrupts else None
        return {
            **run,
            "next": list(state.next),
            "interrupt": to_jsonable(interrupt),
            "state": to_jsonable(state.values),
            "active": run_id in self._active,
        }

    def wait_idle(self, run_id: str, timeout: float = 10) -> None:
        """Test helper: wait until the background thread finishes."""
        deadline = time.monotonic() + timeout
        while run_id in self._active and time.monotonic() < deadline:
            time.sleep(0.02)
