import type { ReactNode } from "react";

export type DrawerTab = "documents" | "gmail" | "calendar" | "mcp" | "workflow" | "settings" | "voice";

const TABS: { id: DrawerTab; label: string }[] = [
  { id: "documents", label: "Documents" },
  { id: "gmail", label: "Gmail" },
  { id: "calendar", label: "Calendar" },
  { id: "mcp", label: "MCP tools" },
  { id: "workflow", label: "Game workflow" },
  { id: "settings", label: "Settings" },
  { id: "voice", label: "Voice" },
];

type Props = {
  tab: DrawerTab;
  onTab: (tab: DrawerTab) => void;
  onClose: () => void;
  children: ReactNode;
};

export default function Drawer({ tab, onTab, onClose, children }: Props) {
  return (
    <aside className="flex h-full w-full max-w-md shrink-0 flex-col border-l border-cyan-400/15 bg-ink-950/90 shadow-2xl shadow-black/50 backdrop-blur">
      <div className="flex items-center justify-between border-b border-ink-800 px-4 py-3">
        <div className="flex flex-wrap gap-1">
          {TABS.map((item) => (
            <button
              key={item.id}
              onClick={() => onTab(item.id)}
              className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition ${
                tab === item.id ? "bg-cyan-400/20 text-cyan-300" : "text-mist-400 hover:text-mist-200"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
        <button onClick={onClose} className="px-1.5 text-sm text-mist-400 hover:text-white" title="Close panel">
          ✕
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">{children}</div>
    </aside>
  );
}
