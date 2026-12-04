"""Human-in-the-loop step: pauses the graph until you decide.

`interrupt()` saves the whole state in the checkpointer and stops the run.
The API (or CLI) later resumes it with `Command(resume=decision)`; at that
point `interrupt()` returns your decision and the node finishes.

Two ways to publish:
  mode="all"     every chosen platform in one go, then the run ends.
  mode="single"  one platform, then the graph comes back here so you can
                 post the next one (or press Finish).
"""

from langgraph.types import interrupt

from ai_pulse.state import PLATFORMS, TEXT_FIELD, Approval, PulseState

MAX_REVISIONS = 5


def _current_texts(state: PulseState) -> dict[str, str]:
    """The texts to show: your last approved edits if you already posted
    one platform of this draft, otherwise the writer's draft."""
    drafts = state["drafts"]
    texts = {TEXT_FIELD[p]: drafts.text_for(p) for p in PLATFORMS}
    previous = state.get("approval")
    if previous and previous.status == "approved" and previous.mode == "single":
        for field in texts:
            if getattr(previous, field):
                texts[field] = getattr(previous, field)
    return texts


def approval_node(state: PulseState) -> dict:
    drafts = state["drafts"]
    texts = _current_texts(state)
    previous = state.get("approval")
    decision = interrupt(
        {
            "type": "approval",
            "revision": state.get("revision", 1),
            **texts,
            "hashtags": drafts.hashtags,
            "image_prompt": drafts.image_prompt,
            "image_url": previous.image_url if previous and previous.status == "approved" else None,
            "publish_results": [r.model_dump(mode="json") for r in state.get("publish_results", [])],
        }
    )
    approval = Approval.model_validate(decision)

    if approval.status == "approved":
        if not approval.platforms:  # nothing to publish to
            return {"approval": approval.model_copy(update={"status": "cancelled"})}
        approval = approval.model_copy(
            update={field: (getattr(approval, field) or texts[field]).strip() for field in texts}
        )
    elif approval.status == "finished":
        # Keep the texts you posted so the run page can show them afterwards.
        approval = approval.model_copy(update={field: texts[field] for field in texts})
    return {"approval": approval}


def route_after_approval(state: PulseState) -> str:
    approval = state["approval"]
    if approval.status == "approved":
        return "publisher"
    if approval.status == "rejected" and state.get("revision", 0) < MAX_REVISIONS:
        return "social"
    return "__end__"


def route_after_publisher(state: PulseState) -> str:
    """Posting one platform at a time: go back to the review screen."""
    return "approval" if state["approval"].mode == "single" else "__end__"
