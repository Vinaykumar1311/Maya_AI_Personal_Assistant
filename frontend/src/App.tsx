import { useCallback, useEffect, useState } from "react";
import { useVoiceController } from "./voice/useVoiceController";
import { toSpeechText } from "./voice/speechText";
import { api, ApiError, describeError } from "./api";
import CalendarPanel from "./components/CalendarPanel";
import VoiceSettingsPanel from "./components/VoiceSettingsPanel";
import ChatView from "./components/ChatView";
import DocumentPanel from "./components/DocumentPanel";
import GmailPanel from "./components/GmailPanel";
import Drawer, { type DrawerTab } from "./components/Drawer";
import McpPanel from "./components/McpPanel";
import SettingsPanel from "./components/SettingsPanel";
import Sidebar from "./components/Sidebar";
import WorkflowPanel from "./components/WorkflowPanel";
import type { ChatResponse, Conversation, Message, SettingsResponse, StoredMessage } from "./types";

let localId = 0;
const nextId = () => `local-${++localId}`;

function fromStored(row: StoredMessage): Message {
  return {
    id: `stored-${row.id}`,
    role: row.role === "user" ? "user" : "assistant",
    content: row.content,
    agent: row.agent || "general",
    createdAt: row.created_at,
  };
}

export default function App() {
  const [settings, setSettings] = useState<SettingsResponse | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [agentChoice, setAgentChoice] = useState("auto");
  const [drawer, setDrawer] = useState<DrawerTab | null>(null);
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);
  const [lastInputWasVoice, setLastInputWasVoice] = useState(false);

  const voice = useVoiceController({
    onSubmit: (text) => {
      setLastInputWasVoice(true);
      void send(text);
    },
  });

  const refreshSettings = useCallback(async () => {
    try {
      const data = await api.settings();
      setSettings(data);
      if (!data.providers.gemini) {
        setBanner("GEMINI_API_KEY is not set. The agents need it. Add the key to .env and restart the backend.");
      }
    } catch (exc) {
      setBanner(describeError(exc));
    }
  }, []);

  const refreshConversations = useCallback(async () => {
    try {
      const data = await api.conversations();
      setConversations(data.conversations);
    } catch {
      /* the chat error banner already reports backend problems */
    }
  }, []);

  useEffect(() => {
    void refreshSettings();
    void refreshConversations();
  }, [refreshSettings, refreshConversations]);

  const openConversation = async (id: string) => {
    setActiveId(id);
    setDrawer(null);
    try {
      const data = await api.messages(id);
      setMessages(data.messages.map(fromStored));
    } catch (exc) {
      setBanner(describeError(exc));
    }
  };

  const newChat = () => {
    setActiveId(null);
    setMessages([]);
    setDrawer(null);
  };

  const deleteConversation = async (id: string) => {
    try {
      await api.deleteConversation(id);
      if (id === activeId) newChat();
      await refreshConversations();
    } catch (exc) {
      setBanner(describeError(exc));
    }
  };

  const send = async (text: string) => {
    if (busy) return;
    setBusy(true);
    setBanner(null);
    setMessages((prev) => [
      ...prev,
      { id: nextId(), role: "user", content: text, createdAt: new Date().toISOString() },
    ]);
    try {
      const response: ChatResponse = await api.chat({
        message: text,
        agent: agentChoice === "auto" ? null : agentChoice,
        conversation_id: activeId,
      });
      setActiveId(response.conversation_id);
      setMessages((prev) => [
        ...prev,
        {
          id: nextId(),
          role: "assistant",
          content: response.answer,
          agent: response.agent,
          agentLabel: response.agent_label,
          routing: response.routing,
          sources: response.sources,
          metadata: response.metadata,
          latencyMs: response.latency_ms,
          error: response.error,
          createdAt: new Date().toISOString(),
        },
      ]);
      if (response.error) setBanner(response.error.message);
      void refreshConversations();
    } catch (exc) {
      const message = describeError(exc);
      setMessages((prev) => [
        ...prev,
        {
          id: nextId(),
          role: "assistant",
          content: "The request could not be completed.",
          agent: "general",
          error: { kind: exc instanceof ApiError ? exc.kind : "error", message },
          createdAt: new Date().toISOString(),
        },
      ]);
      setBanner(message);
    } finally {
      setBusy(false);
    }
  };

  const agents = settings?.agents ?? [];
  const modelLabel = settings?.llm.find((entry) => entry.configured)?.model ?? "no model";

  useEffect(() => {
    if (busy || !lastInputWasVoice) return;
    const last = [...messages].reverse().find((m) => m.role === "assistant");
    if (!last) {
      voice.resetError();
      setLastInputWasVoice(false);
      return;
    }
    if (last.error) {
      voice.resetError();
      setLastInputWasVoice(false);
      return;
    }
    const spoken = toSpeechText(last.content);
    if (!spoken) {
      voice.resetError();
      setLastInputWasVoice(false);
      return;
    }
    voice.speakResponse(spoken);
    setLastInputWasVoice(false);
  }, [busy, messages, lastInputWasVoice, voice]);

  const openDrawer = (tab: DrawerTab) => setDrawer((current) => (current === tab ? null : tab));

  return (
    <div className="flex h-screen overflow-hidden bg-ink-950" style={{background:"radial-gradient(900px 520px at 85% -10%, rgba(124, 58, 237, 0.28) 0%, transparent 60%), radial-gradient(1000px 620px at 8% -12%, rgba(34, 211, 238, 0.22) 0%, transparent 55%), linear-gradient(180deg, #05070f 0%, #04060d 60%)"}}>
      <Sidebar
        conversations={conversations}
        activeId={activeId}
        agents={agents}
        onSelect={(id) => void openConversation(id)}
        onNew={newChat}
        onDelete={(id) => void deleteConversation(id)}
      />

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-cyan-400/15 bg-ink-950/60 px-4 py-2.5 sm:px-5 backdrop-blur">
          <div className="flex items-center gap-2 md:hidden">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br from-maya-500 to-mint-400 text-xs font-bold text-ink-950">
              M
            </div>
            <span className="text-sm font-semibold text-white">Maya</span>
          </div>
          <div className="hidden items-center gap-2 md:flex">
            <span className="rounded-full border border-ink-700 px-2 py-0.5 text-[11px] text-mist-400">{modelLabel}</span>
            <span className="rounded-full border border-ink-700 px-2 py-0.5 text-[11px] text-mist-400">
              {agents.filter((agent) => agent.available).length}/{agents.length} agents ready
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {(
              [
                ["documents", "Documents"],
                ["gmail", "Gmail"],
                ["calendar", "Calendar"],
                ["mcp", "MCP"],
                ["workflow", "Game crew"],
                ["settings", "Settings"],
              ] as [DrawerTab, string][]
            ).map(([tab, label]) => (
              <button
                key={tab}
                onClick={() => openDrawer(tab)}
                className={`rounded-lg px-2.5 py-1.5 text-xs transition ${
                  drawer === tab
                    ? "bg-cyan-400/20 text-cyan-300"
                    : "text-mist-300 hover:bg-ink-800 hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </header>

        <ChatView
          messages={messages}
          agents={agents}
          agentChoice={agentChoice}
          busy={busy}
          banner={banner}
          voiceStatus={voice.state}
          liveTranscript={voice.transcript}
          voiceError={voice.error}
          recognitionSupported={voice.recognitionSupported}
          onAgentChange={setAgentChoice}
          onSend={(text) => void send(text)}
          onDismissBanner={() => setBanner(null)}
          onMicClick={voice.toggleMic}
          onStopSpeaking={voice.stopSpeaking}
        />
      </main>

      {drawer && (
        <div className="fixed inset-0 z-20 bg-black/60 lg:hidden" onClick={() => setDrawer(null)} aria-hidden />
      )}
      {drawer && (
        <div className="fixed right-0 top-0 z-30 h-full w-full max-w-md lg:static lg:z-auto lg:h-auto lg:w-auto">
          <Drawer tab={drawer} onTab={setDrawer} onClose={() => setDrawer(null)}>
            {drawer === "documents" && <DocumentPanel />}
            {drawer === "gmail" && <GmailPanel />}
            {drawer === "calendar" && <CalendarPanel />}
            {drawer === "mcp" && <McpPanel />}
            {drawer === "workflow" && <WorkflowPanel />}
            {drawer === "settings" && <SettingsPanel settings={settings} onRefresh={() => void refreshSettings()} />}
            {drawer === "voice" && <VoiceSettingsPanel settings={voice.settings} />}
          </Drawer>
        </div>
      )}
    </div>
  );
}
