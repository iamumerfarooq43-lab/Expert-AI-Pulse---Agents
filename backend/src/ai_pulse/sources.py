"""News sources the researchers search first, chosen per run in the UI."""

import re
from urllib.parse import urlparse

# The checkboxes on the New run page, in two groups. The frontend shows the names.
NEWS_SOURCES: dict[str, str] = {
    "cnn.com": "CNN",
    "bbc.com": "BBC News",
    "news.sky.com": "Sky News",
    "theguardian.com": "The Guardian",
    "aljazeera.com": "Al Jazeera",
}
# The companies' own blogs and newsrooms: first-hand AI announcements.
TECH_SOURCES: dict[str, str] = {
    "blog.google": "Google",
    "nvidia.com": "NVIDIA",
    "anthropic.com": "Claude (Anthropic)",
    "openai.com": "OpenAI",
    "ai.meta.com": "Meta AI",
}
PRESET_SOURCES: dict[str, str] = {**NEWS_SOURCES, **TECH_SOURCES}

MAX_SOURCES = 15
_DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def normalize_source(value: str) -> str:
    """'https://www.BBC.co.uk/news' -> 'bbc.co.uk'. Raises ValueError if it isn't a website."""
    text = value.strip().lower()
    host = urlparse(text if "://" in text else f"https://{text}").hostname or ""
    host = host.removeprefix("www.")
    if not _DOMAIN.match(host):
        raise ValueError(f"{value.strip()!r} isn't a website address. Type it like bbc.com or techcrunch.com")
    return host


def normalize_sources(values: list[str]) -> list[str]:
    domains = list(dict.fromkeys(normalize_source(v) for v in values if v.strip()))
    if len(domains) > MAX_SOURCES:
        raise ValueError(f"Choose at most {MAX_SOURCES} sources")
    return domains
