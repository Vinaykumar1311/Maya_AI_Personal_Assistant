import { useEffect, useRef, useState } from "react";
import type { AgentInfo, Message } from "../types";
import Markdown from "./Markdown";
import WeatherCard from "./WeatherCard";

type Props = {
  messages: Message[];
  agents: AgentInfo[];
  agentChoice: string;
  busy: boolean;
  banner: string | null;
  onAgentChange: (id: string) => void;
  onSend: (text: string) => void;
  onDismissBanner: () => void;
};

const METHOD_LABEL: Record<string, string> = {
  rules: "rule router",
  llm: "model router",
  manual: "your choice",
  session: "active session",
  fallback: "fallback",
};

function AgentPill({ agent, label }: { agent: string; label?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-maya-500/30 bg-maya-500/10 px-2.5 py-0.5 text-[11px] font-medium text-maya-300">
      <span className="h-1.5 w-1.5 rounded-full bg-maya-400" />
      {label ?? agent}
    </span>
  );
}

export default function ChatView({
  messages,
  agents,
  agentChoice,
  busy,
  banner,
  onAgentChange,
  onSend,
  onDismissBanner,
}: Props) {
  const [draft, setDraft] = useState("");
  const bottom = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, busy]);

  const submit = () => {
    const text = draft.trim();
    if (!text || busy) return;
    onSend(text);
    setDraft("");
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-800 px-5 py-3">
        <div className="flex items-center gap-2">
          <span className="text-xs text-mist-400">Route to</span>
          <select
            value={agentChoice}
            onChange={(event) => onAgentChange(event.target.value)}
            className="rounded-lg border border-ink-700 bg-ink-850 px-2.5 py-1.5 text-xs text-mist-200 outline-none focus:border-maya-500"
          >
            <option value="auto">Auto (Maya decides)</option>
            {agents.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.label}
                {agent.available ? "" : " — not ready"}
              </option>
            ))}
          </select>
        </div>
        <p className="text-[11px] text-mist-400">
          Ask about a concept, a skill roadmap, jobs, weather, a PDF or interview practice.
        </p>
      </div>

      {banner && (
        <div className="mx-5 mt-3 flex items-start justify-between gap-3 rounded-lg border border-amber-soft/40 bg-amber-soft/10 px-3 py-2 text-xs text-amber-soft">
          <span>{banner}</span>
          <button onClick={onDismissBanner} className="shrink-0 text-amber-soft/70 hover:text-amber-soft">
            ✕
          </button>
        </div>
      )}

      <div className="maya-grid-bg min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6">
        {messages.length === 0 && (
          <div className="mx-auto mt-10 max-w-xl rounded-2xl border border-ink-800 bg-ink-900/60 p-6">
            <p className="text-sm font-semibold text-white">One assistant, six specialists.</p>
            <p className="mt-2 text-sm text-mist-300">
              Maya reads your request, picks the right agent and returns the answer. Try one of these:
            </p>
            <ul className="mt-4 space-y-2 text-sm text-mist-200">
              {[
                "Explain neural networks.",
                "Create a roadmap to become an AI engineer.",
                "Find Python developer jobs in Bengaluru.",
                "What is the weather in Bengaluru?",
                "Summarise this PDF.",
                "Prepare me for a Java interview.",
              ].map((example) => (
                <li key={example}>
                  <button
                    onClick={() => onSend(example)}
                    className="w-full rounded-lg border border-ink-700 px-3 py-2 text-left transition hover:border-maya-500/50 hover:bg-ink-850"
                  >
                    {example}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="mx-auto flex max-w-3xl flex-col gap-5">
          {messages.map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-maya-500/15 px-4 py-2.5 text-sm text-mist-200">
                  {message.content}
                </div>
              </div>
            ) : (
              <div key={message.id} className="flex flex-col gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <AgentPill agent={message.agent ?? "general"} label={message.agentLabel} />
                  {message.routing && (
                    <span className="text-[11px] text-mist-400">
                      {METHOD_LABEL[message.routing.method] ?? message.routing.method} ·{" "}
                      {Math.round(message.routing.confidence * 100)}% · {message.routing.reason}
                    </span>
                  )}
                </div>
                <div className="rounded-2xl rounded-tl-sm border border-ink-800 bg-ink-900/80 px-4 py-3">
                  {message.error && (
                    <p className="mb-2 text-xs text-red-300">
                      {message.error.kind}: {message.error.message}
                    </p>
                  )}
                  <Markdown text={message.content} />

                  {message.metadata?.weather && <WeatherCard data={message.metadata.weather} />}

                  {!!message.sources?.length && (
                    <div className="mt-3 border-t border-ink-800 pt-2">
                      <p className="text-[10px] uppercase tracking-wider text-mist-400">Sources</p>
                      <ul className="mt-1 space-y-0.5">
                        {message.sources.map((source) =>
                          source.startsWith("http") ? (
                            <li key={source}>
                              <a
                                href={source}
                                target="_blank"
                                rel="noreferrer"
                                className="break-all text-xs text-maya-400 hover:text-maya-300"
                              >
                                {source}
                              </a>
                            </li>
                          ) : (
                            <li key={source} className="text-xs text-mist-400">
                              {source}
                            </li>
                          ),
                        )}
                      </ul>
                    </div>
                  )}

                  {message.latencyMs !== undefined && (
                    <p className="mt-2 text-[10px] text-mist-400">{message.latencyMs} ms</p>
                  )}
                </div>
              </div>
            ),
          )}

          {busy && (
            <div className="flex items-center gap-2 text-xs text-mist-400">
              <span className="h-2 w-2 animate-pulse rounded-full bg-maya-400" />
              Maya is working…
            </div>
          )}
          <div ref={bottom} />
        </div>
      </div>

      <div className="border-t border-ink-800 bg-ink-900/60 px-4 py-3 sm:px-6">
        <div className="mx-auto flex max-w-3xl items-end gap-2">
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                submit();
              }
            }}
            rows={1}
            placeholder="Ask Maya anything…"
            className="max-h-40 min-h-[44px] flex-1 resize-y rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2.5 text-sm text-mist-200 outline-none placeholder:text-mist-400/60 focus:border-maya-500"
          />
          <button
            onClick={submit}
            disabled={busy || !draft.trim()}
            className="h-[44px] rounded-xl bg-maya-500 px-4 text-sm font-semibold text-ink-950 transition hover:bg-maya-400 disabled:cursor-not-allowed disabled:bg-ink-700 disabled:text-mist-400"
          >
            Send
          </button>
        </div>
      </div>
    </section>
  );
}
