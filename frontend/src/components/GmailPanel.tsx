import { useEffect, useState } from "react";
import { api, describeError } from "../api";
import type { EmailRecord, GoogleServiceStatus } from "../types";

export default function GmailPanel() {
  const [status, setStatus] = useState<GoogleServiceStatus | null>(null);
  const [emails, setEmails] = useState<EmailRecord[]>([]);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<EmailRecord | null>(null);
  const [detail, setDetail] = useState<EmailRecord | null>(null);
  const [summary, setSummary] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadStatus = async () => {
    try {
      const data = await api.googleStatus();
      setStatus(data.services.gmail);
    } catch (exc) {
      setError(describeError(exc, "Could not load Google status."));
    }
  };

  const loadEmails = async (search = "") => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.gmailMessages(search, 15);
      setEmails(data.emails);
      if (data.emails.length === 0) setMessage(search ? "No email matched that search." : "No email in the inbox.");
      else setMessage(null);
    } catch (exc) {
      setError(describeError(exc, "Could not load email."));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void (async () => {
      await loadStatus();
    })();
  }, []);

  useEffect(() => {
    if (status?.connected) void loadEmails("");
  }, [status?.connected]);

  const connect = async () => {
    setBusy(true);
    setError(null);
    try {
      const data = await api.googleConnect("gmail");
      window.open(data.auth_url, "_blank", "noopener,noreferrer");
      setMessage("Finish the Google consent in the new tab, then click Refresh status.");
    } catch (exc) {
      setError(describeError(exc, "Could not start the connection."));
    } finally {
      setBusy(false);
    }
  };

  const disconnect = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.googleDisconnect("gmail");
      setStatus((prev) => (prev ? { ...prev, connected: false } : prev));
      setEmails([]);
      setSelected(null);
      setDetail(null);
      setSummary(null);
      setMessage("Gmail disconnected.");
    } catch (exc) {
      setError(describeError(exc, "Could not disconnect."));
    } finally {
      setBusy(false);
    }
  };

  const openDetail = async (email: EmailRecord) => {
    setSelected(email);
    setDetail(email);
    try {
      const data = await api.gmailMessage(email.id);
      setDetail(data.email);
    } catch (exc) {
      setError(describeError(exc, "Could not load that email."));
    }
  };

  const summarize = async () => {
    setBusy(true);
    setError(null);
    setSummary(null);
    try {
      const response = await api.chat({
        message: "Summarise my latest emails.",
        agent: "gmail",
        conversation_id: null,
      });
      setSummary(response.answer);
    } catch (exc) {
      setError(describeError(exc, "Could not summarise the emails."));
    } finally {
      setBusy(false);
    }
  };

  const runSearch = (event: React.FormEvent) => {
    event.preventDefault();
    void loadEmails(query.trim());
  };

  if (!status) {
    return <p className="text-xs text-mist-400">Loading Google status…</p>;
  }

  if (!status.configured) {
    return (
      <div className="space-y-3">
        <p className="text-xs text-red-300">{status.reason}</p>
        <p className="text-xs text-mist-400">
          Set GOOGLE_CREDENTIALS_FILE in the backend .env and restart the server.
        </p>
      </div>
    );
  }

  if (!status.connected) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-mist-200">Gmail is not connected.</p>
        <p className="text-xs text-mist-400">
          Maya can only read email. It never sends, replies, forwards or deletes.
        </p>
        <div className="flex gap-2">
          <button
            onClick={() => void connect()}
            disabled={busy}
            className="rounded-lg bg-maya-500 px-3 py-2 text-xs font-semibold text-ink-950 transition hover:bg-maya-400 disabled:bg-ink-700 disabled:text-mist-400"
          >
            {busy ? "Starting…" : "Connect Gmail"}
          </button>
          <button
            onClick={() => void loadStatus()}
            className="rounded-lg border border-ink-700 px-3 py-2 text-xs text-mist-300 hover:text-white"
          >
            Refresh status
          </button>
        </div>
        {message && <p className="rounded-lg bg-mint-400/10 px-3 py-2 text-xs text-mint-400">{message}</p>}
        {error && <p className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{error}</p>}
      </div>
    );
  }

  if (selected && detail) {
    return (
      <div className="space-y-3">
        <button
          onClick={() => {
            setSelected(null);
            setDetail(null);
          }}
          className="text-xs text-mist-400 hover:text-white"
        >
          ← Back to inbox
        </button>
        <div className="rounded-xl border border-ink-800 bg-ink-900/60 p-3">
          <p className="text-sm font-semibold text-white">{detail.subject}</p>
          <p className="mt-1 text-xs text-mist-400">
            {detail.sender}
            {detail.sender_email ? ` <${detail.sender_email}>` : ""}
          </p>
          <p className="text-[11px] text-mist-400">{detail.received_at}</p>
          {detail.unread && (
            <span className="mt-1 inline-block rounded-full bg-maya-500/20 px-2 py-0.5 text-[10px] text-maya-300">
              Unread
            </span>
          )}
          <div className="mt-3 whitespace-pre-wrap break-words text-xs leading-relaxed text-mist-200">
            {detail.body || detail.snippet || "(no readable text)"}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 text-xs text-mist-400">Connected. Read-only access.</p>
        <div className="flex gap-2">
          <button
            onClick={() => void summarize()}
            disabled={busy}
            className="rounded-lg bg-maya-500 px-3 py-2 text-xs font-semibold text-ink-950 transition hover:bg-maya-400 disabled:bg-ink-700 disabled:text-mist-400"
          >
            {busy ? "Working…" : "Summarise"}
          </button>
          <button
            onClick={() => void disconnect()}
            disabled={busy}
            className="rounded-lg border border-ink-700 px-3 py-2 text-xs text-mist-300 hover:text-white"
          >
            Disconnect
          </button>
        </div>
      </div>

      <form onSubmit={runSearch} className="flex gap-2">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search email (sender, keyword, date)"
          className="min-w-0 flex-1 rounded-lg border border-ink-700 bg-ink-900 px-3 py-2 text-xs text-mist-200 placeholder:text-mist-500 focus:border-maya-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-ink-700 px-3 py-2 text-xs text-mist-200 hover:bg-ink-600"
        >
          Search
        </button>
      </form>

      {message && <p className="rounded-lg bg-mint-400/10 px-3 py-2 text-xs text-mint-400">{message}</p>}
      {error && <p className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{error}</p>}

      {summary && (
        <div className="rounded-xl border border-ink-800 bg-ink-900/60 p-3">
          <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Summary</p>
          <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-mist-200">{summary}</p>
        </div>
      )}

      {loading ? (
        <p className="text-xs text-mist-400">Loading email…</p>
      ) : emails.length === 0 ? (
        <p className="text-xs text-mist-400">No email to show.</p>
      ) : (
        <ul className="space-y-2">
          {emails.map((email) => (
            <li
              key={email.id}
              className="cursor-pointer rounded-lg border border-ink-800 bg-ink-900/60 px-3 py-2 transition hover:border-maya-500/40"
              onClick={() => void openDetail(email)}
            >
              <div className="flex items-start justify-between gap-2">
                <p className="truncate text-sm text-mist-200">{email.subject}</p>
                {email.unread && (
                  <span className="shrink-0 rounded-full bg-maya-500/20 px-2 py-0.5 text-[10px] text-maya-300">
                    Unread
                  </span>
                )}
              </div>
              <p className="text-[11px] text-mist-400">{email.sender}</p>
              <p className="text-[11px] text-mist-400">{email.received_at}</p>
              <p className="mt-1 line-clamp-2 break-words text-xs text-mist-400">{email.preview}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
