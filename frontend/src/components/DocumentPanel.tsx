import { useEffect, useRef, useState } from "react";
import { api, describeError } from "../api";
import type { DocumentRecord } from "../types";

export default function DocumentPanel() {
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [embeddingModel, setEmbeddingModel] = useState("");
  const [chunks, setChunks] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement | null>(null);

  const load = async () => {
    try {
      const data = await api.documents();
      setDocuments(data.documents);
      setEmbeddingModel(data.embedding_model);
      setChunks(data.chunks_indexed);
    } catch (exc) {
      setError(describeError(exc, "Could not load documents."));
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const upload = async (file: File) => {
    setBusy(true);
    setError(null);
    setMessage("Indexing. The embedding model may download on the first run.");
    try {
      const result = await api.uploadDocument(file);
      setMessage(`Indexed ${result.document.filename}: ${result.document.pages} pages, ${result.document.chunks} chunks.`);
      await load();
    } catch (exc) {
      setMessage(null);
      setError(describeError(exc, "Upload failed."));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    try {
      await api.deleteDocument(id);
      await load();
      setMessage("Document removed.");
    } catch (exc) {
      setError(describeError(exc, "Delete failed."));
    }
  };

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-dashed border-ink-700 bg-ink-900/50 p-4">
        <p className="text-sm font-medium text-white">Upload a PDF</p>
        <p className="mt-1 text-xs text-mist-400">
          Text is extracted with pypdf, split into chunks, embedded with{" "}
          <span className="text-mist-300">{embeddingModel || "Hugging Face embeddings"}</span> and stored in Chroma.
        </p>
        <input
          ref={input}
          type="file"
          accept="application/pdf"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) void upload(file);
            event.target.value = "";
          }}
        />
        <button
          onClick={() => input.current?.click()}
          disabled={busy}
          className="mt-3 rounded-lg bg-maya-500 px-3 py-2 text-xs font-semibold text-ink-950 transition hover:bg-maya-400 disabled:bg-ink-700 disabled:text-mist-400"
        >
          {busy ? "Indexing…" : "Choose PDF"}
        </button>
      </div>

      {message && <p className="rounded-lg bg-mint-400/10 px-3 py-2 text-xs text-mint-400">{message}</p>}
      {error && <p className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{error}</p>}

      <div>
        <div className="flex items-baseline justify-between">
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Indexed documents</p>
          <p className="text-[11px] text-mist-400">{chunks} chunks</p>
        </div>
        {documents.length === 0 ? (
          <p className="mt-2 text-xs text-mist-400">No document yet.</p>
        ) : (
          <ul className="mt-2 space-y-2">
            {documents.map((document) => (
              <li
                key={document.id}
                className="flex items-center justify-between gap-3 rounded-lg border border-ink-800 bg-ink-900/60 px-3 py-2"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm text-mist-200">{document.filename}</p>
                  <p className="text-[11px] text-mist-400">
                    {document.pages} pages · {document.chunks} chunks
                  </p>
                </div>
                <button
                  onClick={() => void remove(document.id)}
                  className="shrink-0 text-xs text-mist-400 hover:text-red-300"
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <p className="text-[11px] text-mist-400">
        Then ask in chat: “Summarise this PDF” or “What does the document say about …”. The Document agent answers
        from the indexed chunks and cites page numbers.
      </p>
    </div>
  );
}
