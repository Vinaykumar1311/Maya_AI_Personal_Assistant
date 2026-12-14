# Maya Source Audit (Phase 1)

Date: 14 December 2026
Original project: `D:\AI-Projects\Maya-AI-OS` (read-only, not modified)
New project: `D:\AI-Projects\Maya-AI-Personal-Assistant`

This report records what the original Maya AI OS **really contains**, what can be
reused, what must be left behind, and the architecture proposed for the new
resume-focused project.

Every claim below comes from reading the source code, running the original test
suite, or a live API call made during this audit. Nothing is inferred from the
project's planning documents.

---

## 1. Method

| Check | How it was done |
|---|---|
| Structure | Directory and file listing of `Maya-AI-OS` |
| Code reading | `config.py`, `server.py`, `main.py`, `agents/*`, `ai/*`, `tools/*`, `api/*`, `tests/*` |
| Framework use | Text search for `langchain`, `langgraph`, `chromadb`, `mcp`, `crewai`, `pypdf`, `embedding` in all `*.py` files |
| Test status | `python -m pytest tests` with a JUnit report (Python 3.14.6) |
| Dependencies | `requirements.txt`, `pip list`, `pip install --dry-run` |
| Credentials | Live HTTP calls to Gemini, OpenWeatherMap, Tavily and Groq using the keys already in the original `.env`. Key values were never printed. |
| Separate repos | Public GitHub pages of `Doc-AI-Agent` and `AI_INTERVIEW_ASSISTANT` |

---

## 2. Original architecture

Maya AI OS is a **local-first, single-user Windows assistant**. It is one FastAPI
process that serves a static frontend and calls an LLM provider over plain HTTP.

```
Browser (vanilla HTML/CSS/JS)
        |
        v
FastAPI app (server.py)  -- middleware: loopback auth, rate limit
        |
        +-- api/            chat, conversations, system, memory, notes,
        |                   files, automation, integrations, voice
        |
        +-- agents/
        |     router.py     intent regexes + model tool loop (1620 lines)
        |     supervisor.py keyword -> specialist label (no execution)
        |     base.py       runtime construction, message prep
        |
        +-- ai/
        |     llm.py        httpx transport: Ollama, OpenAI-compatible, Gemini REST
        |     providers.py  catalog of 6 providers with capabilities
        |     provider_chain.py, runtime_manager.py, model_manager.py
        |     model_routing.py (keyword task types), prompt_registry.py
        |     context_budget.py (message trimming), usage.py, speech_text.py
        |
        +-- tools/
        |     agent_tools.py    JSON tool schemas (13 tools)
        |     native_runtime.py tool gateway (1186 lines): calculator, weather,
        |                       web search, notes, memory, files, app launch
        |
        +-- privacy/firewall.py, security/* (egress, desktop policy, approvals)
        +-- integrations/ (Google OAuth, Gmail read, Calendar read/prepare)
        +-- automation/ (engine + review-only scheduler)
        +-- storage/ (8 SQLite databases)
        +-- frontend/ (index.html 582 lines, app.js 2732 lines, style.css 616 lines)
        +-- packaging/ (PyInstaller entry, icon, release bundle)
```

Key facts:

* **Size on disk: 327 MB** — `dist/` 162 MB, `data/` 102 MB, `build/` 51 MB.
  Only a small part is source code.
* **Language and runtime**: Python 3.14.6 (the machine default). `requirements.txt`
  lists only `fastapi`, `uvicorn`, `httpx`, `pydantic`, `pytest`,
  `python-multipart`, `openai-whisper`, `imageio-ffmpeg`.
* **Frontend**: plain HTML, CSS and JavaScript. There is no `package.json`, no
  React, no TypeScript and no build step.
* **LLM access**: direct `httpx` calls. Ollama native API, OpenAI-compatible
  endpoints (Groq, Mistral, LM Studio, llama.cpp), and Gemini REST
  (`generateContent`, `streamGenerateContent?alt=sse`).
* **State**: eight SQLite files (auth, checkpoints, learning, notes, automation,
  approvals, execution history, memory). Conversations are rows in checkpoints.
* **Tests**: 462 collected, 461 pass, 1 fail, 0 skipped, 89.5 s.

### Test result (executed during this audit)

```
462 tests: 461 passed, 1 failed, 0 skipped (89.54 s)
FAILED tests/test_calendar_event_creation.py::test_router_intent_prepares_and_mentions_card
```

The failure is in the calendar preparation flow for the phrase
"Schedule a project review next Monday at 2 PM": `_calendar_creation_reply`
returned `ok: False`. Calendar is out of scope for the new project, so this does
not block anything. The original project was not modified.

The README says "100 tests". The real number is 462. Documentation drift exists
in the original project; the new project will not repeat claims that are not
measured.

---

## 3. Agent implementation status

The word "agent" in the original project means "a mode of one router", not an
independent specialist. This matters for the resume story, so it is stated
plainly.

| Capability (your journey) | Present in original? | Evidence |
|---|---|---|
| LLM chat with system prompt | **Yes** | `agents/router.py`, `ai/prompt_registry.py`, `ai/llm.py` |
| Provider selection and fallback chain | **Yes** | `ai/providers.py`, `ai/provider_chain.py`, `ai/runtime_manager.py` |
| Streaming replies | **Yes** | `_gemini_stream`, `_openai_stream`, `/chat/stream` |
| Real tool calling (function calling) | **Partly** | `agents/router.py` `_run_tool_loop` (max 3 rounds); works for Ollama and OpenAI-compatible providers only |
| Weather assistant | **Yes** | `tools/native_runtime.py::get_weather` (OpenWeatherMap, metric units) |
| Web search | **Yes** | `tools/native_runtime.py::web_search` (Tavily) |
| Supervisor / "specialists" | **Label only** | `agents/supervisor.py` maps a keyword task type to a string name. No specialist agent is executed. |
| Study Assistant | **No** | No implementation found |
| Skill Map Agent | **No** | No implementation found |
| Job Agent | **No** | No implementation found; `RAPIDAPI_KEY` is read in `config.py:159` and never used |
| Document AI / RAG | **No** | No PDF, embedding, or vector-store code in the repository |
| Interview Assistant | **No** | No implementation found (separate GitHub repo only) |
| MCP integration | **No** | No `mcp` import anywhere in `*.py` |
| CrewAI multi-agent game workflow | **No** | No `crewai` import; package cannot install on Python 3.14 (see risks) |
| LangChain / LangGraph | **No in runtime code** | Packages are installed on the machine, but no module imports them. Only the blueprint documents describe them. |
| Chroma / vector database | **No** | `chromadb` is installed on the machine but unused here |
| Memory / notes | **Yes** | SQLite tables, `LIKE` search only — no embeddings |
| Google Gmail / Calendar | **Yes, read-only** | `integrations/google_auth.py`, `integrations/calendar_events.py`, needs `credentials.json` + `token.json` |
| Desktop automation, approvals | **Yes** | `security/*`, `tools/native_runtime.py`, approval tokens |
| Voice input (Whisper, browser speech) | **Yes** | `api/voice_routes.py`, `frontend/voice.js`, `openai-whisper` |
| Packaged Windows app | **Partially** | `packaging/*` and a local `dist/` build exist |

### Important documentation discrepancy

`docs/MAYA_AI_OS_COMPLETE_ENGINEERING_BLUEPRINT/01_PROJECT_OVERVIEW.md`
(lines 156–157) states the LLM framework is `langchain-core` with
`init_chat_model()`, and the agent framework is `langgraph` with `SqliteSaver`.
The runtime code does not use either. It calls provider HTTP APIs directly.

The new project must not repeat this kind of claim. The README will describe only
what the code does.

---

## 4. Reusable components

These are small, proven pieces worth taking (rewritten, not bulk-copied) into the
new project.

| Source | What it gives | Reuse plan |
|---|---|---|
| `ai/llm.py` (564 lines) | Real provider error model (`auth`, `rate_limit`, `billing`, `timeout`, `outage`), Gemini REST request shape, SSE parsing, token estimation | Keep the error taxonomy and Gemini request/response handling. **Add function calling**, which the original Gemini path does not have. |
| `ai/providers.py` | Catalog idea: provider, model, capabilities (tool calling, streaming), context window | Simplify to Gemini (primary) plus optional Groq or Ollama fallback |
| `ai/provider_chain.py` | Ordered fallback list when a provider fails | Simplify to a short, explicit fallback chain |
| `ai/context_budget.py` | Trims old messages to fit the context window | Reuse the idea in the new chat service |
| `ai/prompt_registry.py` | Prompt style rules (short sentences, no filler, no invented tool results) | Adapt for Maya's new system prompts |
| `tools/native_runtime.py::get_weather` (lines 256–299) | OpenWeatherMap request, HTTP error mapping, metric parsing | Move into `integrations/weather.py` without the egress-policy wrapper |
| `tools/native_runtime.py` calculator (AST whitelist) | Safe arithmetic without `eval` | Optional small utility |
| `tests/conftest.py` | Isolated data dir + deterministic `fake_model` fixture | Reuse the fixture pattern for mocked tests |
| `frontend/style.css` | Visual language, spacing, dark surface look | Extract colour and type tokens only; the UI is rebuilt in React |

Verified working credentials (live calls during this audit):

| Service | Result |
|---|---|
| Gemini `gemini-3.5-flash-lite` | HTTP 200 |
| OpenWeatherMap (`q=Bengaluru`) | HTTP 200, valid weather payload |
| Tavily search | HTTP 200, 1 result |
| Groq models endpoint | HTTP 200 |

Not tested: Mistral, Google OAuth (files exist in the original; they will **not**
be copied).

---

## 5. Components to exclude

Left behind deliberately. They add area, not interview value, and some carry
private data.

| Area | Files | Why excluded |
|---|---|---|
| Privacy firewall | `privacy/firewall.py` | Out of scope; the user asked to avoid this infrastructure |
| Egress policy, desktop policy, approvals, rate limit | `security/*` | Desktop-control system, unrelated to the GenAI story |
| Authentication middleware, instance lease | `auth/*`, `storage/instance_lease.py` | Single local user; no auth needed |
| Google OAuth, Gmail, Calendar | `integrations/*`, `api/integrations_routes.py` | Needs personal `credentials.json` and `token.json`; personal data |
| Automation engine and scheduler | `automation/*` | Unrelated to GenAI learning journey |
| Memory, notes, files browser | `storage/memory_store.py`, `storage/notes_store.py`, `api/files_routes.py`, `api/memory_routes.py` | Extra databases and tools; no interview signal |
| Voice input, Whisper, speech text | `api/voice_routes.py`, `ai/speech_text.py`, `frontend/voice.js`, `frontend/speech.js` | Heavy dependency (Whisper) for little gain |
| Eight SQLite databases | `storage/*` | New project uses **one** SQLite file, only for chat history and document metadata |
| Packaging and builds | `packaging/*`, `dist/`, `build/` | 213 MB of generated output; Electron and packaging are not justified |
| Test evidence and reports | `qa_evidence/`, `docs/*.json`, 15 root `*.md` reports | Old reports, screenshots and benchmark files |
| Backups | `docs/backups/`, `docs/tmp-*` | Duplicated code snapshots |
| Secrets and personal data | `.env`, `credentials.json`, `token.json`, `data/`, `workspace/` | **Must never be copied** |

---

## 6. Dependency analysis

### Installed on this machine (Python 3.14)

Present and usable: `fastapi 0.121.2`, `uvicorn 0.38.0`, `pydantic 2.13.4`,
`httpx 0.28.1`, `langchain 1.3.13`, `langgraph 1.2.9`, `chromadb 1.5.9`,
`langchain-chroma 1.1.0`, `langchain-google-genai 4.2.7`,
`langchain-huggingface 1.2.2`, `sentence-transformers 5.6.0`, `torch 2.13.0`,
`pypdf 6.14.2`, `google-genai 2.11.0`.

Absent: `crewai`, `mcp`.

### Install checks made during this audit

| Package | Python 3.14 (default) | Python 3.12 |
|---|---|---|
| `crewai` | **Fails** — "Encountered error while generating package metadata: numpy" | **Resolves** — `crewai 1.15.52` with a full dependency set |
| `mcp` | Resolves — `mcp 2.3.0` | Not tested (CrewAI already brings `mcp 1.30.0`) |

Python 3.12 is installed at
`C:\Users\kodli\AppData\Local\Programs\Python\Python312\python.exe`.
Node.js 24.18.0 and npm 11.16.0 are available, so a Vite + React + TypeScript
frontend can be built.

**Decision:** the new project uses its own **Python 3.12 virtual environment**.
This keeps CrewAI and the rest of the stack installable, and it isolates the new
project from the original one.

### Version note

The original pins no versions. The new project pins versions in
`requirements.txt` so that a reviewer installs a working set.

---

## 7. Security considerations

Findings in the original project (no change made, read-only):

1. `.env` exists and contains **live keys**: `GEMINI_API_KEY`, `GROQ_API_KEY`,
   `MISTRAL_API_KEY`, `TAVILY_API_KEY`, `WEATHER_API_KEY`, `RAPIDAPI_KEY`.
2. `credentials.json` and `token.json` exist (Google OAuth client and refresh
   token).
3. `data/` (102 MB) holds SQLite databases with conversation history, notes and
   memory.
4. `dist/MayaAIOS` contains a bundled build of the same application.
5. The original `.gitignore` covers `.env`, `credentials.json`, `token.json`,
   `data/`, `workspace/`, `dist/`, `build/` and caches. That is correct.

Rules for the new project:

* Never copy `.env`, `credentials.json`, `token.json`, `data/`, `workspace/`,
  `dist/` or `build/`.
* `.gitignore` first, before the first commit: `.env`, `*.db`, `*.sqlite3`,
  `data/`, `uploads/`, `chroma/`, `node_modules/`, `dist/`, `build/`,
  `.venv/`, `__pycache__/`, `.pytest_cache/`, model caches.
* Keys come from `.env` only. The app never logs a key. Error messages must not
  echo provider text that could contain key fragments (the original already
  follows this rule in `ai/llm.py::_http_error`).
* The audit itself never printed a key value.
* Settings must be able to run without any key: the app reports "not
  configured" instead of failing at import time.

---

## 8. Proposed simplified architecture

One FastAPI process. One LLM engine. Six specialists. One orchestrator. One
frontend. One SQLite file.

```
                        React + TypeScript + Tailwind (Vite)
                                        |
                                        | REST + SSE
                                        v
                        +-------------------------------+
                        |   FastAPI  backend/app/api    |
                        +---------------+---------------+
                                        |
                                        v
                        +-------------------------------+
                        |    Maya Orchestrator          |
                        |  route -> agent -> response   |
                        |  (LLM intent + rule fallback) |
                        +---+----+----+----+----+----+--+
                            |    |    |    |    |    |
          +-----------------+    |    |    |    |    +-----------------+
          v                      v    v    v    v                      v
   +-------------+  +----------+ +----+ +----+ +----------+  +----------------+
   | Study       |  | Skill    | |Job | |Wea-| | Document |  | Interview      |
   | Assistant   |  | Map      | |    | |ther| | AI (RAG) |  | Assistant      |
   +-------------+  +----------+ +----+ +----+ +----+-----+  +----------------+
                                                   |
                                    pypdf -> splitter -> HF embeddings
                                                   -> Chroma -> Gemini answer

   Side systems:
     MCP client  ---- stdio ---- MCP servers (configured, discoverable tools)
     CrewAI flow ---- Game Designer -> Game Developer -> QA Engineer

   Cross-cutting:
     core/llm.py     provider abstraction (Gemini primary, fallback optional)
     core/config.py  pydantic-settings, .env only, no secrets in logs
     storage/        one SQLite: conversations, messages, documents
```

Design rules:

1. **The orchestrator is small.** It classifies intent with one LLM call that
   returns a JSON object (`agent`, `confidence`, `reason`). A deterministic
   keyword rule takes over if the model fails or returns low confidence. This
   keeps routing testable and cheap.
2. **Every agent has the same interface.** `Agent.handle(request) -> AgentResult`
   with `answer`, `sources`, `metadata`, `error`. The orchestrator never imports
   agent internals.
3. **Agents do not create their own LLM clients.** They receive the shared
   engine. This makes mocking in tests simple.
4. **No hidden work.** If an agent cannot answer (no key, no document, no jobs
   API), it says so. No pre-scripted "demo mode" answers. The separate Doc AI
   repo uses a demo mode; Maya will not.
5. **CrewAI is optional.** The game workflow runs only when `crewai` is
   installed. Otherwise the endpoint returns a clear 503 message. The rest of
   Maya works without it.
6. **Generated game code is never executed.** The Developer agent writes files to
   `workspace/game_build/`; the QA agent reviews the code as text. Executing
   model-generated Python automatically is unsafe and would be an unverified
   claim of "it runs".

### Proposed technology decisions

| Need | Choice | Reason |
|---|---|---|
| Runtime | Python 3.12 venv | CrewAI installs; project is isolated from the original |
| API | FastAPI + Pydantic v2 | Already used in both source projects |
| LLM | Gemini via `google-genai` SDK (function calling supported) | Your main provider, verified working. `langchain-google-genai` still available for RAG chains. |
| Framework | LangChain for RAG chain + document splitter; LangGraph for the orchestrator graph | Demonstrates both, with small scope |
| Embeddings | Hugging Face `sentence-transformers` (`all-MiniLM-L6-v2`) via `langchain-huggingface` | Same as your Doc AI project |
| Vector store | Chroma (persistent, `data/chroma`) | Same as your Doc AI project |
| PDF | `pypdf` | Already used in your interview project; no OCR claim |
| Multi-agent | CrewAI | Requested; specialist roles fit the game workflow |
| MCP | Official `mcp` Python SDK, stdio transport | Lightweight, no network service needed |
| State | One SQLite file via `sqlite3` | Avoids an ORM and extra databases |
| Frontend | React 19 + TypeScript + Tailwind + Vite | Your requested stack; Node 24 is present |
| Desktop | None | Electron is not justified |

LangGraph scope: a two-node graph (`route` → `run_agent`). It gives a clear,
inspectable orchestration point. If it adds friction during the build, the same
behaviour stays available as a plain function, and the docs will say which one
runs.

---

## 9. Source-to-component mapping

| New component | Origin | Action |
|---|---|---|
| `backend/app/core/llm.py` | `ai/llm.py`, `ai/providers.py` | Rewrite: Gemini primary with function calling, optional Groq/Ollama, same error taxonomy |
| `backend/app/core/config.py` | `config.py` | Rewrite with `pydantic-settings`, fewer variables |
| `backend/app/core/prompts.py` | `ai/prompt_registry.py` | Rewrite for six specialists |
| `backend/app/agents/base.py` | `agents/base.py` (interface idea only) | New: `AgentResult` and shared engine access |
| `backend/app/agents/weather.py` | `tools/native_runtime.py::get_weather` | Port 40 lines, drop egress policy |
| `backend/app/agents/study.py` | — | New |
| `backend/app/agents/skill_map.py` | — | New |
| `backend/app/agents/job.py` | — | New (see jobs-data risk) |
| `backend/app/agents/document.py` | Doc AI Agent repo (separate project) | Re-implement inside Maya's architecture; link the repo in docs |
| `backend/app/agents/interview.py` | AI Interview Assistant repo (separate project) | Re-implement without Flask; link the repo in docs |
| `backend/app/orchestrator/` | `agents/router.py` intent rules, `agents/supervisor.py` idea | Rewrite small: LLM JSON router + rule fallback |
| `backend/app/mcp/client.py` | — | New |
| `backend/app/workflows/game_dev.py` | — | New (CrewAI) |
| `backend/app/rag/*` | Doc AI Agent repo | New files in Maya's layout |
| `backend/app/storage/` | `storage/conversation_store.py` (idea) | Simplify to one SQLite file |
| `backend/app/api/*` | `api/conversation_routes.py` (shape) | Rewrite smaller route set |
| `frontend/` | `frontend/style.css` tokens | New React app |
| `tests/` | `tests/conftest.py` fixture pattern | New tests, mocked by default, live tests marked |

---

## 10. Implementation roadmap (after approval)

| Step | Deliverable | Check |
|---|---|---|
| 0 | Scaffold, Python 3.12 venv, `requirements.txt`, `.env.example`, `.gitignore`, config | `python -c "import app"`; `/health` returns 200 |
| 1 | LLM engine: Gemini chat, streaming, function calling, provider fallback, error mapping | Live Gemini call + mocked unit tests |
| 2 | Weather agent + agent base + orchestrator (LLM route + rule fallback) | Live weather call; routing tests on the example sentences |
| 3 | Study, Skill Map, Job, Interview agents | Mocked tests; one live smoke call per agent |
| 4 | Document agent: upload → pypdf → split → embed → Chroma → answer with page sources | Upload a real PDF and ask a question |
| 5 | MCP client + one local demo server (stdio) + tool discovery in the UI | Connect, list tools, invoke one tool |
| 6 | CrewAI workflow: Designer → Developer → QA, files written to workspace | Run once with Gemini; show the files |
| 7 | React + TS + Tailwind UI: chat, agent badge, agent picker, upload, weather card, settings | Build passes; dev server runs |
| 8 | Tests (mocked + `live` marker), docs, secret scan, first commit | Full mocked suite green; report honest counts |

Each step ends with a working state. No placeholder modules.

---

## 11. Risks and missing dependencies

1. **CrewAI does not install on Python 3.14** (verified). Mitigation: Python 3.12
   venv. If CrewAI still causes trouble, the workflow stays optional and the
   docs say so.
2. **Gemini function calling is missing in the original code** (`ai/llm.py`
   `supports_tools()` excludes `google_genai`). The new engine must implement it
   and prove it with a live call. This is new work, not a port.
3. **Job Agent has no data source.** `RAPIDAPI_KEY` exists in the original `.env`
   but no code uses it, and no job API is proven. Options: (a) the Job Agent
   produces search strategy, role fit and skill gaps with no live listings; or
   (b) you provide a jobs API key (for example Adzuna) and the agent fetches real
   listings. Option (a) is honest and needs no key; **this needs your decision.**
4. **Skill Map Agent has no external data.** It is a well-prompted LLM agent.
   It will be documented as such, not as a data-driven system.
5. **Hugging Face embeddings need a model download** (~90 MB) and `torch` on
   Python 3.12, plus internet on first run. Mitigation: document it; show a
   clear message if the download fails. Gemini embeddings stay a fallback.
6. **MCP servers are external processes.** A third-party server can be absent.
   Mitigation: ship one local stdio demo server, and show connection state in the
   UI instead of failing silently.
7. **Frontend size.** Chat, upload, weather, settings, agent picker, MCP panel and
   workflow view is a lot of UI. Scope is fixed at those screens; no extra pages.
8. **Two separate GitHub repos cannot be imported.** Their code is not in this
   workspace. The Document and Interview agents will be re-implemented in Maya's
   architecture, and the README will link the original repos and state clearly
   which parts are integrated where.
9. **The blueprint documents overstate the original stack** (LangChain/LangGraph
   named but unused). The new docs will describe the new code only.
10. **Windows path handling.** Keep paths via `pathlib`; no hard-coded drive
    letters in source.

---

## 12. What this audit deliberately did not do

* No file in `Maya-AI-OS` was created, changed, moved or deleted.
* No secret value was printed or copied.
* No agent was marked "implemented" without a located implementation.
* No benchmark or performance figure is quoted, because none was measured here.

---

## Approval and decisions (Phase 2 started)

The report above was approved. Three decisions were taken at the gate:

1. **Job Agent data:** use Tavily web search. The agent reports only real results
   with real links, and says so when a search returns nothing. No salary or
   listing data is generated.
2. **MCP demo server:** a small local stdio server (`maya-tools`) is the built-in
   example. It exposes current time, a safe calculator and word statistics.
3. **Build order:** scaffold, LLM engine, weather agent and orchestrator first,
   then the remaining agents, RAG, MCP, CrewAI and the frontend.

### What was built, and how it differs from this proposal

| Proposal | Final implementation |
|---|---|
| Gemini primary with optional fallback | Gemini via `google-genai` with an optional Groq fallback. Function calling and JSON mode are implemented in `core/llm.py`. |
| Python 3.12 venv | Yes. CrewAI 1.15.x installs there; it does not install on Python 3.14. |
| LangGraph for the orchestrator | Two nodes (`route` → `run_agent`), as proposed. |
| Six specialists | Six specialists plus a `general` conversation agent, used as the fallback route. |
| CrewAI writes files, never executes code | Implemented as proposed. |
| Hugging Face embeddings + Chroma | Implemented, with an injectable embedder so tests run offline. |
| React + TypeScript + Tailwind | React 19, TypeScript, Tailwind 4, Vite. |

### Verification at the end of Phase 2

- Offline suite: 90 tests, 84 passed, 6 skipped (the live tests), 0 failed.
- Live suite (`MAYA_LIVE=1`): 6 tests, 6 passed against Gemini, OpenWeatherMap and
  Tavily.
- Live manual runs: study, weather, job search, skill map, interview (two turns),
  document question with page citation, MCP tool discovery and function calling,
  and the CrewAI three-role workflow.
- Frontend: TypeScript build passes and the dev server serves the UI.

Limits that remain true: no streaming answers, no OCR, no executed game code, and
no labelled routing evaluation set.
