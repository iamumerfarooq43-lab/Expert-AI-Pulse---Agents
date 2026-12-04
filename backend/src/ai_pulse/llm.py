"""Model factory: each agent can use a different model, chosen in .env.

Model ids are "provider:model", for example
  groq:openai/gpt-oss-120b         (GROQ_API_KEY)
  google_genai:gemini-3.5-flash-lite (GEMINI_API_KEY, free key at aistudio.google.com)
  anthropic:claude-sonnet-5-5      (ANTHROPIC_API_KEY)
Free tiers limit each model separately, so giving agents different models
spreads a run over several daily allowances.
"""

import os

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

DEFAULT_MODEL = "groq:openai/gpt-oss-120b"
ROLES = ("planner", "researcher", "compiler", "fact_checker", "social")


def model_id(role: str) -> str:
    return os.getenv(f"{role.upper()}_MODEL") or DEFAULT_MODEL


def get_model(role: str, temperature: float = 0.0, max_tokens: int | None = None) -> BaseChatModel:
    """Return the chat model for an agent role, e.g. get_model("planner")."""
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}")
    # Rate limits (HTTP 429) are retried, honouring the wait time the
    # provider sends back: free tiers hit their per-minute limits often.
    retries = int(os.getenv("LLM_MAX_RETRIES", "10"))
    extra = {"max_tokens": max_tokens} if max_tokens else {}
    extra.update(thinking_options(model_id(role)))
    return init_chat_model(model_id(role), temperature=temperature, max_retries=retries, **extra)


def thinking_options(model: str) -> dict:
    """Keep "thinking" short. Reasoning models think before they answer, and
    those hidden tokens count toward the daily limit: on gpt-oss they were
    often most of a run's tokens. Our tasks (extract, check, write) need
    little of it. REASONING_EFFORT=low|medium|high, or "default" to not set it."""
    effort = os.getenv("REASONING_EFFORT", "low").lower()
    if effort == "default":
        return {}
    if model.startswith("groq:") and "gpt-oss" in model:
        return {"reasoning_effort": effort}
    if model.startswith("google_genai:") and os.getenv("GEMINI_THINKING_LEVEL"):
        # Gemini 3+ only (older Gemini models reject it), so opt-in.
        return {"thinking_level": os.getenv("GEMINI_THINKING_LEVEL")}
    return {}


def structured_method(role: str) -> str | None:
    """How to ask a model for structured output.

    The usual way ("function_calling") forces the model to call a tool.
    Groq's gpt-oss models sometimes answer in plain text instead, and Groq
    rejects that with "Tool choice is required, but model did not call a
    tool". Groq's JSON-schema output forces no tool call, so use it there.
    Override with STRUCTURED_OUTPUT_METHOD in .env.
    """
    if method := os.getenv("STRUCTURED_OUTPUT_METHOD"):
        return method
    return "json_schema" if model_id(role).startswith("groq:") else None


# Groq error codes for a malformed reply. They are random, so worth a retry.
RETRYABLE_CODES = ("tool_use_failed", "output_parse_failed", "json_validate_failed")


def is_daily_limit(exc: BaseException) -> bool:
    """The provider's daily allowance is used up: nothing else will work today,
    so the run should stop instead of marking claims as unconfirmed."""
    text = str(exc)
    return "tokens per day" in text or "(TPD)" in text or "requests per day" in text or "(RPD)" in text


def is_retryable(exc: BaseException) -> bool:
    return any(code in str(exc) for code in RETRYABLE_CODES) or type(exc).__name__ == "OutputParserException"


def get_structured(role: str, schema, temperature: float = 0.0, max_tokens: int | None = None, attempts: int = 3):
    """A model that returns `schema` (a Pydantic class), retrying malformed replies."""
    model = get_model(role, temperature=temperature, max_tokens=max_tokens)
    method = structured_method(role)
    structured = model.with_structured_output(schema, **({"method": method} if method else {}))
    return _RetryMalformed(structured, attempts)


class _RetryMalformed:
    """Retry only malformed replies (not rate limits: the client already waits for those)."""

    def __init__(self, runnable, attempts: int):
        self.runnable, self.attempts = runnable, attempts

    def invoke(self, messages, config=None):
        for attempt in range(1, self.attempts + 1):
            try:
                return self.runnable.invoke(messages, config)
            except Exception as exc:
                if attempt == self.attempts or not is_retryable(exc):
                    raise

    def batch(self, inputs, config=None, return_exceptions: bool = False):
        from langchain_core.runnables.config import ContextThreadPoolExecutor

        workers = (config or {}).get("max_concurrency") or 2

        def one(messages):
            try:
                return self.invoke(messages, config and {k: v for k, v in config.items() if k != "max_concurrency"})
            except Exception as exc:
                if return_exceptions:
                    return exc
                raise

        with ContextThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(one, inputs))
