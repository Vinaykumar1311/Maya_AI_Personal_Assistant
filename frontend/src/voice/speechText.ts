export function toSpeechText(markdown: string): string {
  let text = markdown || "";
  // Replace code blocks.
  text = text.replace(/```[\w+-]*\n?[\s\S]*?```/g, " Here is the code. ");
  // Links: keep label.
  text = text.replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1");
  text = text.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, "$1");
  text = text.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1");
  // URLs -> host.
  text = text.replace(/https?:\/\/[^\s)\]]+/g, (m) => {
    try {
      return new URL(m).hostname || "a website";
    } catch {
      return "a website";
    }
  });
  // Markdown formatting.
  text = text.replace(/^#{1,6}\s+(.*?)(?:\s*#+)?$/gm, "$1.");
  text = text.replace(/\*\*\*([^*]+)\*\*\*/g, "$1");
  text = text.replace(/\*\*([^*]+)\*\*/g, "$1");
  text = text.replace(/__([^_]+)__/g, "$1");
  text = text.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, "$1");
  text = text.replace(/(?<!_)_([^_\n]+)_(?!_)/g, "$1");
  text = text.replace(/`([^`]*)`/g, "$1");
  text = text.replace(/~~([^~]+)~~/g, "$1");
  text = text.replace(/^>\s?/gm, "");
  // Tables: flatten pipes.
  text = text.replace(/\|/g, " ");
  // Bullets: remove markers.
  text = text.replace(/^[-*+]\s+/gm, "");
  text = text.replace(/^\d+[.)]\s+/gm, "");
  // Remove emojis.
  text = text.replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu, " ");
  // Collapse whitespace.
  text = text.replace(/\s+/g, " ").trim();
  if (!text) return "";
  // Truncate.
  if (text.length > 900) {
    const cut = text.slice(0, 900);
    const boundary = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("! "), cut.lastIndexOf("? "));
    const trimmed = boundary >= 250 ? cut.slice(0, boundary + 1) : cut.replace(/\s+\S*$/, "") + ".";
    text = trimmed + " The rest is on your screen.";
  }
  return text;
}