export type AgentInfo = {
  id: string;
  label: string;
  description: string;
  available: boolean;
  reason: string;
};

export type RoutingInfo = {
  agent: string;
  confidence: number;
  reason: string;
  method: "rules" | "llm" | "manual" | "session" | "fallback";
};

export type WeatherData = {
  location: string;
  country: string;
  description: string;
  temperature_c: number | null;
  feels_like_c: number | null;
  humidity: number | null;
  wind_mps: number | null;
  source: string;
};

export type DocumentChunk = {
  index: number;
  page: number;
  filename: string;
  distance: number;
  preview: string;
};

export type ChatResponse = {
  conversation_id: string;
  agent: string;
  agent_label: string;
  routing: RoutingInfo;
  answer: string;
  sources: string[];
  metadata: Record<string, unknown> & {
    weather?: WeatherData;
    chunks?: DocumentChunk[];
    level?: string;
    query?: string;
    result_count?: number;
    done?: boolean;
    score?: number;
    topic?: string;
  };
  provider: string;
  model: string;
  error: { kind: string; message: string } | null;
  latency_ms: number;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  agent?: string;
  agentLabel?: string;
  routing?: RoutingInfo;
  sources?: string[];
  metadata?: ChatResponse["metadata"];
  latencyMs?: number;
  error?: { kind: string; message: string } | null;
  createdAt: string;
};

export type StoredMessage = {
  id: number;
  conversation_id: string;
  role: string;
  content: string;
  agent: string;
  created_at: string;
};

export type Conversation = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

export type DocumentRecord = {
  id: string;
  filename: string;
  pages: number;
  chunks: number;
  size_bytes: number;
  created_at: string;
};

export type SettingsResponse = {
  providers: Record<string, boolean>;
  llm: { provider: string; model: string; configured: boolean; role: string }[];
  agents: AgentInfo[];
  features: {
    document_rag: boolean;
    weather: boolean;
    job_search: boolean;
    mcp_servers: number;
    crewai_workflow: boolean;
    crewai_reason: string;
  };
  document_ai: {
    embedding_model: string;
    chunk_size: number;
    chunk_overlap: number;
    retrieval_k: number;
  };
};

export type McpServer = {
  name: string;
  description: string;
  command: string;
  args: string[];
};

export type McpTool = {
  name: string;
  description: string;
  parameters: Record<string, unknown>;
  server: string;
};

export type ToolEvent = {
  tool: string;
  arguments: Record<string, unknown>;
  ok: boolean;
  result: unknown;
};

export type GoogleServiceStatus = {
  configured: boolean;
  connected: boolean;
  reason: string;
  scopes: string[];
};

export type GoogleStatusResponse = {
  services: {
    gmail: GoogleServiceStatus;
    calendar: GoogleServiceStatus;
  };
};

export type EmailRecord = {
  id: string;
  thread_id: string;
  sender: string;
  sender_email: string;
  subject: string;
  received_at: string;
  snippet: string;
  preview: string;
  body: string;
  body_truncated: boolean;
  unread: boolean;
};

export type CalendarEvent = {
  id: string;
  title: string;
  start: string;
  end: string;
  all_day: boolean;
  location: string;
  description: string;
  html_link: string;
  status: string;
};

export type GameWorkflowResult = {
  idea: string;
  output_dir: string;
  files: string[];
  design: string;
  code: string;
  qa_report: string;
  executed: boolean;
  note: string;
};
