import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import CalendarPanel from "../CalendarPanel";
import { api } from "../../api";

vi.mock("../../api", () => ({
  api: {
    googleStatus: vi.fn(),
    googleConnect: vi.fn(),
    googleDisconnect: vi.fn(),
    calendarToday: vi.fn(),
    calendarUpcoming: vi.fn(),
    calendarDraft: vi.fn(),
    calendarConfirm: vi.fn(),
    calendarCancel: vi.fn(),
  },
  describeError: (exc: unknown) => (exc instanceof Error ? exc.message : "Something went wrong."),
}));

const mockedApi = api as unknown as {
  googleStatus: ReturnType<typeof vi.fn>;
  googleConnect: ReturnType<typeof vi.fn>;
  googleDisconnect: ReturnType<typeof vi.fn>;
  calendarToday: ReturnType<typeof vi.fn>;
  calendarUpcoming: ReturnType<typeof vi.fn>;
  calendarDraft: ReturnType<typeof vi.fn>;
  calendarConfirm: ReturnType<typeof vi.fn>;
  calendarCancel: ReturnType<typeof vi.fn>;
};

describe("CalendarPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows loading status initially", () => {
    mockedApi.googleStatus.mockReturnValue(new Promise(() => {}));
    render(<CalendarPanel />);
    expect(screen.getByText(/Loading Google status/i)).toBeInTheDocument();
  });

  it("shows configured=false reason", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: false, connected: false, reason: "no creds", scopes: [] } },
    });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText("no creds")).toBeInTheDocument());
  });

  it("shows not connected state", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: false, reason: "", scopes: [] } },
    });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/Google Calendar is not connected/i)).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /Connect Calendar/i })).toBeInTheDocument();
  });

  it("loads events and shows empty states", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockResolvedValue({ timezone: "Asia/Kolkata", count: 0, events: [] });
    mockedApi.calendarUpcoming.mockResolvedValue({ timezone: "Asia/Kolkata", days: 7, count: 0, events: [] });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/No events today/i)).toBeInTheDocument());
    expect(screen.getByText(/No upcoming events/i)).toBeInTheDocument();
    expect(screen.getByText(/Asia\/Kolkata/i)).toBeInTheDocument();
  });

  it("shows upcoming events", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockResolvedValue({ timezone: "UTC", count: 0, events: [] });
    mockedApi.calendarUpcoming.mockResolvedValue({
      timezone: "UTC",
      days: 7,
      count: 1,
      events: [
        {
          id: "e1",
          title: "Team sync",
          start: "2026-12-15T10:00:00Z",
          end: "2026-12-15T10:30:00Z",
          all_day: false,
          location: "Room A",
          description: "desc",
          html_link: "https://example.com/e1",
          status: "confirmed",
        },
      ],
    });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText("Team sync")).toBeInTheDocument());
    expect(screen.getByText(/Room A/i)).toBeInTheDocument();
  });

  it("shows loading state", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockReturnValue(new Promise(() => {}));
    mockedApi.calendarUpcoming.mockReturnValue(new Promise(() => {}));
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/Loading calendar/i)).toBeInTheDocument());
  });

  it("shows load error", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockRejectedValue(new Error("cal load failed"));
    mockedApi.calendarUpcoming.mockResolvedValue({ timezone: "UTC", days: 7, count: 0, events: [] });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText("cal load failed")).toBeInTheDocument());
  });

  it("previews an event", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockResolvedValue({ timezone: "UTC", count: 0, events: [] });
    mockedApi.calendarUpcoming.mockResolvedValue({ timezone: "UTC", days: 7, count: 0, events: [] });
    mockedApi.calendarDraft.mockResolvedValue({
      answer: "Please confirm",
      requires_confirmation: true,
      pending_id: "p1",
      draft: { title: "Team sync", date: "2026-12-15", start_time: "10:00", end_time: "10:30", timezone: "UTC" },
      duplicate: false,
    });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/No events today/i)).toBeInTheDocument());
    const textarea = screen.getByPlaceholderText(/Schedule a meeting/i);
    fireEvent.change(textarea, { target: { value: "meet tomorrow 10am" } });
    fireEvent.click(screen.getByRole("button", { name: /Preview event/i }));
    await waitFor(() => expect(screen.getByText(/Please confirm/i)).toBeInTheDocument());
    expect(screen.getByText("Team sync")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Confirm and create/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Decline/i })).toBeInTheDocument();
  });

  it("confirms an event", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockResolvedValue({ timezone: "UTC", count: 0, events: [] });
    mockedApi.calendarUpcoming.mockResolvedValue({ timezone: "UTC", days: 7, count: 0, events: [] });
    mockedApi.calendarDraft.mockResolvedValue({
      answer: "Please confirm",
      requires_confirmation: true,
      pending_id: "p1",
      draft: { title: "Team sync", date: "2026-12-15", start_time: "10:00", end_time: "10:30", timezone: "UTC" },
      duplicate: false,
    });
    mockedApi.calendarConfirm.mockResolvedValue({
      answer: "Created",
      created: true,
      duplicate: false,
      expired: false,
      event: {
        id: "e2",
        title: "Team sync",
        start: "2026-12-15T10:00:00Z",
        end: "2026-12-15T10:30:00Z",
        all_day: false,
        location: "",
        description: "",
        html_link: "https://example.com/e2",
        status: "confirmed",
      },
    });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/No events today/i)).toBeInTheDocument());
    fireEvent.change(screen.getByPlaceholderText(/Schedule a meeting/i), { target: { value: "meet tomorrow 10am" } });
    fireEvent.click(screen.getByRole("button", { name: /Preview event/i }));
    await waitFor(() => expect(screen.getByText(/Please confirm/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Confirm and create/i }));
    await waitFor(() => expect(screen.getByText("Open in Google Calendar")).toBeInTheDocument());
    expect(screen.getByRole("link", { name: /Open in Google Calendar/i })).toBeInTheDocument();
  });

  it("declines an event", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockResolvedValue({ timezone: "UTC", count: 0, events: [] });
    mockedApi.calendarUpcoming.mockResolvedValue({ timezone: "UTC", days: 7, count: 0, events: [] });
    mockedApi.calendarDraft.mockResolvedValue({
      answer: "Please confirm",
      requires_confirmation: true,
      pending_id: "p1",
      draft: { title: "Team sync", date: "2026-12-15", start_time: "10:00", end_time: "10:30", timezone: "UTC" },
      duplicate: false,
    });
    mockedApi.calendarCancel.mockResolvedValue({ answer: "Cancelled.", cancelled: true, created: false });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/No events today/i)).toBeInTheDocument());
    fireEvent.change(screen.getByPlaceholderText(/Schedule a meeting/i), { target: { value: "meet tomorrow 10am" } });
    fireEvent.click(screen.getByRole("button", { name: /Preview event/i }));
    await waitFor(() => expect(screen.getByText(/Please confirm/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Decline/i }));
    await waitFor(() => expect(screen.getByText("Cancelled.")).toBeInTheDocument());
  });

  it("shows duplicate message on preview", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockResolvedValue({ timezone: "UTC", count: 0, events: [] });
    mockedApi.calendarUpcoming.mockResolvedValue({ timezone: "UTC", days: 7, count: 0, events: [] });
    mockedApi.calendarDraft.mockResolvedValue({
      answer: "Please confirm",
      requires_confirmation: true,
      pending_id: "p1",
      draft: { title: "Team sync", date: "2026-12-15", start_time: "10:00", end_time: "10:30", timezone: "UTC" },
      duplicate: true,
    });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/No events today/i)).toBeInTheDocument());
    fireEvent.change(screen.getByPlaceholderText(/Schedule a meeting/i), { target: { value: "meet tomorrow 10am" } });
    fireEvent.click(screen.getByRole("button", { name: /Preview event/i }));
    await waitFor(() => expect(screen.getByText(/That event is already on your calendar/i)).toBeInTheDocument());
  });

  it("shows expired on confirm", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockResolvedValue({ timezone: "UTC", count: 0, events: [] });
    mockedApi.calendarUpcoming.mockResolvedValue({ timezone: "UTC", days: 7, count: 0, events: [] });
    mockedApi.calendarDraft.mockResolvedValue({
      answer: "Please confirm",
      requires_confirmation: true,
      pending_id: "p1",
      draft: { title: "Team sync", date: "2026-12-15", start_time: "10:00", end_time: "10:30", timezone: "UTC" },
      duplicate: false,
    });
    mockedApi.calendarConfirm.mockResolvedValue({
      answer: "expired",
      created: false,
      duplicate: false,
      expired: true,
      event: null,
    });
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/No events today/i)).toBeInTheDocument());
    fireEvent.change(screen.getByPlaceholderText(/Schedule a meeting/i), { target: { value: "meet tomorrow 10am" } });
    fireEvent.click(screen.getByRole("button", { name: /Preview event/i }));
    await waitFor(() => expect(screen.getByText(/Please confirm/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Confirm and create/i }));
    await waitFor(() => expect(screen.getByText(/That confirmation expired/i)).toBeInTheDocument());
  });

  it("shows api error on preview", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { calendar: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.calendarToday.mockResolvedValue({ timezone: "UTC", count: 0, events: [] });
    mockedApi.calendarUpcoming.mockResolvedValue({ timezone: "UTC", days: 7, count: 0, events: [] });
    mockedApi.calendarDraft.mockRejectedValue(new Error("draft failed"));
    render(<CalendarPanel />);
    await waitFor(() => expect(screen.getByText(/No events today/i)).toBeInTheDocument());
    fireEvent.change(screen.getByPlaceholderText(/Schedule a meeting/i), { target: { value: "meet tomorrow 10am" } });
    fireEvent.click(screen.getByRole("button", { name: /Preview event/i }));
    await waitFor(() => expect(screen.getByText("draft failed")).toBeInTheDocument());
  });
});