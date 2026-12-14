# Maya — Personal AI Assistant

Maya is a multi-agent Generative AI assistant. It reads a request, selects one
specialist agent, runs the work and returns a cited answer. Six specialists, one
orchestrator, real tools: Gemini, LangChain, LangGraph, Chroma, MCP and CrewAI.

![Maya chat with the Weather Assistant](docs/screenshot-chat.png)

---

## 1. Introduction

Maya is a resume-focused project that brings several Generative AI skills into one
application:

- an LLM engine with a provider abstraction and function calling;
- six specialised agents (study, skills, jobs, weather, documents, interviews);
- an orchestrator that routes each request to the right agent;
- retrieval-augmented question answering over PDF files;
- Model Context Protocol (MCP) tool discovery and invocation;
- a CrewAI multi-agent workflow with three roles.

The idea is simple: **one assistant, multiple specialised capabilities.**

This is a new, independent project. It is not a copy of my earlier assistant. The
earlier assistant was a large local-first Windows application; this project keeps
only the parts that show the Generative AI work.

---

## 2. Motivation

I learned Generative AI in small steps: a model call, then a real API, then single
agents, then frameworks, then retrieval, then multi-agent systems. Each step was a
separate small project. That made the learning clear but the result fragmented:
six applications, six ways to start them, no single place that showed how they
fit together.

Maya is the answer to that problem. It is the smallest application that still
demonstrates the whole path, with clean module boundaries and honest tests.

---

## 3. My Generative AI learning journey

| Stage | What I learned | Where it shows in Maya |
|---|---|---|
| 1. LLM fundamentals | Model calls, system prompts, prompt engineering | `backend/app/core/llm.py`, `prompts.py` |
| 2. Real-time API integration | Calling an external API and presenting the result | `backend/app/integrations/weather_api.py`, `search.py` |
| 3. Individual agents | One focused agent per task | `backend/app/agents/*` |
| 4. LangChain and LangGraph | Chains, tools, graph-based orchestration | RAG pipeline, `orchestrator/graph.py` |
| 5. MCP | Connecting external tools to a model | `backend/app/mcp_client/` |
| 6. CrewAI | Multi-agent collaboration with roles | `backend/app/workflows/game_dev.py` |
| 7. RAG and vector databases | PDF extraction, chunking, embeddings, retrieval | `backend/app/rag/` |
| 8. Maya | One assistant over all of it | orchestrator + React UI |

`docs/DEVELOPMENT_JOURNEY.md` explains each stage, including mistakes and design
changes.

### Work from my own learning projects

Two of the agents come from separate projects of mine. They were **not** part of
my earlier assistant. Their behaviour is re-implemented inside Maya's architecture;
the code is not copied.

| Separate project | Stack | Status in Maya |
|---|---|---|
| [Doc AI Agent](https://github.com/Vinaykumar1311/Doc-AI-Agent) | FastAPI, Gemini, LangChain, Chroma, Hugging Face embeddings, Tavily | Re-implemented as the Document AI Agent inside Maya |
| [AI Interview Assistant](https://github.com/Vinaykumar1311/AI_INTERVIEW_ASSISTANT) | Flask, LangChain, LangGraph, Gemini, PyPDF, browser speech | Re-implemented as the Interview Assistant (text only; no speech) |

---

## 4. Problem statement

A single LLM answers general questions well, but a personal assistant needs
specialised behaviour: a study explanation should be structured, a job search must
use live listings, a document question must cite a page, an interview must keep
state across turns.

Putting all of that in one prompt is fragile. Maya solves it with a routing step
and one agent per capability, and it refuses to invent data when a tool is
missing.

---

## 5. Features

- **One chat, seven routes.** The orchestrator uses deterministic rules for clear
  requests and a JSON-returning model call for the rest. Every answer shows which
  agent answered, the routing method and the confidence.
- **Study Assistant.** Structured explanation with key points, an example and a
  check question, at the level you ask for.
- **Skill Map Agent.** Structured JSON plan: core skills, gaps, phased roadmap and
  portfolio projects. It states plainly that it has no live market data.
- **Job Agent.** Real web search results with real links, then a summary and a
  skill-gap list. It says so when a search returns nothing.
- **Weather Assistant.** OpenWeatherMap data, a compact card, and a template
  fallback if the model is unavailable.
- **Document AI Agent.** PDF upload, text extraction, chunking with page numbers,
  Hugging Face embeddings, Chroma search, answers with page citations.
- **Interview Assistant.** A five-question mock interview with a score and
  feedback per answer; the session survives a page reload.
- **MCP tools.** A local MCP server is discovered and its tools are called through
  real Gemini function calling.
- **CrewAI workflow.** Designer → Developer → QA writes three files to the
  workspace. The generated code is saved, never executed.
- **Settings view.** Shows which integrations are configured, the active model and
  the embedding configuration, without exposing any key.
- **Honest failure.** Every unavailable integration returns a clear message that
  names the missing setting.

---

## 6. Architecture

```
             React 19 + TypeScript + Tailwind (Vite)
                              |
                              | REST (JSON)
                              v
                  +------------------------+
                  |  FastAPI  /api/*       |
                  +-----------+------------+
                              |
                              v
                  +------------------------+
                  |   Maya Orchestrator    |
                  |  LangGraph: route ->   |
                  |  run_agent -> result   |
                  +--+---+---+---+---+---+-+
                     |   |   |   |   |   |
    +----------------+   |   |   |   |   +-----------------+
    v                    v   v   v   v                     v
 Study   Skill Map    Job  Weather  Document          Interview
 agent     agent     agent  agent    agent              agent
                                    |  pypdf -> splitter
                                    |  -> HF embeddings -> Chroma
                                    v
                              cited answers

  Side systems
  ------------
  MCP client (stdio)  -->  maya-tools server (time, calculator, word stats)
  CrewAI workflow     -->  Designer -> Developer -> QA -> workspace files

  Core
  ----
  core/llm.py       Gemini (google-genai) + optional Groq fallback, JSON mode,
                    function calling, one error taxonomy
  core/config.py    pydantic-settings, .env only, no secrets in logs
  storage/db.py     one SQLite file: conversations, messages, documents, interviews
```

Routing rules (deterministic, tested) handle weather, documents, interviews, jobs,
roadmaps and explanations. When two rules match equally, or nothing matches, the
model classifies with JSON output. A manual choice in the UI always wins. An open
interview session keeps the conversation until the interview ends.

---

## 7. Technology stack

| Layer | Choice | Why |
|---|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, uvicorn | Small, typed, fast |
| LLM | Gemini via `google-genai`, optional Groq fallback | Verified working with function calling and JSON output |
| Orchestration | LangGraph (two nodes) | Visible, inspectable routing |
| RAG | pypdf, `langchain-text-splitters`, `langchain-huggingface`, Chroma | Same stack as my Doc AI project |
| Multi-agent | CrewAI | Three specialised roles in sequence |
| Tools | MCP Python SDK (stdio) | Tool discovery and invocation without a service |
| Storage | SQLite (`sqlite3`) | One file, no ORM |
| Frontend | React 19, TypeScript, Tailwind CSS 4, Vite | Requested stack, no UI framework overhead |
| Tests | pytest, pytest-asyncio, Vitest | 290 offline backend tests, 22 frontend tests, 6 opt-in live tests |

No Electron. No authentication. No second database.

---

## 8. Project structure

```
Maya-AI-Personal-Assistant/
├── backend/
│   ├── app/
│   │   ├── main.py                 FastAPI app
│   │   ├── deps.py                 service wiring
│   │   ├── core/                   config, llm engine, prompts, errors
│   │   ├── agents/                 base + 7 agents
│   │   ├── orchestrator/           router, LangGraph, chat service
│   │   ├── integrations/           OpenWeatherMap, Tavily
│   │   ├── rag/                    ingest, vector store
│   │   ├── mcp_client/             client + local demo server
│   │   ├── workflows/              CrewAI game workflow
│   │   ├── storage/                SQLite layer
│   │   └── api/                    routes and schemas
│   └── mcp_servers.json            MCP server configuration
├── frontend/                       React + TypeScript + Tailwind
├── tests/                          90 offline tests, 6 live tests
├── docs/
│   ├── SOURCE_AUDIT.md             Phase 1 audit of the earlier project
│   ├── ARCHITECTURE.md
│   ├── DEVELOPMENT_JOURNEY.md
│   ├── API_DOCUMENTATION.md
│   └── screenshot-chat.png
├── .env.example
├── .gitignore
├── requirements.txt
├── requirements-crewai.txt
└── README.md
```

---

## 9. Installation

```bash
git clone <this-repo>
cd Maya-AI-Personal-Assistant

# Python 3.12 is required: CrewAI does not install on 3.14.
py -3.12 -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
pip install -r requirements-crewai.txt   # optional: game workflow only

cd frontend
npm install
```

Manual prerequisites:

- **Python 3.12.** CrewAI does not install on Python 3.14 (verified during the
  build). Use `py -3.12 -m venv .venv` on Windows.
- **Node.js 18 or newer.** Node 24 was used here.
- **Internet once** for the first document upload: the embedding model
  (`sentence-transformers/all-MiniLM-L6-v2`, about 90 MB) is downloaded on first
  use.
- **API keys** for the features you want to use. The app starts without them.

---

## 10. Environment configuration

```bash
cp .env.example .env
```

| Variable | Needed for | Notes |
|---|---|---|
| `GEMINI_API_KEY` | every LLM agent | Primary provider |
| `GEMINI_MODEL` | optional | Defaults to `gemini-3.5-flash-lite` |
| `GROQ_API_KEY` | optional fallback | OpenAI-compatible |
| `WEATHER_API_KEY` | Weather Assistant | OpenWeatherMap |
| `TAVILY_API_KEY` | Job Agent | Tavily search |
| `GOOGLE_CREDENTIALS_FILE` | Gmail and Calendar | Path to the OAuth client JSON |
| `GOOGLE_REDIRECT_URI` | Gmail and Calendar | Must match the running backend |
| `GOOGLE_TIMEZONE` | Calendar | IANA timezone, for example Asia/Kolkata |
| `MAYA_DATA_DIR` | optional | Defaults to `./data` |

The app starts without any key. Each agent then reports what is missing instead of
failing silently. Keys are read from `.env` only, are never logged and are never
sent to the frontend.

---

## 11. Running the project

```bash
# terminal 1 — backend (http://127.0.0.1:8000)
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# terminal 2 — frontend (http://127.0.0.1:5173)
cd frontend
npm run dev
```

Open <http://127.0.0.1:5173>. API docs: <http://127.0.0.1:8000/docs>.

Tests:

```bash
  .venv\Scripts\python.exe -m pytest tests          # 290 tests pass, 6 skipped (live)
```

Live tests (real API calls, real keys):

```bash
set MAYA_LIVE=1
.venv\Scripts\python.exe -m pytest tests/test_live.py -v
```

---

## 12. The agents

| Agent | Example request | What it does | Needs |
|---|---|---|---|
| Maya (general) | "Hello" | Everyday conversation; names the right specialist when the request is specialised | Gemini |
| Study Assistant | "Explain neural networks." | Explanation, key points, example, check question | Gemini |
| Skill Map Agent | "Create a roadmap to become an AI engineer." | JSON plan: skills, gaps, phases, projects | Gemini |
| Job Agent | "Find Python developer jobs." | Tavily search, then summary with real links | Gemini, Tavily |
| Weather Assistant | "What is the weather in Bengaluru?" | OpenWeatherMap, formatted + card | Weather key |
| Document AI Agent | "Summarise this PDF." | Retrieval over indexed chunks, page citations | Gemini, indexed PDF |
| Interview Assistant | "Prepare me for a Java interview." | Five questions, score and feedback per answer | Gemini |
| Gmail Assistant | "Summarise my latest emails." | Read-only Gmail search, detail and summary | Gemini, Google OAuth |
| Calendar Assistant | "Schedule a meeting tomorrow at 10." | Reads schedule and creates events after confirmation | Gemini, Google OAuth |

Routing is visible in every answer (`routing.method`: `rules`, `llm`, `manual`,
`session` or `fallback`).

---

## 12a. Google Workspace (Gmail and Calendar)

Maya can read Gmail (read-only) and read plus create Google Calendar events.

1. In Google Cloud, create a project and enable the Gmail API and Google
   Calendar API.
2. Configure the OAuth consent screen.
3. Create an OAuth client of type "Desktop app" and download its JSON.
4. Save the JSON as `credentials.json` in the project root (or set
   `GOOGLE_CREDENTIALS_FILE`).
5. Set `GOOGLE_TIMEZONE` to your IANA timezone (for example Asia/Kolkata).
6. Start Maya and use the Gmail or Calendar tab in the drawer to connect.

Scopes requested: `https://www.googleapis.com/auth/gmail.readonly` and
`https://www.googleapis.com/auth/calendar.events`. Tokens are stored under
`data/google/` and are gitignored. Event creation always shows a preview and
requires an explicit confirmation.

## 13. API documentation

See [`docs/API_DOCUMENTATION.md`](docs/API_DOCUMENTATION.md). Main endpoints:

```
GET    /api/health
GET    /api/settings
GET    /api/agents
POST   /api/chat
GET    /api/conversations
GET    /api/conversations/{id}/messages
DELETE /api/conversations/{id}
GET    /api/documents
POST   /api/documents            (multipart PDF)
DELETE /api/documents/{id}
POST   /api/weather
GET    /api/mcp/servers
POST   /api/mcp/tools
POST   /api/mcp/call
POST   /api/mcp/ask
GET    /api/workflows/game/status
POST   /api/workflows/game
GET    /api/google/status
POST   /api/google/connect
POST   /api/google/disconnect
GET    /api/gmail/messages
GET    /api/gmail/messages/{id}
GET    /api/calendar/today
GET    /api/calendar/upcoming
POST   /api/calendar/draft
POST   /api/calendar/confirm
POST   /api/calendar/cancel
```

---

## 14. Screenshots

The image at the top of this file is a real capture of the running application: a
weather question answered by the Weather Assistant, with the routing method,
sources, latency and the weather card. The small badge in the top-left corner
belongs to the local browser panel used for the capture, not to Maya.

The repository holds one capture. Other screens worth capturing are a document
answer with page citations, the MCP tool list and a generated game build.

---

## 15. Limitations

These are real limits of the current code, not plans:

- **No streaming.** The answer arrives in one response, so a long CrewAI run
  looks like a spinner.
- **No authentication.** One local user. The server binds `127.0.0.1`.
- **One SQLite writer.** Not built for concurrent users.
- **The Job Agent is only as good as the search.** It reports the pages Tavily
  returns; it does not verify that a listing is still open.
- **The Skill Map Agent has no market data.** Salaries, hiring numbers and trend
  statistics are refused by the prompt on purpose.
- **Text PDFs only.** Scanned PDFs are rejected, not OCR'd.
- **The game workflow does not run the game.** The code is saved for review.
- **Routing is tested by rules and one live model call**, not a labelled
  evaluation set, so routing accuracy is not a measured number.
- **The frontend is checked by a TypeScript build, Vitest unit tests and manual
  use.** There are no end-to-end browser tests.
- **CrewAI is optional.** Without it, that one endpoint returns 503 and the rest
  of Maya works.

---

## 16. Future improvements

- Streaming answers over server-sent events instead of one response.
- Interaction tests for the React UI (Playwright), not only a build check.
- A second MCP server with authentication, to show a remote transport.
- OCR for scanned PDFs (currently text PDFs only).
- Reranking of retrieved chunks before the answer.
- Per-agent evaluation sets with a scripted scorer, to measure routing accuracy.
- Conversation export as Markdown.

---

## 17. References

- Google Gemini API — <https://ai.google.dev/>
- LangChain — <https://python.langchain.com/>
- LangGraph — <https://langchain-ai.github.io/langgraph/>
- CrewAI — <https://docs.crewai.com/>
- Model Context Protocol — <https://modelcontextprotocol.io/>
- Chroma — <https://docs.trychroma.com/>
- Sentence Transformers — <https://www.sbert.net/>
- OpenWeatherMap — <https://openweathermap.org/api>
- Tavily — <https://tavily.com/>
- FastAPI — <https://fastapi.tiangolo.com/>
- React — <https://react.dev/>

---

## License

MIT. The `docs/SOURCE_AUDIT.md` file records what came from which project.
