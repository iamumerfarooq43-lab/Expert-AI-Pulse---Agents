"""Fetch a web page and return its main article text."""

import os

import httpx
import trafilatura
from langchain_core.tools import tool

# Keep tool output small: the whole researcher conversation must fit in a
# free Groq model's 8,000 tokens-per-minute limit.
MAX_CHARS = int(os.getenv("FETCH_MAX_CHARS", "2000"))


# Some sites refuse trafilatura's default client or redirect in ways it
# doesn't follow (docs.anthropic.com -> claude.com); a normal browser
# request works there.
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en;q=0.9",
}


def _download(url: str) -> str | None:
    try:
        downloaded = trafilatura.fetch_url(url)
    except Exception:
        downloaded = None
    if downloaded:
        return downloaded
    try:
        r = httpx.get(url, headers=BROWSER_HEADERS, follow_redirects=True, timeout=15)
    except Exception:
        return None
    return r.text if r.status_code == 200 and "html" in r.headers.get("content-type", "html") else None


def fetch_text(url: str, max_chars: int = MAX_CHARS) -> str | None:
    """Plain helper: main text of a page, or None if it can't be read."""
    downloaded = _download(url)
    if not downloaded:
        return None
    text = trafilatura.extract(downloaded, include_comments=False, include_tables=True)
    return text[:max_chars] if text else None


@tool
def fetch_page(url: str) -> str:
    """Download a web page and return its main text content (truncated).

    Use this to read the full article behind a search result before
    extracting facts from it.
    """
    text = fetch_text(url)
    return text if text else f"ERROR: could not read readable text from {url}"
