import { useEffect, useState } from "react";
import { api, describeError } from "../api";
import type { GameWorkflowResult } from "../types";

type Tab = "design" | "code" | "qa";

export default function WorkflowPanel() {
  const [available, setAvailable] = useState<boolean | null>(null);
  const [reason, setReason] = useState("");
  const [idea, setIdea] = useState("A simple snake game with a score and game over screen");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<GameWorkflowResult | null>(null);
  const [tab, setTab] = useState<Tab>("design");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .workflowStatus()
      .then((data) => {
        setAvailable(data.available);
        setReason(data.reason);
      })
      .catch(() => {
        setAvailable(false);
        setReason("The backend did not answer.");
      });
  }, []);

  const run = async () => {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const data = await api.runGameWorkflow(idea);
      setResult(data);
      setTab("design");
    } catch (exc) {
      setError(describeError(exc, "The workflow failed."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-ink-800 bg-ink-900/60 p-3 text-xs text-mist-300">
        <p className="font-medium text-white">CrewAI: Designer → Developer → QA</p>
        <p className="mt-1 text-mist-400">
          Three roles work in sequence and write `design.md`, `game.py` and `qa_report.md` to the workspace. The
          generated code is saved, not executed.
        </p>
        {available === false && <p className="mt-2 text-amber-soft">{reason}</p>}
      </div>

      <textarea
        value={idea}
        onChange={(event) => setIdea(event.target.value)}
        rows={3}
        className="w-full rounded-lg border border-ink-700 bg-ink-950/70 px-2.5 py-2 text-xs text-mist-200 outline-none focus:border-maya-500"
      />
      <button
        onClick={() => void run()}
        disabled={busy || available === false || !idea.trim()}
        className="rounded-lg bg-maya-500 px-3 py-2 text-xs font-semibold text-ink-950 hover:bg-maya-400 disabled:bg-ink-700 disabled:text-mist-400"
      >
        {busy ? "Running the crew… (1–3 min)" : "Run workflow"}
      </button>

      {error && <p className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{error}</p>}

      {result && (
        <div className="space-y-3">
          <p className="text-[11px] text-mist-400">
            Saved in <span className="text-mist-300">{result.output_dir}</span>. {result.note}
          </p>
          <div className="flex gap-1">
            {(["design", "code", "qa"] as Tab[]).map((item) => (
              <button
                key={item}
                onClick={() => setTab(item)}
                className={`rounded px-2 py-1 text-[11px] ${
                  tab === item ? "bg-ink-700 text-white" : "text-mist-400 hover:text-mist-200"
                }`}
              >
                {item === "qa" ? "QA report" : item === "code" ? "game.py" : "design.md"}
              </button>
            ))}
          </div>
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border border-ink-800 bg-ink-950/80 p-3 text-[11px] text-mist-300">
            {tab === "design" ? result.design : tab === "code" ? result.code : result.qa_report}
          </pre>
        </div>
      )}
    </div>
  );
}
