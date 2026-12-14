import { useEffect, useState } from "react";
import { api, describeError } from "../api";
import type { McpServer, McpTool, ToolEvent } from "../types";

export default function McpPanel() {
  const [servers, setServers] = useState<McpServer[]>([]);
  const [tools, setTools] = useState<McpTool[]>([]);
  const [selected, setSelected] = useState<string>("");
  const [selectedTool, setSelectedTool] = useState<string>("");
  const [args, setArgs] = useState('{"expression": "(12 * 3) + 4"}');
  const [result, setResult] = useState<string | null>(null);
  const [ask, setAsk] = useState("What is the time, and what is (12 * 3) + 4?");
  const [askAnswer, setAskAnswer] = useState<string | null>(null);
  const [events, setEvents] = useState<ToolEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .mcpServers()
      .then((data) => {
        setServers(data.servers);
        if (data.servers[0]) setSelected(data.servers[0].name);
      })
      .catch((exc) => setError(describeError(exc, "Could not load MCP servers.")));
  }, []);

  const discover = async (server: string) => {
    setBusy(true);
    setError(null);
    try {
      const data = await api.mcpTools(server);
      setTools(data.tools);
      setSelectedTool(data.tools[0]?.name ?? "");
    } catch (exc) {
      setError(describeError(exc, "Tool discovery failed."));
    } finally {
      setBusy(false);
    }
  };

  const callTool = async () => {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const parsed = args.trim() ? (JSON.parse(args) as Record<string, unknown>) : {};
      const data = await api.mcpCall(selected, selectedTool, parsed);
      setResult(data.content.join("\n") || "(no text content)");
    } catch (exc) {
      setError(describeError(exc, "Tool call failed."));
    } finally {
      setBusy(false);
    }
  };

  const askMaya = async () => {
    setBusy(true);
    setError(null);
    setAskAnswer(null);
    setEvents([]);
    try {
      const data = await api.mcpAsk(ask);
      setAskAnswer(data.answer);
      setEvents(data.tool_events);
    } catch (exc) {
      setError(describeError(exc, "The tool-calling request failed."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">MCP servers</p>
        {servers.length === 0 && <p className="mt-2 text-xs text-mist-400">No server configured.</p>}
        <ul className="mt-2 space-y-2">
          {servers.map((server) => (
            <li key={server.name} className="rounded-lg border border-ink-800 bg-ink-900/60 px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm text-mist-200">{server.name}</p>
                <button
                  onClick={() => {
                    setSelected(server.name);
                    void discover(server.name);
                  }}
                  disabled={busy}
                  className="rounded border border-ink-700 px-2 py-1 text-[11px] text-mist-300 hover:border-maya-500/50 hover:text-maya-300"
                >
                  Discover tools
                </button>
              </div>
              <p className="mt-1 text-[11px] text-mist-400">{server.description}</p>
            </li>
          ))}
        </ul>
      </div>

      {tools.length > 0 && (
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">
            Tools on {selected}
          </p>
          <ul className="mt-2 space-y-1">
            {tools.map((tool) => (
              <li key={tool.name} className="rounded border border-ink-800 bg-ink-900/40 px-2.5 py-1.5">
                <p className="text-xs font-medium text-maya-300">{tool.name}</p>
                <p className="text-[11px] text-mist-400">{tool.description}</p>
              </li>
            ))}
          </ul>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <label className="text-[11px] uppercase tracking-wider text-mist-400" htmlFor="mcp-tool">
              Tool
            </label>
            <select
              id="mcp-tool"
              value={selectedTool}
              onChange={(event) => setSelectedTool(event.target.value)}
              className="rounded-lg border border-ink-700 bg-ink-850 px-2 py-1 text-xs text-mist-200 outline-none focus:border-maya-500"
            >
              {tools.map((tool) => (
                <option key={tool.name} value={tool.name}>
                  {tool.name}
                </option>
              ))}
            </select>
          </div>
          <label className="mt-2 block text-[11px] uppercase tracking-wider text-mist-400" htmlFor="mcp-args">
            Arguments (JSON)
          </label>
          <textarea
            id="mcp-args"
            value={args}
            onChange={(event) => setArgs(event.target.value)}
            rows={2}
            className="mt-1 w-full rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-2 font-mono text-xs text-mist-200 outline-none focus:border-maya-500"
          />
          <button
            onClick={() => void callTool()}
            disabled={busy || !selected || !selectedTool}
            className="mt-2 rounded-lg border border-ink-700 px-3 py-1.5 text-xs text-mist-200 hover:border-maya-500/50"
          >
            Call {selectedTool || "tool"}
          </button>
          {result && (
            <pre className="mt-2 overflow-x-auto rounded-lg border border-ink-800 bg-ink-950/80 p-2 text-xs text-mint-400">
              {result}
            </pre>
          )}
        </div>
      )}

      <div className="border-t border-ink-800 pt-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">
          Ask Maya with MCP tools (function calling)
        </p>
        <textarea
          value={ask}
          onChange={(event) => setAsk(event.target.value)}
          rows={2}
          className="mt-2 w-full rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-2 text-xs text-mist-200 outline-none focus:border-maya-500"
        />
        <button
          onClick={() => void askMaya()}
          disabled={busy}
          className="mt-2 rounded-lg bg-maya-500 px-3 py-1.5 text-xs font-semibold text-ink-950 hover:bg-maya-400 disabled:bg-ink-700 disabled:text-mist-400"
        >
          Run
        </button>
        {askAnswer && <p className="mt-3 whitespace-pre-wrap text-xs text-mist-200">{askAnswer}</p>}
        {events.length > 0 && (
          <ul className="mt-2 space-y-1">
            {events.map((event, index) => (
              <li key={`${event.tool}-${index}`} className="rounded border border-ink-800 px-2 py-1 text-[11px] text-mist-400">
                <span className={event.ok ? "text-mint-400" : "text-red-300"}>{event.tool}</span>{" "}
                ({JSON.stringify(event.arguments)}) → {JSON.stringify(event.result).slice(0, 180)}
              </li>
            ))}
          </ul>
        )}
      </div>

      {error && <p className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{error}</p>}
    </div>
  );
}
