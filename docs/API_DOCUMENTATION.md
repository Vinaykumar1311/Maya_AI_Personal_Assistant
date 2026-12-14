# API documentation

Base URL: `http://127.0.0.1:8000`
Interactive docs: `/docs`

All endpoints return JSON. Errors use `{"error": "...", "kind": "..."}` with a
non-2xx status, except a chat answer that fails inside an agent: that returns 200
with an `error` object, so the conversation stays open.

`kind` is one of: `validation`, `config`, `auth`, `billing`, `model`,
`rate_limit`, `outage`, `timeout`, `connection`, `format`, `tool`, `agent`,
`routing`, `workflow`, `internal`.

---

## System

### `GET /api/health`

```json
{ "status": "ok", "version": "1.0.0" }
```

### `GET /api/settings`

Which integrations are configured, the agents and their readiness, and the
document configuration. Key values are never returned.

```json
{
  "providers": { "gemini": true, "groq": true, "weather": true, "tavily": true },
  "llm": [
    { "provider": "gemini", "model": "gemini-3.5-flash-lite", "configured": true, "role": "primary" },
    { "provider": "groq", "model": "openai/gpt-oss-20b", "configured": false, "role": "fallback" }
  ],
  "agents": [
    { "id": "weather", "label": "Weather Assistant", "available": true, "reason": "" }
  ],
  "features": {
    "document_rag": true, "weather": true, "job_search": true,
    "mcp_servers": 1, "crewai_workflow": true, "crewai_reason": ""
  },
  "document_ai": {
    "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
    "chunk_size": 1000, "chunk_overlap": 150, "retrieval_k": 4
  }
}
```

### `GET /api/agents`

Same agent list as `/api/settings`.

---

## Chat

### `POST /api/chat`

Request:

```json
{
  "message": "What is the weather in Bengaluru?",
  "conversation_id": null,
  "agent": null,
  "document_id": null
}
```

`agent` forces one agent (`general`, `study`, `skill_map`, `job`, `weather`,
`document`, `interview`). `document_id` narrows a document question to one file.

Response:

```json
{
  "conversation_id": "78f8e5e5...",
  "agent": "weather",
  "agent_label": "Weather Assistant",
  "routing": {
    "agent": "weather",
    "confidence": 0.82,
    "reason": "The request asks for weather information.",
    "method": "rules"
  },
  "answer": "Bengaluru currently has scattered clouds …",
  "sources": ["https://openweathermap.org/"],
  "metadata": {
    "location": "Bengaluru",
    "weather": {
      "location": "Bengaluru", "country": "IN", "description": "scattered clouds",
      "temperature_c": 29.8, "feels_like_c": 29.25, "humidity": 38,
      "wind_mps": 2.19, "source": "OpenWeatherMap"
    }
  },
  "provider": "gemini",
  "model": "gemini-3.5-flash-lite",
  "error": null,
  "latency_ms": 1301
}
```

`routing.method` is `rules`, `llm`, `manual`, `session` or `fallback`.

Agent-specific `metadata` keys:

| Agent | Keys |
|---|---|
| study | `level`, `question` |
| skill_map | `plan`, `target_role` |
| job | `query`, `result_count`, `results` |
| weather | `location`, `weather` |
| document | `document`, `document_id`, `chunks` |
| interview | `session_id`, `topic`, `level`, `question_number`, `done`, `score`, `average_score` |

### `GET /api/conversations`

```json
{ "conversations": [{ "id": "…", "title": "…", "created_at": "…", "updated_at": "…" }] }
```

### `POST /api/conversations`

Creates an empty conversation.

### `GET /api/conversations/{id}/messages?limit=100`

```json
{
  "conversation_id": "…",
  "messages": [
    { "id": 1, "role": "user", "content": "…", "agent": "", "created_at": "…" },
    { "id": 2, "role": "assistant", "content": "…", "agent": "study", "created_at": "…" }
  ]
}
```

### `DELETE /api/conversations/{id}`

Deletes the conversation, its messages and its interview sessions.

---

## Documents

### `GET /api/documents`

```json
{
  "documents": [
    { "id": "…", "filename": "sample_rag.pdf", "pages": 1, "chunks": 1,
      "size_bytes": 1039, "created_at": "…" }
  ],
  "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
  "chunks_indexed": 1
}
```

### `POST /api/documents`

`multipart/form-data` with one field, `file` (PDF, maximum 20 MB).

```json
{ "ok": true, "document": { "id": "…", "filename": "ml.pdf", "pages": 2, "chunks": 14 } }
```

Errors: 400 for a non-PDF or empty file, 413 for a file larger than 20 MB, 503 if
the embedding model cannot load.

### `DELETE /api/documents/{id}`

Removes the vectors, the metadata row and the stored file.

Ask about the document with `POST /api/chat` (the Document agent is selected
automatically), or force `"agent": "document"`.

---

## Weather

### `POST /api/weather`

```json
{ "location": "Bengaluru" }
```

```json
{
  "report": { "location": "Bengaluru", "temperature_c": 29.8, "humidity": 38, "…": "…" },
  "answer": "**Bengaluru, IN:** scattered clouds 30 °C. Humidity 38%, wind 2.19 m/s."
}
```

503 when `WEATHER_API_KEY` is missing, with `kind: "config"`.

---

## MCP

### `GET /api/mcp/servers`

```json
{ "servers": [{ "name": "maya-tools", "description": "Local demo server…", "command": "python.exe", "args": ["-m", "app.mcp_client.demo_server"] }] }
```

### `POST /api/mcp/tools`

```json
{ "server": "maya-tools" }
```

```json
{ "server": "maya-tools", "tools": [
  { "name": "calculate", "description": "Evaluate a short arithmetic expression…",
    "parameters": { "type": "object", "properties": { "expression": { "type": "string" } } },
    "server": "maya-tools" }] }
```

### `POST /api/mcp/call`

```json
{ "server": "maya-tools", "tool": "calculate", "arguments": { "expression": "(12 * 3) + 4" } }
```

```json
{ "server": "maya-tools", "tool": "calculate", "is_error": false, "content": ["40"] }
```

### `POST /api/mcp/ask`

Real Gemini function calling over the discovered tools.

```json
{ "message": "What is the time, and what is (12 * 3) + 4?" }
```

```json
{
  "answer": "Current time: 2026-12-14 16:57:50 India Standard Time. Calculation result: 40",
  "tool_events": [
    { "tool": "maya-tools__get_current_time", "arguments": {}, "ok": true, "result": { "…": "…" } },
    { "tool": "maya-tools__calculate", "arguments": { "expression": "(12 * 3) + 4" }, "ok": true, "result": { "…": "…" } }
  ],
  "provider": "gemini",
  "model": "gemini-3.5-flash-lite"
}
```

---

## Workflows

### `GET /api/workflows/game/status`

```json
{ "available": true, "reason": "" }
```

`available` is false when CrewAI is missing or `GEMINI_API_KEY` is not set, with a
reason that names the fix.

### `POST /api/workflows/game`

```json
{ "idea": "A very small text snake game with a score and game over" }
```

```json
{
  "idea": "…",
  "output_dir": "…/data/workspace/game_build/a-very-small-text-snake-game…",
  "files": ["design.md", "game.py", "qa_report.md"],
  "design": "# Design Brief…",
  "code": "import curses…",
  "qa_report": "# QA Review…",
  "executed": false,
  "note": "The generated code was not executed. It is saved for review."
}
```

The request blocks for one to three minutes: three model agents run in sequence.

---

## Curl examples

```bash
curl http://127.0.0.1:8000/api/health

curl -X POST http://127.0.0.1:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Explain neural networks.","agent":"study"}'

curl -X POST http://127.0.0.1:8000/api/documents \
  -F "file=@sample.pdf;type=application/pdf"

curl -X POST http://127.0.0.1:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"What does the document say about RAG?"}'
```

---

## Google Workspace (Gmail + Calendar)

### `GET /api/google/status`

Connection state per service. Never includes a token.

```json
{ "services": { "gmail": { "connected": true, "reason": "" }, "calendar": { "connected": false, "reason": "Not connected." } } }
```

### `POST /api/google/connect`

Request: `{ "service": "gmail" }` (or `"calendar"`). Returns `{ "auth_url": "..." }`.

### `POST /api/google/disconnect`

Request: `{ "service": "gmail" }`. Forgets the saved token.

### Gmail

### `GET /api/gmail/messages?query=&limit=15`

List latest or searched emails. Returns `{ "emails": [ ... ] }`.

### `GET /api/gmail/messages/{message_id}`

Full email detail.

### Calendar

### `GET /api/calendar/today`

Today's events. Returns `{ "events": [...], "timezone": "Asia/Kolkata" }`.

### `GET /api/calendar/upcoming?days=7&limit=20`

Upcoming events.

### `POST /api/calendar/draft`

Request: `{ "message": "Schedule a meeting tomorrow at 10 AM" }`. Returns a pending event preview with `pending_id`.

### `POST /api/calendar/confirm`

Request: `{ "pending_id": "..." }`. Creates the event after explicit confirmation.

### `POST /api/calendar/cancel`

Request: `{ "pending_id": "..." }`. Cancels a pending (not yet created) event.
