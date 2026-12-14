# Architecture

This document explains how Maya is built and why. Every statement here matches
the code in `backend/app`.

---

## 1. One request, end to end

```
Browser  --POST /api/chat-->  routes_chat.chat
                                   |
                                   v
                            ChatService.chat
                                   |
              +--------------------+---------------------+
              |                                          |
        load conversation                           build history
        (SQLite)                                    (last 10 turns)
              |                                          |
              +--------------------+---------------------+
                                   v
                            MayaGraph.run
                    (LangGraph: route -> run_agent)
                                   |
                  +----------------+----------------+
                  |                                 |
            IntentRouter                      selected agent
       rules -> model -> fallback                  |
                  |                          AgentResult
                  +----------------+----------------+
                                   v
                    persist messages, assemble response
                                   |
                                   v
             {agent, routing, answer, sources, metadata,
              provider, model, latency_ms, error}
```

The service persists both the user message and the answer, so a reload restores
the conversation. The response always names the agent and how it was chosen.

---

## 2. Layers

| Layer | Files | Responsibility |
|---|---|---|
| API | `api/routes_*.py`, `api/schemas.py` | HTTP contract, validation, status codes |
| Orchestration | `orchestrator/router.py`, `graph.py`, `service.py` | Intent, agent selection, conversation state |
| Agents | `agents/*.py` | One capability each |
| Core | `core/llm.py`, `config.py`, `prompts.py`, `errors.py` | Model calls, settings, prompts, error taxonomy |
| Integrations | `integrations/weather_api.py`, `search.py` | External APIs with normalised results |
| RAG | `rag/ingest.py`, `rag/store.py` | PDF text, chunking, embeddings, vector search |
| MCP | `mcp_client/client.py`, `demo_server.py` | Tool discovery and invocation over stdio |
| Workflow | `workflows/game_dev.py` | CrewAI three-role pipeline |
| Storage | `storage/db.py` | One SQLite file |

Dependencies point downwards: agents use core and integrations, never the API.
The orchestrator knows agents only through `BaseAgent` and `AgentResult`.

---

## 3. The LLM engine

`core/llm.py` has one job: every model call in Maya goes through it.

- `GeminiProvider` uses the official `google-genai` SDK.
  - text generation with a system instruction;
  - JSON mode through `response_mime_type="application/json"`;
  - function calling through `tools=[Tool(function_declarations=...)]` with a
    loop that runs the tool and returns a `function_response` part.
- `OpenAICompatibleProvider` is the optional fallback (Groq).
- `LLMEngine.generate` tries the primary provider, then the fallback, except for
  `auth`, `billing` and `model` errors, where a retry cannot help.
- Errors are mapped to kinds: `auth`, `billing`, `model`, `rate_limit`, `outage`,
  `timeout`, `connection`, `format`. Provider text stays in the log and never in
  the user message.

Why a provider abstraction instead of direct calls in each agent: one place to
change the model, one place for retries, and tests can replace the engine with a
fake.

Adding a provider means writing a class with `configured()` and `generate()` and
adding it to `LLMEngine`. No agent changes.

---

## 4. Routing

Routing has three layers, in order:

1. **Manual.** The UI can force an agent. Confidence 1.0, method `manual`.
2. **Session.** An open interview keeps the conversation. Method `session`.
3. **Rules.** Six compiled patterns with weights: weather, document, interview,
   job, skill map, study. If exactly one agent has the highest score, it wins with
   confidence 0.82 and method `rules`.
4. **Model.** No rule, or a tie, sends the message to a JSON classifier that gets
   the agent list and must answer `{agent, confidence, reason}`. Method `llm`.
5. **Fallback.** If the model fails or returns an unknown agent, the general agent
   answers with method `fallback`.

Why rules first: they are free, instant and testable, and they are correct for the
common phrasings. Why the model at all: natural language is unbounded, and a model
handles the paraphrases a keyword list misses. The confidence is always reported,
so the user can see which path was taken.

An LLM-only router would be simpler in code and worse in behaviour: it costs a
call for "what is the weather in Bengaluru?" and it can disagree with itself
between two identical requests. A rules-only router fails on "I want to get better
at transformers". Maya uses both.

---

## 5. The agent contract

```python
class BaseAgent:
    agent_id: str
    label: str
    description: str

    def available(self) -> tuple[bool, str]: ...   # (ready, reason)
    def handle(self, request: AgentRequest) -> AgentResult: ...
    def info(self) -> dict: ...
```

`AgentRequest` carries the message, the conversation id, recent history and
optional metadata (for example `document_id`). `AgentResult` carries the answer,
sources, metadata for the UI, and the provider and model that produced it.

Rules:

- Agents never create their own LLM client; they receive the shared engine.
- Agents never touch HTTP request objects.
- An agent that cannot work raises a `MayaError` with a message that names the
  missing setting. The graph turns it into a normal error result, so the chat
  shows a clear message instead of a stack trace.

This contract is why the orchestrator has no `if agent == "weather"` branches.

---

## 6. Document AI (RAG)

```
PDF -> pypdf (per page) -> RecursiveCharacterTextSplitter
    -> chunk {text, page, index}
    -> HuggingFaceEmbeddings (all-MiniLM-L6-v2)
    -> Chroma collection "maya_documents" (cosine), metadata: document_id, page
```

Query path: embed the question, ask Chroma for the `k` closest chunks (optionally
scoped to one document), build a numbered context block, and ask the model to
answer only from that block with `[n]` citations.

Design choices:

- Page numbers travel with each chunk. Without them a citation cannot be checked.
- The embedder is injectable (`Embedder` protocol). Tests use `HashEmbedder`, so
  the suite runs offline and finishes in seconds.
- Chunks for a deleted document are removed from Chroma, and the metadata row is
  removed from SQLite.
- If the model call fails, the agent returns the closest passages and says the
  model was unavailable. It does not guess.
- Scanned PDFs are rejected with a clear message. OCR is not implemented and the
  README does not claim it.

---

## 7. MCP

`mcp_client/client.py` reads `backend/mcp_servers.json`:

```json
{"servers": [{"name": "maya-tools", "command": "${PYTHON}",
  "args": ["-m", "app.mcp_client.demo_server"],
  "cwd": "${BACKEND_DIR}", "env": {"PYTHONPATH": "${BACKEND_DIR}"}}]}
```

`${PYTHON}` is replaced with the interpreter running Maya, so the server starts in
the same virtual environment. Secrets belong in the environment, not in this file.

Each operation opens a short stdio session (`stdio_client` + `ClientSession`),
initialises it, and closes it. There is no long-lived child process to supervise,
and a crashed server affects only that request. A 45 second timeout stops a hung
server.

`POST /api/mcp/ask` connects the pieces: every tool from every server becomes a
Gemini function declaration, the model decides which tool to call, the handler
executes it through MCP, and the tool events are returned to the UI.

---

## 8. CrewAI workflow

`workflows/game_dev.py` runs three roles in sequence with one shared brief:

1. **Game Designer** writes goal, controls, loop, entities, scoring, acceptance
   criteria.
2. **Python Game Developer** writes one standard-library file.
3. **QA Engineer** reviews against the brief and says that it did not execute the
   code.

Output goes to `data/workspace/game_build/<slug>/` as `design.md`, `game.py` and
`qa_report.md`.

Two deliberate limits:

- The generated code is **never executed**. Running model-written Python
  automatically is unsafe, and claiming "the game runs" without running it would
  be false.
- CrewAI is optional. If it is not installed, `/api/workflows/game` returns a 503
  with the install command. The rest of Maya works.

---

## 9. Data model

One SQLite file, `data/maya.db`:

| Table | Purpose |
|---|---|
| `conversations` | id, title, timestamps |
| `messages` | conversation id, role, content, agent, timestamp |
| `documents` | id, filename, pages, chunks, size, timestamp |
| `interviews` | conversation id, topic, level, status, turns (JSON), timestamps |

Connections are short-lived, opened per operation with a lock. This keeps the
FastAPI test client and the thread pool safe without an ORM or a global
connection.

---

## 10. Errors and HTTP

| Situation | HTTP | Body |
|---|---|---|
| Validation (empty message, bad agent) | 400/422 | `{detail}` or `{error, kind}` |
| Missing key or dependency | 503 | `{error, kind: "config"}` |
| Tool or provider failure | 502 | `{error, kind: "tool" \| "llm"}` |
| Agent answered but failed | 200 | `{answer, error: {kind, message}}` |

An agent failure during chat returns HTTP 200 with an `error` object, because the
conversation stays usable and the UI shows the message in the thread. Transport
and configuration failures raise `MayaError`, which the app-level handler renders
as JSON.

---

## 11. Security

- Keys live in `.env` only. `.gitignore` excludes `.env`, `*.db`, `data/`,
  `uploads/`, Chroma, `node_modules/`, builds and caches.
- `GET /api/settings` returns booleans and model names, never key values.
- Provider error text is logged, not returned, so a key fragment cannot leak into
  chat.
- SQL uses parameters only.
- MCP commands come from a local config file; there is no user-supplied command
  path.
- Uploads are limited to PDF, 20 MB, and are parsed with pypdf, not executed.
- The server binds `127.0.0.1` by default.

---

## 12. Limits (stated on purpose)

- No streaming answers yet.
- No authentication: single local user.
- One SQLite writer; not built for concurrent users.
- The Job Agent depends on a third-party search API and reports exactly what it
  finds, including when that is nothing.
- Routing accuracy is covered by rule tests and one live model test, not by a
  labelled evaluation set.
- The frontend is checked by a TypeScript build and manual use, not by browser
  automation tests.
