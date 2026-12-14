import { useEffect, useState } from "react";
import { api, describeError } from "../api";
import type { CalendarEvent, GoogleServiceStatus } from "../types";

type Draft = {
  pending_id: string;
  draft: Record<string, string>;
  answer: string;
};

function formatTime(value: string): string {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function CalendarPanel() {
  const [status, setStatus] = useState<GoogleServiceStatus | null>(null);
  const [timezone, setTimezone] = useState("");
  const [todayEvents, setTodayEvents] = useState<CalendarEvent[]>([]);
  const [upcomingEvents, setUpcomingEvents] = useState<CalendarEvent[]>([]);
  const [request, setRequest] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [created, setCreated] = useState<CalendarEvent | null>(null);
  const [createdLink, setCreatedLink] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadStatus = async () => {
    try {
      const data = await api.googleStatus();
      setStatus(data.services.calendar);
    } catch (exc) {
      setError(describeError(exc, "Could not load Google status."));
    }
  };

  const loadEvents = async () => {
    setLoading(true);
    setError(null);
    try {
      const today = await api.calendarToday();
      const upcoming = await api.calendarUpcoming(7, 20);
      setTimezone(today.timezone || upcoming.timezone);
      setTodayEvents(today.events);
      setUpcomingEvents(upcoming.events);
    } catch (exc) {
      setError(describeError(exc, "Could not load the calendar."));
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
    if (status?.connected) void loadEvents();
  }, [status?.connected]);

  const connect = async () => {
    setBusy(true);
    setError(null);
    try {
      const data = await api.googleConnect("calendar");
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
      await api.googleDisconnect("calendar");
      setStatus((prev) => (prev ? { ...prev, connected: false } : prev));
      setTodayEvents([]);
      setUpcomingEvents([]);
      setDraft(null);
      setCreated(null);
      setMessage("Calendar disconnected.");
    } catch (exc) {
      setError(describeError(exc, "Could not disconnect."));
    } finally {
      setBusy(false);
    }
  };

  const preview = async () => {
    if (!request.trim()) return;
    setBusy(true);
    setError(null);
    setCreated(null);
    setCreatedLink("");
    try {
      const data = await api.calendarDraft(request.trim());
      setDraft({
        pending_id: data.pending_id,
        draft: data.draft as Record<string, string>,
        answer: data.answer,
      });
      if (data.duplicate) setMessage("That event is already on your calendar.");
    } catch (exc) {
      setError(describeError(exc, "Could not read the event details."));
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    if (!draft) return;
    setBusy(true);
    setError(null);
    try {
      const data = await api.calendarConfirm(draft.pending_id);
      if (data.created) {
        setCreated(data.event);
        setCreatedLink(data.event?.html_link ?? "");
        setMessage("Event created.");
        setDraft(null);
        setRequest("");
        await loadEvents();
      } else if (data.duplicate) {
        setMessage("That event is already on your calendar.");
        setDraft(null);
      } else if (data.expired) {
        setError("That confirmation expired. Please try again.");
        setDraft(null);
      } else {
        setMessage(data.answer);
      }
    } catch (exc) {
      setError(describeError(exc, "Could not create the event."));
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    if (!draft) return;
    setBusy(true);
    setError(null);
    try {
      const data = await api.calendarCancel(draft.pending_id);
      setMessage(data.answer || "No event was created.");
      setDraft(null);
    } catch (exc) {
      setError(describeError(exc, "Could not cancel the request."));
    } finally {
      setBusy(false);
    }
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
        <p className="text-sm text-mist-200">Google Calendar is not connected.</p>
        <p className="text-xs text-mist-400">
          Maya can read your schedule and create events after you confirm. It cannot delete or change an event.
        </p>
        <div className="flex gap-2">
          <button
            onClick={() => void connect()}
            disabled={busy}
            className="rounded-lg bg-maya-500 px-3 py-2 text-xs font-semibold text-ink-950 transition hover:bg-maya-400 disabled:bg-ink-700 disabled:text-mist-400"
          >
            {busy ? "Starting…" : "Connect Calendar"}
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

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs text-mist-400">Connected. Timezone: {timezone || "UTC"}.</p>
        </div>
        <button
          onClick={() => void disconnect()}
          disabled={busy}
          className="rounded-lg border border-ink-700 px-3 py-2 text-xs text-mist-300 hover:text-white"
        >
          Disconnect
        </button>
      </div>

      {message && <p className="rounded-lg bg-mint-400/10 px-3 py-2 text-xs text-mint-400">{message}</p>}
      {error && <p className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{error}</p>}

      {created && (
        <div className="rounded-xl border border-mint-400/30 bg-mint-400/5 p-3">
          <p className="text-sm font-semibold text-mint-400">Event created</p>
          <p className="mt-1 break-words text-xs text-mist-200">{created.title}</p>
          <p className="break-words text-xs text-mist-400">
            {formatTime(created.start)}
            {created.end ? ` – ${formatTime(created.end)}` : ""}
          </p>
          {created.location && <p className="break-words text-xs text-mist-400">{created.location}</p>}
          {createdLink && (
            <a
              href={createdLink}
              target="_blank"
              rel="noreferrer"
              className="mt-2 inline-block text-xs text-maya-300 hover:text-maya-200"
            >
              Open in Google Calendar
            </a>
          )}
        </div>
      )}

      <div className="rounded-xl border border-ink-800 bg-ink-900/60 p-3">
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">
          Create an event
        </p>
        <textarea
          value={request}
          onChange={(e) => setRequest(e.target.value)}
          placeholder="e.g. Schedule a meeting with my team next Monday at 9 AM for one hour"
          rows={3}
          className="mt-2 w-full rounded-lg border border-ink-700 bg-ink-900 px-3 py-2 text-xs text-mist-200 placeholder:text-mist-500 focus:border-maya-500 focus:outline-none"
        />
        <button
          onClick={() => void preview()}
          disabled={busy || !request.trim()}
          className="mt-2 rounded-lg bg-maya-500 px-3 py-2 text-xs font-semibold text-ink-950 transition hover:bg-maya-400 disabled:bg-ink-700 disabled:text-mist-400"
        >
          {busy ? "Working…" : "Preview event"}
        </button>

        {draft && (
          <div className="mt-3 rounded-lg border border-ink-700 bg-ink-900/60 p-3">
            <p className="text-xs font-semibold text-white">Please confirm</p>
            <dl className="mt-2 space-y-1 text-xs text-mist-200">
              <div className="flex gap-2">
                <dt className="shrink-0 text-mist-400">Title</dt>
                <dd className="min-w-0 break-words">{draft.draft.title || "(no title)"}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="shrink-0 text-mist-400">Date</dt>
                <dd className="min-w-0 break-words">{draft.draft.date}</dd>
              </div>
              <div className="flex gap-2">
                <dt className="shrink-0 text-mist-400">Time</dt>
                <dd className="min-w-0 break-words">
                  {draft.draft.start_time}–{draft.draft.end_time} ({draft.draft.timezone})
                </dd>
              </div>
              {draft.draft.location && (
                <div className="flex gap-2">
                  <dt className="shrink-0 text-mist-400">Location</dt>
                  <dd className="min-w-0 break-words">{draft.draft.location}</dd>
                </div>
              )}
              {draft.draft.description && (
                <div className="flex gap-2">
                  <dt className="shrink-0 text-mist-400">Description</dt>
                  <dd className="min-w-0 break-words">{draft.draft.description}</dd>
                </div>
              )}
            </dl>
            <div className="mt-3 flex gap-2">
              <button
                onClick={() => void confirm()}
                disabled={busy}
                className="rounded-lg bg-maya-500 px-3 py-2 text-xs font-semibold text-ink-950 transition hover:bg-maya-400 disabled:bg-ink-700 disabled:text-mist-400"
              >
                {busy ? "Creating…" : "Confirm and create"}
              </button>
              <button
                onClick={() => void cancel()}
                disabled={busy}
                className="rounded-lg border border-ink-700 px-3 py-2 text-xs text-mist-300 hover:text-white"
              >
                Decline
              </button>
            </div>
          </div>
        )}
      </div>

      {loading ? (
        <p className="text-xs text-mist-400">Loading calendar…</p>
      ) : (
        <>
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">
              Today
            </p>
            {todayEvents.length === 0 ? (
              <p className="mt-2 text-xs text-mist-400">No events today.</p>
            ) : (
              <ul className="mt-2 space-y-2">
                {todayEvents.map((event) => (
                  <li key={event.id} className="rounded-lg border border-ink-800 bg-ink-900/60 px-3 py-2">
                    <p className="break-words text-sm text-mist-200">{event.title}</p>
                    <p className="break-words text-[11px] text-mist-400">
                      {event.all_day ? "All day" : `${formatTime(event.start)} – ${formatTime(event.end)}`}
                      {event.location ? ` · ${event.location}` : ""}
                    </p>
                    {event.description && <p className="mt-1 break-words text-xs text-mist-400">{event.description}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">
              Upcoming (7 days)
            </p>
            {upcomingEvents.length === 0 ? (
              <p className="mt-2 text-xs text-mist-400">No upcoming events.</p>
            ) : (
              <ul className="mt-2 space-y-2">
                {upcomingEvents.map((event) => (
                  <li key={event.id} className="rounded-lg border border-ink-800 bg-ink-900/60 px-3 py-2">
                    <p className="break-words text-sm text-mist-200">{event.title}</p>
                    <p className="break-words text-[11px] text-mist-400">
                      {formatTime(event.start)}
                      {event.location ? ` · ${event.location}` : ""}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </div>
  );
}
