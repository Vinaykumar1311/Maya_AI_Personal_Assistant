import type {
  ChatResponse,
  Conversation,
  DocumentRecord,
  GameWorkflowResult,
  CalendarEvent,
  EmailRecord,
  GoogleStatusResponse,
  McpServer,
  McpTool,
  SettingsResponse,
  StoredMessage,
  ToolEvent,
} from "./types";

const BASE = "/api";

export class ApiError extends Error {
  kind: string;
  status: number;

  constructor(message: string, kind = "error", status = 0) {
    super(message);
    this.kind = kind;
    this.status = status;
  }
}

/** Readable message for any thrown value. One place, used by every panel. */
export function describeError(exc: unknown, fallback = "Something went wrong."): string {
  if (exc instanceof ApiError) return exc.message;
  if (exc instanceof Error) return exc.message;
  return fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, init);
  } catch {
    throw new ApiError(
      "Cannot reach the Maya backend. Is the server running on port 8000?",
      "network",
    );
  }
  const raw = await response.text();
  let data: unknown = null;
  try {
    data = raw ? JSON.parse(raw) : null;
  } catch {
    data = null;
  }
  if (!response.ok) {
    const payload = (data ?? {}) as { detail?: unknown; error?: string; kind?: string };
    const detail = payload.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((item) => (item as { msg?: string }).msg ?? "").join(", ")
          : payload.error ?? `Request failed (HTTP ${response.status}).`;
    throw new ApiError(message, payload.kind ?? "http", response.status);
  }
  return data as T;
}

function json(body: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

export const api = {
  googleStatus: () => request<GoogleStatusResponse>("/google/status"),
  googleConnect: (service: string) => request<{ auth_url: string; service: string; state: string }>("/google/connect", json({ service })),
  googleDisconnect: (service: string) => request<{ status: string; service: string }>("/google/disconnect", json({ service })),

  gmailMessages: (query = "", limit = 10) =>
    request<{ query: string; count: number; emails: EmailRecord[] }>(
      `/gmail/messages?query=${encodeURIComponent(query)}&limit=${limit}`,
    ),
  gmailMessage: (id: string) => request<{ email: EmailRecord }>(`/gmail/messages/${encodeURIComponent(id)}`),

  calendarToday: () => request<{ timezone: string; count: number; events: CalendarEvent[] }>("/calendar/today"),
  calendarUpcoming: (days = 7, limit = 20) =>
    request<{ timezone: string; days: number; count: number; events: CalendarEvent[] }>(
      `/calendar/upcoming?days=${days}&limit=${limit}`,
    ),
  calendarDraft: (message: string, conversation_id?: string | null) =>
    request<{
      answer: string;
      requires_confirmation: boolean;
      pending_id: string;
      draft: Record<string, unknown>;
      duplicate: boolean;
    }>("/calendar/draft", json({ message, conversation_id })),
  calendarConfirm: (pending_id: string) =>
    request<{
      answer: string;
      created: boolean;
      duplicate: boolean;
      expired: boolean;
      event: CalendarEvent | null;
    }>("/calendar/confirm", json({ pending_id })),
  calendarCancel: (pending_id: string) =>
    request<{ answer: string; cancelled: boolean; created: boolean }>("/calendar/cancel", json({ pending_id })),

  workflowStatus: () => request<{ available: boolean; reason: string }>("/workflows/game/status"),
  settings: () => request<SettingsResponse>("/settings"),

  chat: (body: { message: string; agent?: string | null; conversation_id?: string | null; document_id?: string | null }) =>
    request<ChatResponse>("/chat", json(body)),

  conversations: () => request<{ conversations: Conversation[] }>("/conversations"),
  messages: (id: string) =>
    request<{ conversation_id: string; messages: StoredMessage[] }>(`/conversations/${id}/messages`),
  deleteConversation: (id: string) =>
    request<{ status: string }>(`/conversations/${id}`, { method: "DELETE" }),

  documents: () =>
    request<{ documents: DocumentRecord[]; embedding_model: string; chunks_indexed: number }>("/documents"),
  uploadDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ ok: boolean; document: DocumentRecord }>("/documents", {
      method: "POST",
      body: form,
    });
  },
  deleteDocument: (id: string) =>
    request<{ status: string }>(`/documents/${id}`, { method: "DELETE" }),

  mcpServers: () => request<{ servers: McpServer[] }>("/mcp/servers"),
  mcpTools: (server: string) => request<{ server: string; tools: McpTool[] }>("/mcp/tools", json({ server })),
  mcpCall: (server: string, tool: string, args: Record<string, unknown>) =>
    request<{ server: string; tool: string; is_error: boolean; content: string[] }>(
      "/mcp/call",
      json({ server, tool, arguments: args }),
    ),
  mcpAsk: (message: string) =>
    request<{ answer: string; tool_events: ToolEvent[] }>("/mcp/ask", json({ message })),

  runGameWorkflow: (idea: string) =>
    request<GameWorkflowResult>("/workflows/game", json({ idea })),
};
