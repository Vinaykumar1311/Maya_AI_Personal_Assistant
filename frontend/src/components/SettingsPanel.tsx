import type { SettingsResponse } from "../types";

function Row({ label, value, ok }: { label: string; value: string; ok?: boolean }) {
  return (
    <li className="flex items-center justify-between gap-3 border-b border-ink-800/60 py-1.5 last:border-0">
      <span className="text-xs text-mist-400">{label}</span>
      <span className={`text-xs ${ok === undefined ? "text-mist-200" : ok ? "text-mint-400" : "text-amber-soft"}`}>
        {value}
      </span>
    </li>
  );
}

export default function SettingsPanel({
  settings,
  onRefresh,
}: {
  settings: SettingsResponse | null;
  onRefresh: () => void;
}) {
  if (!settings) return <p className="text-xs text-mist-400">Loading settings…</p>;

  const configured = (key: string) => settings.providers[key] === true;

  return (
    <div className="space-y-5">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">LLM providers</p>
        <ul className="mt-2">
          {settings.llm.map((entry) => (
            <Row
              key={`${entry.role}-${entry.provider}`}
              label={`${entry.role} · ${entry.provider}`}
              value={entry.configured ? entry.model : "no API key"}
              ok={entry.configured}
            />
          ))}
        </ul>
        <p className="mt-2 text-[11px] text-mist-400">
          Change the model in <span className="text-mist-300">.env</span> (GEMINI_MODEL) and restart the backend.
        </p>
      </div>

      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Integrations</p>
        <ul className="mt-2">
          <Row label="Weather (OpenWeatherMap)" value={configured("weather") ? "key set" : "no key"} ok={configured("weather")} />
          <Row label="Job search (Tavily)" value={configured("tavily") ? "key set" : "no key"} ok={configured("tavily")} />
          <Row label="MCP servers" value={`${settings.features.mcp_servers} configured`} />
          <Row label="CrewAI workflow" value={settings.features.crewai_workflow ? "ready" : "not available"} ok={settings.features.crewai_workflow} />
        </ul>
      </div>

      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Document AI</p>
        <ul className="mt-2">
          <Row label="Embedding model" value={settings.document_ai.embedding_model} />
          <Row label="Chunk size / overlap" value={`${settings.document_ai.chunk_size} / ${settings.document_ai.chunk_overlap}`} />
          <Row label="Retrieved chunks" value={String(settings.document_ai.retrieval_k)} />
        </ul>
      </div>

      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Agents</p>
        <ul className="mt-2 space-y-1">
          {settings.agents.map((agent) => (
            <li key={agent.id} className="text-xs">
              <span className={agent.available ? "text-mist-200" : "text-mist-400"}>{agent.label}</span>
              {!agent.available && <span className="ml-2 text-[11px] text-amber-soft">{agent.reason}</span>}
            </li>
          ))}
        </ul>
      </div>

      <button
        onClick={onRefresh}
        className="rounded-lg border border-ink-700 px-3 py-1.5 text-xs text-mist-200 hover:border-maya-500/50"
      >
        Refresh
      </button>
    </div>
  );
}
