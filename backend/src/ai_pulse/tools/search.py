"""Web search tool (Tavily). Created lazily so importing needs no API key.

With `sources` (e.g. ["bbc.com", "cnn.com"]) every search looks on those
sites first and only tops up from the rest of the web when they have too
little on the question.
"""

import json

from langchain_core.tools import BaseTool, tool
from langchain_tavily import TavilySearch

KEEP = ("title", "url", "published_date", "content")


def make_search_tool(max_results: int = 3, sources: list[str] | None = None) -> BaseTool:
    # topic="news" favours recent articles, which suits AI-launch research.
    tavily = TavilySearch(max_results=max_results, topic="news")
    sources = list(sources or [])

    def search(query: str, domains: list[str] | None = None) -> list[dict]:
        args = {"query": query}
        if domains:
            args["include_domains"] = domains
        try:
            result = tavily.invoke(args)
        except Exception as exc:
            # Tavily raises when a search finds nothing; that is not an error.
            if "No search results" in str(exc):
                return []
            raise
        if not isinstance(result, dict):
            return []
        # Snippets only: fetch_page reads the full article.
        return [
            {**{k: r.get(k) for k in KEEP}, "content": (r.get("content") or "")[:500]}
            for r in result.get("results", [])
        ]

    # A plain, obvious name: some models (e.g. gpt-oss) otherwise "remember"
    # built-in tools such as browser.search and call those instead.
    @tool
    def web_search(query: str) -> str:
        """Search the web for recent news. Returns titles, URLs, dates and snippets."""
        results = search(query, sources) if sources else []
        if len(results) < 2:  # the preferred sources had little: widen to the whole web
            seen = {r["url"] for r in results}
            results += [r for r in search(query) if r["url"] not in seen]
        if not results:
            return f"No results for {query!r}. Try different words."
        return json.dumps(results[: max_results + 1], ensure_ascii=False)

    return web_search
