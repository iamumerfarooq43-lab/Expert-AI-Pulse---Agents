# AI Pulse

> 🚧 **Work in progress.** This project is still under active development. Features, setup steps and APIs may change.

A team of AI agents, built with **LangGraph**, **LangChain** and **LangSmith**, that researches AI news on the web, fact-checks every claim against its source, drafts posts for LinkedIn, Facebook, Instagram and Contra, and publishes them **only after you approve**: to every platform in one click, or one platform at a time.

```
                      ┌─> researcher (Q1) ─┐
    START -> planner ─┼─> researcher (Q2) ─┼─> compiler -> fact_checker
                      └─> researcher (Qn) ─┘                  │
         ▲  failed claims, max 2 retries ─────────────────────┤
                                                              ▼
                     writer <── request changes ── your review (interrupt)
                                                         │ approve
                                                         ▼
                                                     publisher -> END
```

| # | Agent | What it does | LangGraph / LangChain idea |
|---|-------|--------------|----------------------------|
| 1 | Planner | Splits your topic into 3–5 research questions | `with_structured_output` (Pydantic) |
| 2 | Researcher ×N | Searches (Tavily), reads pages, returns facts with sources | `create_agent` tool loop, **`Send` fan-out** |
| 3 | Compiler | Dedupes facts and writes a cited report | **reducers** (`operator.add`) for fan-in |
| 4 | Fact-checker | Re-reads each source and judges every claim | conditional edges, **retry loop**, `model.batch` |
| 5 | Writer | LinkedIn, Facebook and Contra posts + Instagram caption, from verified points only | prompt revision with human feedback |
| – | You | Edit, approve, request changes or cancel | **`interrupt()` + SQLite checkpointer** |
| 6 | Publisher | Posts to LinkedIn / Facebook / Instagram, prepares Contra (or saves files in dry-run) | side-effect node with a hard approval guard, loops back to review when posting one at a time |

```
ai-pulse/
  backend/    Python: LangGraph agents + FastAPI (uv)
  frontend/   React 19 + Vite + Tailwind v4 + TanStack Query
```

---

## 1. Try it in 2 minutes (no API keys)

Demo mode replaces the LLM and web agents with scripted ones that use **fictional** companies. Everything else (parallel lanes, the fact-check retry loop, approval, publishing to files) is the real code.

Terminal 1, backend:
```powershell
cd backend
uv sync
uv run --env-file .env.demo uvicorn ai_pulse.api:app --port 8000
```

Terminal 2, frontend:
```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and start a run.

## 2. Run it for real

1. Get keys:
   - **Groq**: https://console.groq.com (free)
   - **Tavily**: https://tavily.com (free tier)
   - **LangSmith**: https://smith.langchain.com (free tier)
   - Optional: **Anthropic** for a stronger fact-checker
2. Create the env file and fill in the keys:
   ```powershell
   cd backend
   Copy-Item .env.example .env
   ```
3. Start the backend with `.env`:
   ```powershell
   uv run uvicorn ai_pulse.api:app --reload --port 8000
   ```
4. Start the frontend as above, or use the CLI instead of the UI (you approve in the terminal):
   ```powershell
   uv run python -m ai_pulse.graph "Biggest AI model launches this week"
   ```

Posts go to `backend/output/posts/*.md` until you set `PUBLISH_MODE=live`.

### Choosing news sources

Under the topic box you can tick news outlets (**CNN, BBC News, Sky News, The Guardian, Al Jazeera**) and AI companies' own blogs (**Google, NVIDIA, Claude (Anthropic), OpenAI, Meta AI**), and add any other website in the box below them (type an address such as `techcrunch.com`, then press Enter or **Add**). Every search then looks on those sites first, and only uses the rest of the web when they have too little on a question. Leave everything unticked to search the whole web. The run page shows which sources were searched first.

To change the five checkboxes, edit `PRESET_SOURCES` in `backend/src/ai_pulse/sources.py`.

### Two ways to publish

When the drafts are ready, the review screen offers two options:

- **Post everywhere at once**: one click sends the post to every connected platform. Platforms that can't be posted yet (not connected, Instagram without an image, text too long) are left out, and the screen says why.
- **Post to each platform separately**: every card gets its own Post button. After each post you come back to the review screen, and your edits are kept. Press **Finish** when you're done.

In live mode, only platforms whose keys are in `.env` can be posted to. The Setup page shows which ones are connected.

> If Groq says a model doesn't exist, it has been retired: pick a current one at https://console.groq.com/docs/models and set the `*_MODEL` variables in `.env`.

### Staying inside the free limits

Free tiers cap tokens (Groq: 200,000 a day per model) or requests (Gemini) per model. Settings in `backend/.env`:

| Setting | Default | What it saves |
|---|---|---|
| `RESEARCH_MODE` | `fast` | Code runs one search and reads the top 2 pages; one LLM call extracts the facts (measured: about 2,300 tokens per question). `agent` lets a ReAct agent decide, which resends the whole conversation every step. |
| `MAX_QUESTIONS` | `3` | Each question costs a researcher plus fact-checks. |
| `REASONING_EFFORT` | `low` | gpt-oss "thinks" before answering, and thinking tokens count toward the limit. |
| `FACT_CHECK_SOURCE_CHARS` | `2500` | The fact-checker reads only the passages that mention the claim's names and numbers. |
| `FACT_CHECK_MAX_RETRIES` | `1` | Each retry re-runs researchers and checks. |

**Using Gemini as well.** Each model has its own allowance, so moving some agents to Google Gemini spreads a run over two. Get a free key at https://aistudio.google.com/apikey, set `GEMINI_API_KEY` in `.env`, and point agents at a Gemini model, for example:

```
PLANNER_MODEL=google_genai:gemini-3.5-flash-lite
COMPILER_MODEL=google_genai:gemini-3.5-flash-lite
SOCIAL_MODEL=google_genai:gemini-3.5-flash-lite
```

These three agents make one call each per run, which suits Gemini's low free *request* limits; the researchers and fact-checker make many small calls, which suits Groq. Check the model names and your limits in Google AI Studio, as Google changes them often.

## 3. LangSmith: what to look at

- **Tracing**: every run is one trace named `ai-pulse: <topic>`. Open it to see the parallel researcher runs side by side, each tool call (search, fetch), the fact-checker batch, tokens, latency and cost. The `thread_id` in the metadata matches the run ID in the UI.
- **Evals**: score the Fact-checker on 20 labelled claims:
  ```powershell
  uv run python evals/run_evals.py --local   # quick accuracy in the terminal
  uv run python evals/run_evals.py           # creates a LangSmith dataset + experiment
  ```
  Change `FACT_CHECKER_MODEL`, run again, and compare the experiments in LangSmith. The `no_false_verified` score is the one that matters most: a claim marked "verified" when it isn't would get published.

## 4. Connecting LinkedIn

1. Create an app at https://www.linkedin.com/developers/apps (it needs a LinkedIn Page; you can create an empty one).
2. Under **Products**, add **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect**.
3. Under **Auth**, add `http://localhost:8000/api/linkedin/callback` to **Authorized redirect URLs for your app**, and copy the **Client ID** and **Primary Client Secret**.
4. In `backend/.env`, set `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET` and `PUBLISH_MODE=live`. Then restart the backend (without `--env-file .env.demo`).
5. Open the **Setup** page in the app and press **Connect LinkedIn**. Sign in on LinkedIn and press **Allow**. You come back to the Setup page, which shows "Connected as <your name>".

That's it: on the review screen, **Post to LinkedIn** (or **Post everywhere at once**) now posts straight to your profile and links to the post.

The connection is saved in `backend/data/linkedin.json`, which git ignores. Treat it like `.env` and never share it. LinkedIn tokens last about 60 days. The Setup page shows how many days are left; press **Reconnect** when they run out. You can still paste a token as `LINKEDIN_ACCESS_TOKEN` instead, but a connection made with the button takes priority.

## 5. Connecting Instagram

1. Switch your Instagram account to **Business** or **Creator** and link it to a Facebook Page.
2. Create a Meta app at https://developers.facebook.com, add the **Instagram Graph API**, and get a long-lived token with `instagram_basic` and `instagram_content_publish`.
3. Set `INSTAGRAM_USER_ID` (your IG business account ID) and `INSTAGRAM_ACCESS_TOKEN`.
4. Instagram posts need an **image at a public https URL**. Paste one in the review screen; the writer suggests an image prompt you can use with any image generator.

## 6. Connecting Facebook

Facebook lets apps post to **Pages** only, not to personal profiles.

1. You need a Facebook Page that you manage. You can use the one linked to your Instagram account.
2. In your Meta app at https://developers.facebook.com, add the **Pages API** use case and request `pages_manage_posts` and `pages_read_engagement`.
3. In the Graph API Explorer, get a user token with those scopes, then call `GET /me/accounts`. It lists your Pages with their `id` and a Page `access_token`. For a token that doesn't expire after an hour, exchange the user token for a long-lived one first.
4. Set `FACEBOOK_PAGE_ID` and `FACEBOOK_PAGE_ACCESS_TOKEN`, then restart the backend.

If you add an image link on the review screen, the Facebook post becomes a photo post. Without one, it's a text post.

## 7. Contra

Contra has no public API for creating posts (its public API is read-only), so the app can't post there by itself. The writer still drafts a Contra post. In live mode, **Copy & open Contra** copies the text and opens contra.com in a new tab, so you can paste it into a new post. In the one-click option, Contra is included the same way.

## 8. Tests

```powershell
cd backend
uv run pytest
```
```powershell
cd frontend
npm run build
```
The 61 backend tests run offline: the LLM agents are stubbed, and everything else (routing, reducers, retry loop, interrupt/resume, checkpoint reload, publisher safety, API) is the real code.

## 9. Where to learn what (read in this order)

1. `backend/src/ai_pulse/state.py`: shared state, schemas and reducers
2. `agents/planner.py`: structured output
3. `agents/researcher.py`: a tool-calling agent with `create_agent`
4. `graph.py`: `Send` fan-out, conditional edges, the retry loop, checkpointer
5. `agents/fact_checker.py`: batch LLM calls, verification logic
6. `agents/approval.py`: `interrupt()` and resuming with `Command(resume=...)`
7. `runs.py` + `api.py`: streaming (`stream_mode=["updates", "custom"]`) to the UI over SSE
8. `evals/`: LangSmith datasets and evaluators

## Ideas to extend it

- A second fact-check opinion from a different model, publishing only when both agree
- A scheduler that runs every Monday and leaves drafts waiting for you
- Image generation for Instagram, uploaded to Cloudinary (as in Rozi)
- A `langgraph-supervisor` version, to compare an LLM supervisor with the fixed graph
- Docker Compose for one-command start-up
