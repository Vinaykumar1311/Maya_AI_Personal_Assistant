import type { AgentInfo, Conversation } from "../types";

type Props = {
  conversations: Conversation[];
  activeId: string | null;
  agents: AgentInfo[];
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
};

function timeLabel(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export default function Sidebar({ conversations, activeId, agents, onSelect, onNew, onDelete }: Props) {
  return (
    <aside className="hidden w-64 shrink-0 flex-col border-r border-cyan-400/15 bg-ink-950/80 backdrop-blur md:flex">
      <div className="flex items-center gap-3 border-b border-ink-800 px-5 py-4">
        <div className="brand-mark flex h-10 w-10 items-center justify-center text-lg">
          M
        </div>
        <div>
          <p className="text-sm font-semibold tracking-wide text-white">Maya</p>
          <p className="text-[11px] uppercase tracking-[0.18em] text-mist-400">Personal AI</p>
        </div>
      </div>

      <div className="px-4 py-4">
        <button
          onClick={onNew}
          className="w-full rounded-lg border border-cyan-400/40 bg-cyan-400/10 px-3 py-2 text-sm font-medium text-cyan-300 transition hover:bg-cyan-400/20"
        >
          + New conversation
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2">
        <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">History</p>
        {conversations.length === 0 && (
          <p className="px-3 py-2 text-xs text-mist-400">No conversations yet.</p>
        )}
        <ul className="space-y-1">
          {conversations.map((conversation) => (
            <li key={conversation.id} className="group relative">
              <button
                onClick={() => onSelect(conversation.id)}
                className={`w-full rounded-lg px-3 py-2 pr-8 text-left transition ${
                  conversation.id === activeId ? "bg-gradient-to-r from-cyan-400/15 to-violet-400/10 text-white shadow-[inset_2px_0_0_#22d3ee]" : "text-mist-300 hover:bg-ink-850"
                }`}
              >
                <span className="block truncate text-sm">{conversation.title || "Untitled"}</span>
                <span className="block text-[11px] text-mist-400">{timeLabel(conversation.updated_at)}</span>
              </button>
              <button
                onClick={() => onDelete(conversation.id)}
                title="Delete conversation"
                className="absolute right-2 top-2 hidden rounded px-1.5 py-0.5 text-xs text-mist-400 hover:text-red-300 group-hover:block"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      </div>

      <div className="border-t border-ink-800 px-4 py-3">
        <p className="pb-2 text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Agents</p>
        <ul className="space-y-1">
          {agents
            .filter((agent) => agent.id !== "general")
            .map((agent) => (
              <li key={agent.id} className="flex items-center gap-2 text-xs text-mist-300">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${agent.available ? "bg-emerald-400" : "bg-ink-600"}`}
                  title={agent.available ? "Ready" : agent.reason}
                />
                <span className="truncate">{agent.label}</span>
              </li>
            ))}
        </ul>
      </div>
    </aside>
  );
}
