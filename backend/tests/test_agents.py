"""Unit tests for the code-side logic inside each agent (no LLM calls)."""

from datetime import date

import pytest

from ai_pulse.agents import fact_checker, publisher, researcher
from ai_pulse.agents.approval import route_after_approval
from ai_pulse.agents.compiler import clean_report, dedupe_facts, report_to_markdown
from ai_pulse.agents.social import clean_hashtags, finalize_drafts
from ai_pulse.state import Approval, FactCheck, KeyPoint, PublishResult, Report, SocialDrafts, fact_key
from ai_pulse.tools.linkedin import default_api_version, to_little_text

from conftest import make_fact

# ---------------------------------------------------------------- researcher


def test_failed_researcher_is_recorded_not_fatal(monkeypatch):
    def boom(question, today, sources=None):
        raise RuntimeError("rate limited")

    monkeypatch.setattr(researcher, "research_question", boom)
    out = researcher.researcher_node({"question": "q1", "today": "2026-12-03"})
    assert out["facts"] == [] and "rate limited" in out["errors"][0]


def test_retry_facts_keep_original_question(monkeypatch):
    monkeypatch.setattr(researcher, "research_question", lambda q, t, s=None: [make_fact("c", question="whatever")])
    out = researcher.researcher_node({"question": "recheck...", "original_question": "Q1", "today": "d"})
    assert out["facts"][0].question == "Q1"


# ---------------------------------------------------------------- compiler


def test_dedupe_ignores_case_punctuation_slash_and_rejected():
    facts = [
        make_fact("Model X launched."),
        make_fact("model x launched", url="https://a.test/x/"),
        make_fact("Model X launched.", url="https://other.test"),
        make_fact("Rejected claim"),
    ]
    unique = dedupe_facts(facts, exclude={fact_key(make_fact("Rejected claim"))})
    assert [f.source_url for f in unique] == ["https://a.test/x", "https://other.test"]


def test_clean_report_drops_invalid_ids_and_unsupported_points():
    report = Report(headline="h", summary="s", key_points=[KeyPoint(point="ok", fact_ids=[0, 9]), KeyPoint(point="bad", fact_ids=[7])])
    assert [(kp.point, kp.fact_ids) for kp in clean_report(report, 2).key_points] == [("ok", [0])]


def test_markdown_numbers_cited_sources():
    facts = [make_fact("a", "https://a.test"), make_fact("b", "https://b.test")]
    md = report_to_markdown(Report(headline="H", summary="S", key_points=[KeyPoint(point="p", fact_ids=[1])]), facts)
    assert "- p [1]" in md and "https://b.test" in md and "https://a.test" not in md


# ---------------------------------------------------------------- fact checker


def _checks(facts, verdicts):
    return {
        fact_key(f): FactCheck(fact_key=fact_key(f), claim=f.claim, source_url=f.source_url, verdict=v, confidence=0.9, explanation="e")
        for f, v in zip(facts, verdicts)
    }


def _fc_state(facts, **extra):
    report = Report(headline="h", summary="s", key_points=[KeyPoint(point=f"p{i}", fact_ids=[i]) for i in range(len(facts))])
    return {"unique_facts": facts, "report": report, "today": "2026-12-03", **extra}


def test_fact_checker_requests_retry_when_pass_rate_low(monkeypatch):
    facts = [make_fact(f"c{i}", f"https://{i}.test") for i in range(4)]
    monkeypatch.setattr(fact_checker, "check_facts", lambda todo: _checks(todo, ["verified", "contradicted", "unverified", "unverified"]))
    out = fact_checker.fact_checker_node(_fc_state(facts, retry_count=0))
    assert out["pass_rate"] == 0.25
    assert out["retry_count"] == 1
    assert len(out["retry_questions"]) == 3 and len(out["rejected"]) == 3
    assert [kp.point for kp in out["verified_report"].key_points] == ["p0"]


def test_fact_checker_stops_after_max_retries(monkeypatch):
    facts = [make_fact("c0", "https://0.test"), make_fact("c1", "https://1.test")]
    monkeypatch.setattr(fact_checker, "check_facts", lambda todo: _checks(todo, ["verified", "contradicted"]))
    out = fact_checker.fact_checker_node(_fc_state(facts, retry_count=fact_checker.MAX_RETRIES))
    assert out["retry_questions"] == [] and out["rejected"] == []
    assert len(out["verified_report"].key_points) == 1


def test_fact_checker_only_checks_new_facts(monkeypatch):
    facts = [make_fact("old", "https://0.test"), make_fact("new", "https://1.test")]
    seen = []

    def check(todo):
        seen.extend(f.claim for f in todo)
        return _checks(todo, ["verified"] * len(todo))

    monkeypatch.setattr(fact_checker, "check_facts", check)
    fact_checker.fact_checker_node(_fc_state(facts, fact_checks=_checks(facts[:1], ["verified"])))
    assert seen == ["new"]


def test_unreachable_source_is_unverified(monkeypatch):
    monkeypatch.setattr(fact_checker, "fetch_sources", lambda urls: {u: None for u in urls})
    monkeypatch.setattr(fact_checker, "judge_claims", lambda pairs: pytest.fail("LLM must not be called"))
    [check] = fact_checker.check_facts([make_fact("c")]).values()
    assert check.verdict == "unverified" and check.confidence == 0


def test_low_confidence_verified_does_not_count():
    check = FactCheck(fact_key="k", claim="c", source_url="u", verdict="verified", confidence=0.3, explanation="e")
    assert not fact_checker.is_verified(check)


# ---------------------------------------------------------------- social


def test_clean_hashtags():
    assert clean_hashtags(["#AI", "ai", "Gen AI", "LLMs!", ""]) == ["AI", "GenAI", "LLMs"]


def test_finalize_adds_real_sources_and_respects_limits():
    drafts = SocialDrafts(linkedin_post="x" * 5000, instagram_caption="y" * 5000, hashtags=["AI"], image_prompt="p")
    sources = [make_fact("c", "https://www.example.com/news")]
    out = finalize_drafts(drafts, sources)
    assert len(out.linkedin_post) <= 3000 and "https://www.example.com/news" in out.linkedin_post
    assert len(out.instagram_caption) <= 2200 and "example.com" in out.instagram_caption
    assert out.linkedin_post.endswith("#AI")
    # No Facebook/Contra text from the model: both start from the LinkedIn body.
    assert out.facebook_post.startswith("x") and "https://www.example.com/news" in out.facebook_post
    assert len(out.contra_post) <= 3000 and "https://www.example.com/news" in out.contra_post


# ---------------------------------------------------------------- approval + publisher


def test_route_after_approval():
    assert route_after_approval({"approval": Approval(status="approved", platforms=["linkedin"])}) == "publisher"
    assert route_after_approval({"approval": Approval(status="rejected", feedback="f"), "revision": 1}) == "social"
    assert route_after_approval({"approval": Approval(status="rejected", feedback="f"), "revision": 5}) == "__end__"
    assert route_after_approval({"approval": Approval(status="cancelled")}) == "__end__"
    assert route_after_approval({"approval": Approval(status="finished")}) == "__end__"


def test_route_after_publisher():
    from ai_pulse.agents.approval import route_after_publisher

    assert route_after_publisher({"approval": Approval(status="approved", mode="single", platforms=["linkedin"])}) == "approval"
    assert route_after_publisher({"approval": Approval(status="approved", platforms=["linkedin"])}) == "__end__"


@pytest.mark.parametrize("approval", [None, Approval(status="rejected"), Approval(status="cancelled")])
def test_publisher_refuses_without_approval(approval):
    with pytest.raises(PermissionError):
        publisher.publisher_node({"topic": "t", "approval": approval})


def test_publisher_never_posts_twice(monkeypatch):
    monkeypatch.setenv("PUBLISH_MODE", "live")
    monkeypatch.setattr(publisher, "publish_linkedin_post", lambda text: pytest.fail("posted twice"))
    state = {
        "topic": "t",
        "approval": Approval(status="approved", platforms=["linkedin"], linkedin_post="hi"),
        "publish_results": [PublishResult(platform="linkedin", status="published", url="u")],
    }
    assert publisher.publisher_node(state)["publish_results"][0].status == "published"


def test_publisher_live_errors_are_reported(monkeypatch):
    monkeypatch.setenv("PUBLISH_MODE", "live")

    def fail(text):
        raise RuntimeError("401 bad token")

    monkeypatch.setattr(publisher, "publish_linkedin_post", fail)
    state = {"topic": "t", "approval": Approval(status="approved", platforms=["linkedin", "instagram"], linkedin_post="hi")}
    results = {r.platform: r for r in publisher.publisher_node(state)["publish_results"]}
    assert results["linkedin"].status == "failed" and "401" in results["linkedin"].detail
    assert results["instagram"].status == "skipped"  # no image URL


def test_publisher_live_facebook_and_contra(monkeypatch):
    monkeypatch.setenv("PUBLISH_MODE", "live")
    posted = {}

    def fake_facebook(text, image_url=None):
        posted["fb"] = (text, image_url)
        return "https://www.facebook.com/1_2"

    monkeypatch.setattr(publisher, "publish_facebook_post", fake_facebook)
    approval = Approval(status="approved", platforms=["facebook", "contra"], facebook_post="FB text", contra_post="Contra text")
    results = {r.platform: r for r in publisher.publisher_node({"topic": "t", "approval": approval})["publish_results"]}
    assert posted["fb"] == ("FB text", None)
    assert results["facebook"].status == "published" and results["facebook"].url.endswith("1_2")
    assert results["contra"].status == "manual" and results["contra"].url == "https://contra.com/"


def test_facebook_text_and_photo_posts(monkeypatch):
    from ai_pulse.tools import facebook

    monkeypatch.setenv("FACEBOOK_PAGE_ID", "123")
    monkeypatch.setenv("FACEBOOK_PAGE_ACCESS_TOKEN", "tok")
    calls = []

    class Resp:
        is_success = True

        def __init__(self, body):
            self.body = body

        def json(self):
            return self.body

    def fake_post(url, data, timeout):
        calls.append((url, data))
        return Resp({"id": "123_9"} if url.endswith("/feed") else {"id": "55", "post_id": "123_10"})

    monkeypatch.setattr(facebook.httpx, "post", fake_post)
    assert facebook.publish_facebook_post("hello") == "https://www.facebook.com/123_9"
    assert calls[-1][0].endswith("/123/feed") and calls[-1][1]["message"] == "hello"
    assert facebook.publish_facebook_post("pic", "https://img.test/a.png") == "https://www.facebook.com/123_10"
    assert calls[-1][0].endswith("/123/photos") and calls[-1][1]["caption"] == "pic"


def test_facebook_needs_config(monkeypatch):
    from ai_pulse.tools import facebook

    monkeypatch.delenv("FACEBOOK_PAGE_ID", raising=False)
    with pytest.raises(facebook.PublishError):
        facebook.publish_facebook_post("x")


# ---------------------------------------------------------------- linkedin format


def test_little_text_escapes_and_keeps_hashtags():
    out = to_little_text("Hello (world) @you #AI")
    assert out == r"Hello \(world\) \@you {hashtag|\#|AI}"


def test_default_api_version_wraps_year():
    assert default_api_version(date(2026, 1, 15)) == "202511"
    assert default_api_version(date(2026, 12, 3)) == "202610"


def test_researcher_extracts_when_stopped_at_tool_limit(monkeypatch):
    monkeypatch.setenv("RESEARCH_MODE", "agent")
    from langchain_core.messages import ToolMessage

    from ai_pulse.state import ResearchFindings

    page = ToolMessage(content="Lumen released Nova-3 today. https://a.test/nova", tool_call_id="1")

    class StoppedAgent:  # hit a tool limit: no structured_response
        def invoke(self, inputs, config):
            return {"messages": [page]}

    seen = {}

    def fake_extract(question, today, messages):
        seen["messages"] = messages
        return ResearchFindings(facts=[make_fact("Lumen released Nova-3", "https://a.test/nova")])

    monkeypatch.setattr(researcher, "build_researcher", lambda today, sources=None: StoppedAgent())
    monkeypatch.setattr(researcher, "extract_findings", fake_extract)
    facts = researcher.research_question("q", "2026-12-04")
    assert [f.claim for f in facts] == ["Lumen released Nova-3"] and seen["messages"] == [page]


def test_researcher_retries_malformed_tool_call(monkeypatch):
    monkeypatch.setenv("RESEARCH_MODE", "agent")
    from ai_pulse.state import ResearchFindings

    calls = []

    class FlakyAgent:
        def invoke(self, inputs, config):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("Error code: 400 - tool_use_failed: attempted to call tool 'repo_browser.search'")
            from langchain_core.messages import ToolMessage

            return {"messages": [ToolMessage(content="page https://a.test/x", tool_call_id="1")]}

    monkeypatch.setattr(researcher, "build_researcher", lambda today, sources=None: FlakyAgent())
    monkeypatch.setattr(
        researcher, "extract_findings", lambda q, t, m: ResearchFindings(facts=[make_fact("ok", "https://a.test/x")])
    )
    assert len(researcher.research_question("q", "d")) == 1 and len(calls) == 2


# ---------------------------------------------------------------- news sources


class FakeTavily:
    def __init__(self, by_domain):
        self.by_domain, self.calls = by_domain, []

    def invoke(self, args):
        domains = tuple(args.get("include_domains") or ())
        self.calls.append(domains)
        rows = self.by_domain.get(domains)
        if rows is None:
            raise RuntimeError(f"No search results found for '{args['query']}'.")
        return {"results": [{"title": u, "url": u, "content": "x" * 900} for u in rows]}


def _search_tool(monkeypatch, fake, sources):
    from ai_pulse.tools import search

    monkeypatch.setattr(search, "TavilySearch", lambda **kw: fake)
    return search.make_search_tool(sources=sources)


def test_search_uses_chosen_sources_first(monkeypatch):
    import json

    fake = FakeTavily({("bbc.com",): ["https://bbc.com/a", "https://bbc.com/b"], (): ["https://other.com/x"]})
    out = json.loads(_search_tool(monkeypatch, fake, ["bbc.com"]).invoke({"query": "ai"}))
    assert [r["url"] for r in out] == ["https://bbc.com/a", "https://bbc.com/b"]
    assert fake.calls == [("bbc.com",)] and len(out[0]["content"]) == 500


def test_search_widens_when_sources_have_nothing(monkeypatch):
    import json

    fake = FakeTavily({(): ["https://other.com/x"]})  # bbc.com search finds nothing
    out = json.loads(_search_tool(monkeypatch, fake, ["bbc.com"]).invoke({"query": "ai"}))
    assert [r["url"] for r in out] == ["https://other.com/x"] and fake.calls == [("bbc.com",), ()]


def test_search_with_no_results_is_not_an_error(monkeypatch):
    out = _search_tool(monkeypatch, FakeTavily({}), []).invoke({"query": "ai"})
    assert out.startswith("No results")


def test_researcher_gets_the_runs_sources(monkeypatch):
    seen = {}
    monkeypatch.setattr(researcher, "research_question", lambda q, t, s=None: seen.setdefault("s", s) and [])
    researcher.researcher_node({"question": "q", "today": "d", "sources": ["bbc.com"]})
    assert seen["s"] == ["bbc.com"]


def test_normalize_source():
    from ai_pulse.sources import normalize_source

    assert normalize_source("https://www.BBC.co.uk/news/tech") == "bbc.co.uk"
    assert normalize_source("techcrunch.com") == "techcrunch.com"
    with pytest.raises(ValueError):
        normalize_source("Al Jazeera")


# ---------------------------------------------------------------- structured output


def test_groq_models_use_json_schema_not_forced_tool_calls(monkeypatch):
    from ai_pulse.llm import structured_method

    monkeypatch.setenv("PLANNER_MODEL", "groq:openai/gpt-oss-120b")
    assert structured_method("planner") == "json_schema"
    monkeypatch.setenv("PLANNER_MODEL", "anthropic:claude-sonnet-5-5")
    assert structured_method("planner") is None


def test_malformed_replies_are_retried_but_other_errors_are_not():
    from ai_pulse.llm import _RetryMalformed

    calls = []

    class Flaky:
        def invoke(self, messages, config=None):
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("Error code: 400 - Tool choice is required ... 'code': 'tool_use_failed'")
            return "ok"

    assert _RetryMalformed(Flaky(), 3).invoke([]) == "ok" and len(calls) == 3

    class Broken:
        def invoke(self, messages, config=None):
            calls.append(1)
            raise RuntimeError("Error code: 401 - invalid_api_key")

    calls.clear()
    with pytest.raises(RuntimeError):
        _RetryMalformed(Broken(), 3).invoke([])
    assert len(calls) == 1
    out = _RetryMalformed(Broken(), 3).batch([[], []], {"max_concurrency": 2}, return_exceptions=True)
    assert all(isinstance(o, RuntimeError) for o in out)


def test_extract_skips_when_nothing_was_read():
    from langchain_core.messages import ToolMessage

    msgs = [ToolMessage(content="No results for 'x'. Try different words.", tool_call_id="1")]
    assert researcher.extract_findings("q", "d", msgs).facts == []


# ---------------------------------------------------------------- run-stopping and made-up sources

TPD = "Error code: 429 - Rate limit reached for model on tokens per day (TPD): Limit 200000. Please try again in 3m48s"


def test_made_up_source_urls_are_dropped(monkeypatch):
    monkeypatch.setenv("RESEARCH_MODE", "agent")
    from langchain_core.messages import ToolMessage

    from ai_pulse.state import ResearchFindings

    class Agent:
        def invoke(self, inputs, config):
            return {"messages": [ToolMessage(content='[{"url": "https://real.test/a"}]', tool_call_id="1")]}

    found = [make_fact("real", "https://real.test/a/"), make_fact("invented", "https://shattered.io/made-up")]
    monkeypatch.setattr(researcher, "build_researcher", lambda today, sources=None: Agent())
    monkeypatch.setattr(researcher, "extract_findings", lambda q, t, m: ResearchFindings(facts=found))
    assert [f.claim for f in researcher.research_question("q", "d")] == ["real"]


def test_daily_limit_stops_the_run_instead_of_failing_one_researcher(monkeypatch):
    def out_of_quota(q, t, s=None):
        raise RuntimeError(TPD)

    monkeypatch.setattr(researcher, "research_question", out_of_quota)
    with pytest.raises(RuntimeError, match="tokens per day"):
        researcher.researcher_node({"question": "q", "today": "d"})


def test_daily_limit_in_fact_check_is_not_a_rejected_claim(monkeypatch):
    class Model:
        def batch(self, inputs, config=None, return_exceptions=False):
            return [RuntimeError(TPD) for _ in inputs]

    monkeypatch.setattr(fact_checker, "get_structured", lambda role, schema: Model())
    with pytest.raises(RuntimeError, match="tokens per day"):
        fact_checker.judge_claims([("claim", "source text")])


def test_fetch_falls_back_to_a_browser_request(monkeypatch):
    from ai_pulse.tools import fetch

    class Resp:
        status_code, headers, text = 200, {"content-type": "text/html"}, "<html><body><p>Hello</p></body></html>"

    monkeypatch.setattr(fetch.trafilatura, "fetch_url", lambda url: None)
    monkeypatch.setattr(fetch.httpx, "get", lambda url, **kw: Resp())
    monkeypatch.setattr(fetch.trafilatura, "extract", lambda html, **kw: "Hello")
    assert fetch.fetch_text("https://docs.example.test/page") == "Hello"


# ---------------------------------------------------------------- token savers


def test_fact_checker_reads_only_the_relevant_passages():
    filler = " ".join(f"Unrelated sentence number {i} about the weather." for i in range(400))
    page = f"Lumen launches Nova-3. {filler} Lumen said Nova-3 scores 91.2% on MMLU. {filler}"
    text = fact_checker.relevant_passages("Nova-3 scored 91.2% on MMLU", page, budget=600)
    assert "91.2% on MMLU" in text and text.startswith("Lumen launches Nova-3") and len(text) <= 800
    assert fact_checker.relevant_passages("x", "short page") == "short page"


def test_fast_research_reads_top_pages_without_an_agent(monkeypatch):
    import json

    from ai_pulse.state import ResearchFindings

    class Search:
        def invoke(self, args):
            Search.query = args["query"]
            return json.dumps([{"url": f"https://n.test/{i}", "title": "t", "content": "c"} for i in range(4)])

    monkeypatch.setenv("RESEARCH_MODE", "fast")
    monkeypatch.setattr(researcher, "make_search_tool", lambda **kw: Search())
    monkeypatch.setattr(researcher, "fetch_text", lambda url: f"text of {url}")
    monkeypatch.setattr(researcher, "build_researcher", lambda *a, **k: pytest.fail("agent must not run"))
    seen = {}

    def extract(q, t, messages):
        seen["messages"] = messages
        return ResearchFindings(facts=[make_fact("a", "https://n.test/1"), make_fact("b", "https://made.up/x")])

    monkeypatch.setattr(researcher, "extract_findings", extract)
    facts = researcher.research_question('Q -- Re-check this claim ...: "Nova-3 is out"', "d")
    assert Search.query == "Nova-3 is out"  # a re-check searches the claim itself
    assert len(seen["messages"]) == 1 + researcher.FAST_PAGES and [f.claim for f in facts] == ["a"]


def test_gpt_oss_thinks_briefly(monkeypatch):
    from ai_pulse.llm import thinking_options

    assert thinking_options("groq:openai/gpt-oss-120b") == {"reasoning_effort": "low"}
    assert thinking_options("google_genai:gemini-3.5-flash-lite") == {}
    monkeypatch.setenv("REASONING_EFFORT", "default")
    assert thinking_options("groq:openai/gpt-oss-120b") == {}
