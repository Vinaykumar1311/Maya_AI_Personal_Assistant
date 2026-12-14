# Development journey

This is the engineering story behind Maya: what I built at each stage, what
changed my mind, and what I would do differently. It is the notes I would use to
explain the project in an interview.

```
LLM fundamentals
      ↓
LLM API integration
      ↓
Real-time API integration (weather)
      ↓
Individual agents
      ↓
LangChain / LangGraph
      ↓
MCP
      ↓
CrewAI multi-agent workflow
      ↓
RAG and vector databases
      ↓
Maya: one assistant over all of it
```

---

## Stage 1 — LLM fundamentals

**Goal:** prove a model answers a message with a system prompt.

What I learned: the system prompt is the product. A model with a vague system
prompt produces generic text; the same model with a clear role, output rules and a
"do not invent" rule produces something usable.

In Maya this stage is `core/llm.py` and `core/prompts.py`. The prompt rules that
survived every later change:

- answer first, then detail;
- never invent a tool result, a link or a page number;
- if data is missing, name what is missing.

A mistake worth recording: early prompts asked for "a helpful answer". That
produced long introductions. The fix was to forbid filler in the prompt itself and
to test the shape of the answer, not just that text came back.

---

## Stage 2 — LLM API integration

**Goal:** call a real provider, not a mock.

The first real problem was not the prompt: it was the errors. A key can be wrong,
a quota can be exhausted, a model name can be retired. Each case needs a different
message and a different action.

That is why `LLMEngine` maps provider failures to kinds (`auth`, `billing`,
`model`, `rate_limit`, `outage`, `timeout`, `connection`) and why an `auth` error
does not retry. Retrying a bad key wastes a second and hides the real cause.

Second lesson: keep provider text out of the user-facing message. Provider error
bodies can echo request details. Maya logs them and returns a short, safe message.

---

## Stage 3 — Real-time API integration (weather)

**Goal:** an assistant that reports something real.

The Weather Assistant is small, and that is the point: one API call, one
normalised result, one formatted answer. The interesting parts are the edges:

- missing key → 503 with the exact variable name;
- unknown city → "I could not find a city called …";
- rate limit and outage → different messages;
- model unavailable → a template answer from real data instead of an error.

That last decision matters. The weather data is already real; failing to phrase it
should not hide it. The agent uses the model when it can and falls back to a
formatted sentence when it cannot.

---

## Stage 4 — Individual agents

**Goal:** more than one capability without one giant prompt.

The first version had one chat function with many `if` branches. It worked and it
was unmaintainable: routing, prompting, API calls and storage in one place.

The fix was a contract:

```python
def handle(self, request: AgentRequest) -> AgentResult
```

After that, adding the Skill Map Agent did not touch the weather code, and the
orchestrator could treat every agent the same way.

Two agent designs are worth comparing:

- **Study Assistant** returns prose, because an explanation is prose.
- **Skill Map Agent** returns JSON, because a roadmap has structure (phases,
  actions, resources) and the UI should render it, not parse it.

Choosing per agent — prose where prose helps, JSON where structure helps — is a
better habit than forcing one format everywhere.

---

## Stage 5 — LangChain and LangGraph

**Goal:** use the frameworks where they earn their place.

LangGraph runs the orchestrator as a two-node graph: `route` then `run_agent`. The
graph is deliberately small. Every step is visible in the state, and the routing
decision is a real object that the API returns.

LangChain appears in the document pipeline: text splitting from
`langchain-text-splitters` and embeddings from `langchain-huggingface`.

What I did **not** do: wrap every prompt in a chain, or let a framework own the
conversation state. The value of a framework is a clear boundary, not more layers.
A two-node graph that anyone can read is more convincing than a twenty-node graph
that nobody can debug.

---

## Stage 6 — MCP

**Goal:** connect external tools without hard-coding them into the assistant.

Maya reads servers from `backend/mcp_servers.json`, opens a stdio session,
initialises it, lists tools, calls a tool and closes the session. Every call is a
short session; a broken server affects one request, not the app.

Then the real integration: discovered tools become Gemini function declarations.
The model picks a tool, Maya executes it over MCP, and the tool events come back
to the UI. `POST /api/mcp/ask` on a live run returned:

```
Current time: 2026-12-14 16:57:50 India Standard Time. Calculation result: 40
```

with two tool events, both successful.

The lesson: discovery is the easy half. The hard half is naming, argument schemas
and error paths — a tool that fails must return an error the model can read, not
an exception that ends the request.

---

## Stage 7 — CrewAI multi-agent workflow

**Goal:** show collaboration between roles, not just routing between agents.

Three roles run in sequence on a shared brief: Game Designer, Python Game
Developer, QA Engineer. Each has a goal, a backstory and an expected output, and
the tasks pass context forward.

A live run of "a very small text snake game" produced `design.md` (a structured
brief), `game.py` (about 7,100 characters of standard-library code) and
`qa_report.md`, which correctly states that the code was reviewed, not executed.

Two decisions I defend:

1. **Do not execute generated code.** Automatic execution of model-written Python
   is unsafe, and "the game runs" would be an unverified claim.
2. **Keep CrewAI optional.** It is a heavy dependency. If it is not installed, the
   workflow endpoint returns the install command and everything else keeps
   working.

---

## Stage 8 — RAG and vector databases

**Goal:** answers grounded in a document, with citations that can be checked.

Pipeline: pypdf → per-page text → `RecursiveCharacterTextSplitter` → chunk with
page number → sentence-transformers embeddings → Chroma → retrieve `k` chunks →
answer with `[n]` citations.

The design decision that mattered most: **page numbers travel with chunks.** In an
early version chunks had only text, and citations were guessed. That makes a RAG
answer impossible to verify, which defeats the purpose.

Second decision: the embedder is injectable. The real run uses Hugging Face
embeddings; tests use a deterministic hash embedder. The suite runs offline in
about eight seconds. A test suite that needs a model download is a test suite
people stop running.

Live check: a one-page PDF about RAG, one chunk indexed, the question "What does
the document say about RAG?" answered with every claim marked `[1]` and the source
`sample_rag.pdf p.1`.

---

## Stage 9 — Maya, the assistant over everything

**Goal:** one interface, one conversation history, clear routing.

The final problem was routing. My first attempt was rules only: fast, free and
testable. It failed on "I want to get better at transformers" (no keyword) and it
would miss any paraphrase.

The second attempt — model only — was worse in a different way: a paid call for
"what is the weather in Bengaluru?", and inconsistent results between identical
requests.

The final design uses rules first, the model for the unclear cases, and always
reports which path was used with a confidence value. A manual choice in the UI
wins. An open interview session keeps the conversation, so a plain answer like
"A class is a blueprint" does not get routed to general chat.

The interview bug is a good example of testing the real thing. Unit tests with a
fake engine passed, because they called the interview agent directly. Only a live
run through the API showed that the second message was being routed to general
chat. The fix — session-aware routing plus a test at the API level — came from
that run.

---

## What I reused from my earlier assistant

My earlier assistant was a large local-first Windows application. Its audit
(`docs/SOURCE_AUDIT.md`) is part of this repository.

Reused ideas, rewritten for this project:

- the provider error taxonomy and the rule "provider text stays in the log";
- the OpenWeatherMap request, error mapping and normalisation;
- the idea of a deterministic router in front of a model;
- the test fixture pattern with an isolated data directory and a fake model.

Explicitly left behind: the privacy firewall, desktop automation, approvals,
Google integration, voice input, eight SQLite databases, packaging and the old
reports. They were not part of the Generative AI story, and several of them held
personal data.

---

## What I would build next

1. Streaming answers over SSE, with the tool events shown as they happen.
2. A labelled routing set (about 100 requests) and a scorer, so routing accuracy
   is a number, not an impression.
3. Reranking between retrieval and generation.
4. A remote MCP server example with authentication, to show a transport other than
   stdio.
5. Browser automation tests for the UI.

---

## What this project does not claim

- No OCR: scanned PDFs are rejected, not "supported".
- No live job listings when the search returns nothing.
- No salary or hiring statistics in the Skill Map Agent.
- No execution of generated game code.
- No benchmark numbers, because none were measured.
