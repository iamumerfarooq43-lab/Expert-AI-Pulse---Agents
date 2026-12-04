"""Live progress messages from inside nodes.

LangGraph's `get_stream_writer()` sends custom events to anyone streaming
with stream_mode="custom" (our API forwards them to the React UI). Outside a
graph run (e.g. unit tests calling a node directly) it is a no-op.
"""

from langgraph.config import get_stream_writer


def report_progress(agent: str, message: str) -> None:
    try:
        writer = get_stream_writer()
    except Exception:
        return
    writer({"agent": agent, "message": message})
