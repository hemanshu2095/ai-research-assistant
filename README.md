# AI-Powered Research Assistant

Give it a topic. A team of AI agents plans the work, searches the web, checks every claim against its
source, writes a report and reviews it before you see it. Each statement in the report carries a number
that opens the exact quote behind it.

**Stack:** Python, LangGraph, LangChain, OpenAI API, Tavily Search API, FastAPI, React, PostgreSQL

## The agents

| Agent | What it does | Code in `backend/app/` |
|---|---|---|
| Planner | Splits the topic into questions that can be researched at the same time | `agents/planner.py` |
| Research Agent | Calls `web_search` and `read_page`, one agent per question, in parallel | `agents/research.py` |
| Analysis Agent | Merges the findings into claims, and spots conflicts and gaps | `agents/analysis.py` |
| Fact Checker Agent | Looks for each quote in the saved page, then judges whether it supports the claim | `agents/fact_checker.py` |
| Writer Agent | Writes the report from checked claims only | `agents/writer.py` |
| Reviewer Agent | Scores the report and approves it or sends it back | `agents/reviewer.py` |

```mermaid
flowchart LR
    T([Topic]) --> M[Recall memory] --> P[Planner]
    P --> R1[Research 1] & R2[Research 2] & R3[Research n]
    R1 & R2 & R3 --> A[Analysis] --> F[Fact Checker]
    F -- gaps or failed key claims --> R1
    F -- claims that hold up --> W[Writer] --> V[Reviewer]
    V -- must fix --> W
    V -- approved --> S[Save report and memory] --> O([Report])
```

## Run it with Docker

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

1. Copy the settings file: `cp .env.example .env` (Windows: `copy .env.example .env`)
2. Open `.env`. To look around first, with no keys and no cost, set `DEMO_MODE=true`. For real research,
   fill in `OPENAI_API_KEY`.
3. Start everything: `docker compose up --build`
4. Open http://localhost:8000

Demo mode runs the real pipeline on built-in sample pages with a scripted model, always on one topic.
Its script makes three mistakes on purpose, so you can watch the fact checker and the reviewer catch them.

### Keys

- **OpenAI:** create one at https://platform.openai.com/api-keys. The API is paid, and each run's token
  count is shown under **Progress**.
- **Tavily:** optional at first. Without a key, Tavily's keyless access is used, which is rate limited. A
  free key from https://app.tavily.com raises the limit.
- **Another provider:** any service with an OpenAI-compatible API works through `OPENAI_BASE_URL`.
  `.env.example` shows the settings for Google Gemini.

After changing `.env`, run `docker compose up -d` again.

## Run it for development

You need Python 3.11 or newer, Node.js 22 or newer, and Docker for the database.

```bash
docker compose up -d db

# Terminal 1: the API on port 8000
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m app

# Terminal 2: the page on port 5173
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The API's own documentation is at http://localhost:8000/docs.

### Tests

```bash
docker compose exec db createdb -U research research_test    # once
cd backend
pytest
```

The tests use a real PostgreSQL database and need no keys. One set runs the app with the real OpenAI and
Tavily clients against local stand-ins for both services.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `OPENAI_MODEL` | `gpt-6-luna` | Low-cost model for the Planner, Research and Analysis agents |
| `OPENAI_SMART_MODEL` | `gpt-6.1-terra` | Stronger model for the Fact Checker, Writer and Reviewer |
| `DEMO_MODE` | `false` | Run on sample data without keys |
| `MAX_PARALLEL_RUNS` | `2` | Further runs wait their turn |

How far a run goes is set in `backend/app/config.py`:

| Depth | Questions | Research rounds | Searches and pages per question | Revisions |
|---|---|---|---|---|
| Quick | 3 | 1 | 1 and 1 | 1 |
| Standard | 4 | 2 | 2 and 2 | 1 |
| Deep | 6 | 3 | 3 and 3 | 2 |

## Where things are

```
backend/app/
  graph.py          the LangGraph workflow: nodes, edges, loops
  state.py          the state the agents share
  agents/           one file per agent
  tools.py          the tools the Research Agent can call, with their limits
  search.py         the Tavily client
  llm.py            the models, and validated structured output
  report.py         citation checks and numbered notes
  errors.py         what to retry, what to stop on, and what to tell the user
  runner.py         background runs, resume, live events
  db.py, schema.sql PostgreSQL
  main.py           the FastAPI endpoints
  demo.py           demo mode
frontend/src/       the React app
docs/               interview notes
```

## Limits

- "Supported" means the source says it. It does not mean the source is right.
- Pages behind a login or paywall cannot be read.
- There is no login, so the ports are open to your own computer only. Add sign-in before you host it.
