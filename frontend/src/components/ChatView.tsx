import { useEffect, useRef, useState } from "react";
import type { AgentInfo, Message } from "../types";
import Markdown from "./Markdown";
import WeatherCard from "./WeatherCard";
import MayaOrb from "./MayaOrb";

type Props = {
  messages: Message[];
  agents: AgentInfo[];
  agentChoice: string;
  busy: boolean;
  banner: string | null;
  voiceStatus: "idle" | "listening" | "processing" | "speaking" | "error";
  liveTranscript: string;
  voiceError: string | null;
  recognitionSupported: boolean;
  onAgentChange: (id: string) => void;
  onSend: (text: string) => void;
  onDismissBanner: () => void;
  onMicClick: () => void;
  onStopSpeaking: () => void;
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
    <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-400/30 bg-cyan-400/10 px-2.5 py-0.5 text-[11px] font-medium text-cyan-300">
      <span className="h-1.5 w-1.5 rounded-full bg-cyan-400" />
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
  voiceStatus,
  liveTranscript,
  voiceError,
  recognitionSupported,
  onAgentChange,
  onSend,
  onDismissBanner,
  onMicClick,
  onStopSpeaking,
}: Props) {
  const [draft, setDraft] = useState("");
  const bottom = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [messages.length, busy]);

  const submit = () => {
    const text = draft.trim();
    if (text && !busy) {
      onSend(text);
      setDraft("");
    }
  };

  const orbState =
    voiceStatus === "listening"
      ? "listening"
      : voiceStatus === "speaking"
        ? "speaking"
        : voiceStatus === "error"
          ? "error"
          : busy || voiceStatus === "processing"
            ? "thinking"
            : "idle";

  return (
    <section className="flex min-h-0 flex-1 flex-col">
      {/* presence head */}
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-cyan-400/15 px-4 py-2.5 sm:px-5">
        <div className="flex items-center gap-2">
          <span className="brand-mark flex h-7 w-7 items-center justify-center text-xs">M</span>
          <div className="hidden sm:block">
            <p className="text-sm font-semibold text-white">Maya</p>
            <p className="text-[11px] text-mist-400">Local-first. Nothing leaves this computer unless you approve it.</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full border border-ink-700 px-2 py-0.5 text-[11px] text-mist-400">
            {agents.filter((a) => a.available).length}/{agents.length} agents ready
          </span>
          <select
            value={agentChoice}
            onChange={(event) => onAgentChange(event.target.value)}
            className="rounded-lg border border-ink-700 bg-ink-850 px-2.5 py-1.5 text-xs text-mist-200 outline-none focus:border-cyan-400"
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
      </header>

      {banner && (
        <div className="mx-5 mt-3 flex items-start justify-between gap-3 rounded-lg border border-amber-soft/40 bg-amber-soft/10 px-3 py-2 text-xs text-amber-soft">
          <span>{banner}</span>
          <button onClick={onDismissBanner} className="shrink-0 text-amber-soft/70 hover:text-amber-soft">
            ✕
          </button>
        </div>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 p-3 lg:grid-cols-[minmax(0,1fr)_280px]">
        <div className="flex min-h-0 flex-col gap-3">
          <MayaOrb state={orbState} detail={busy ? "Maya is thinking…" : "Maya is ready."} />

          <div className="glass-panel flex min-h-0 flex-1 flex-col overflow-hidden">
            <div className="flex items-center justify-between border-b border-cyan-400/15 px-3 py-2 text-[10px] uppercase tracking-[0.2em] text-mist-400">
              <span>Conversation</span>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
              {messages.length === 0 && (
                <div className="mx-auto mt-4 max-w-xl rounded-2xl border border-ink-800 bg-ink-900/60 p-5">
                  <p className="text-sm font-semibold text-white">One assistant, eight specialists.</p>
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
                          className="w-full rounded-lg border border-ink-700 px-3 py-2 text-left transition hover:border-cyan-400/50 hover:bg-ink-850"
                        >
                          {example}
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="flex flex-col gap-4">
                {messages.map((message) =>
                  message.role === "user" ? (
                    <div key={message.id} className="flex justify-end">
                      <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-cyan-400/15 px-4 py-2.5 text-sm text-mist-200">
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
                                      className="break-all text-xs text-cyan-400 hover:text-cyan-300"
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
                    <span className="h-2 w-2 animate-pulse rounded-full bg-cyan-400" />
                    Maya is working…
                  </div>
                )}
                <div ref={bottom} />
              </div>
            </div>

            <div className="border-t border-cyan-400/15 px-3 py-2">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  title={recognitionSupported ? "Tap to speak" : "Speech recognition not supported in this browser"}
                  onClick={onMicClick}
                  disabled={!recognitionSupported}
                  aria-label="Microphone: tap to start listening"
                  className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-semibold transition ${
                    voiceStatus === "listening"
                      ? "border-emerald-400/60 bg-emerald-400/15 text-emerald-300"
                      : "border-cyan-400/45 bg-cyan-400/10 text-cyan-300"
                  } disabled:cursor-not-allowed disabled:opacity-40`}
                >
                  <span>◉</span> {voiceStatus === "listening" ? "Listening…" : "Listen"}
                </button>
                <button
                  type="button"
                  title="Stop Maya's speech"
                  onClick={onStopSpeaking}
                  disabled={voiceStatus !== "speaking"}
                  aria-label="Stop speaking"
                  className="inline-flex items-center gap-2 rounded-full border border-ink-700 bg-ink-800 px-3 py-1.5 text-xs text-mist-400 transition disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <span>■</span> Stop
                </button>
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
                  placeholder="Speak, or type a message for Maya…"
                  className="min-h-[40px] flex-1 resize-y rounded-xl border border-ink-700 bg-ink-950/70 px-3 py-2 text-sm text-mist-200 outline-none placeholder:text-mist-400/60 focus:border-cyan-400"
                />
                <button
                  onClick={submit}
                  disabled={busy || !draft.trim()}
                  className="h-10 rounded-full bg-gradient-to-r from-cyan-400 to-violet-400 px-4 text-sm font-semibold text-ink-950 transition hover:brightness-110 disabled:cursor-not-allowed disabled:bg-ink-700 disabled:text-mist-400"
                >
                  Send
                </button>
              </div>
              {liveTranscript && voiceStatus === "listening" && (
                <p className="mt-1 px-1 text-xs text-emerald-300">Hearing: {liveTranscript}</p>
              )}
              {voiceError && <p className="mt-1 px-1 text-xs text-red-300">{voiceError}</p>}
              {!recognitionSupported && (
                <p className="mt-1 px-1 text-xs text-amber-soft">
                  Voice input is not supported in this browser. Text chat works normally.
                </p>
              )}
              <p className="mt-1 px-1 text-[10px] text-mist-400">
                Enter sends · Shift+Enter new line · mic activates only on click
              </p>
            </div>
          </div>
        </div>

        <aside className="hidden glass-panel p-3 lg:block">
          <div className="space-y-3">
            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-mist-400">Clock</h3>
              <p className="text-lg font-semibold text-white">{new Date().toLocaleTimeString()}</p>
              <p className="text-xs text-mist-400">{new Date().toLocaleDateString()}</p>
            </div>
            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wider text-mist-400">Agents</h3>
              <ul className="mt-1 space-y-1">
                {agents
                  .filter((a) => a.id !== "general")
                  .map((agent) => (
                    <li key={agent.id} className="flex items-center gap-2 text-xs text-mist-300">
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${agent.available ? "bg-emerald-400" : "bg-ink-600"}`}
                      />
                      <span className="truncate">{agent.label}</span>
                    </li>
                  ))}
              </ul>
            </div>
          </div>
        </aside>
      </div>
    </section>
  );
}