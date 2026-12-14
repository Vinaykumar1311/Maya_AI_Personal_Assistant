import type { ReactNode } from "react";

/** Inline formatting: bold, code and links. No HTML is injected. */
function inline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let index = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    const key = `${keyPrefix}-${index++}`;
    if (token.startsWith("**")) {
      nodes.push(
        <strong key={key} className="font-semibold text-white">
          {token.slice(2, -2)}
        </strong>,
      );
    } else if (token.startsWith("`")) {
      nodes.push(
        <code key={key} className="rounded bg-ink-800 px-1.5 py-0.5 font-mono text-[0.85em] text-maya-300">
          {token.slice(1, -1)}
        </code>,
      );
    } else {
      const label = token.slice(1, token.indexOf("]"));
      const url = token.slice(token.indexOf("](") + 2, -1);
      nodes.push(
        <a
          key={key}
          href={url}
          target="_blank"
          rel="noreferrer"
          className="text-maya-400 underline decoration-maya-400/40 underline-offset-2 hover:text-maya-300"
        >
          {label}
        </a>,
      );
    }
    last = pattern.lastIndex;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

/** Minimal Markdown renderer for model answers: headings, lists, code, quotes. */
export default function Markdown({ text }: { text: string }) {
  const lines = (text ?? "").split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  let ordered = false;
  let code: string[] | null = null;

  const flushList = () => {
    if (!list.length) return;
    const key = `list-${blocks.length}`;
    const items = list.map((item, index) => (
      <li key={`${key}-${index}`} className="leading-relaxed">
        {inline(item, `${key}-${index}`)}
      </li>
    ));
    blocks.push(
      ordered ? (
        <ol key={key} className="ml-5 list-decimal space-y-1.5">
          {items}
        </ol>
      ) : (
        <ul key={key} className="ml-5 list-disc space-y-1.5">
          {items}
        </ul>
      ),
    );
    list = [];
  };

  for (const line of lines) {
    if (line.trim().startsWith("```")) {
      if (code === null) {
        flushList();
        code = [];
      } else {
        blocks.push(
          <pre
            key={`code-${blocks.length}`}
            className="overflow-x-auto rounded-lg border border-ink-700 bg-ink-950/80 p-3 text-xs text-mist-300"
          >
            <code>{code.join("\n")}</code>
          </pre>,
        );
        code = null;
      }
      continue;
    }
    if (code !== null) {
      code.push(line);
      continue;
    }
    const trimmed = line.trim();
    if (!trimmed) {
      flushList();
      continue;
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(trimmed);
    if (heading) {
      flushList();
      const level = heading[1].length;
      const size = level <= 2 ? "text-base" : "text-sm";
      blocks.push(
        <p key={`h-${blocks.length}`} className={`${size} font-semibold text-white`}>
          {inline(heading[2], `h-${blocks.length}`)}
        </p>,
      );
      continue;
    }
    const bullet = /^[-*]\s+(.*)$/.exec(trimmed);
    if (bullet) {
      if (ordered) flushList();
      ordered = false;
      list.push(bullet[1]);
      continue;
    }
    const numbered = /^\d+[.)]\s+(.*)$/.exec(trimmed);
    if (numbered) {
      if (!ordered) flushList();
      ordered = true;
      list.push(numbered[1]);
      continue;
    }
    flushList();
    blocks.push(
      <p key={`p-${blocks.length}`} className="leading-relaxed">
        {inline(trimmed, `p-${blocks.length}`)}
      </p>,
    );
  }
  if (code !== null) {
    blocks.push(
      <pre key={`code-${blocks.length}`} className="overflow-x-auto rounded-lg border border-ink-700 bg-ink-950/80 p-3 text-xs">
        <code>{code.join("\n")}</code>
      </pre>,
    );
  }
  flushList();

  return <div className="space-y-2.5 text-sm text-mist-200">{blocks}</div>;
}
