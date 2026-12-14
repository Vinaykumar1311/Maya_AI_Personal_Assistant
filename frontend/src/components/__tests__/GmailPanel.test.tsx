import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import GmailPanel from "../GmailPanel";
import { api } from "../../api";

vi.mock("../../api", () => ({
  api: {
    googleStatus: vi.fn(),
    googleConnect: vi.fn(),
    googleDisconnect: vi.fn(),
    gmailMessages: vi.fn(),
    gmailMessage: vi.fn(),
    chat: vi.fn(),
  },
  describeError: (exc: unknown) => (exc instanceof Error ? exc.message : "Something went wrong."),
}));

const mockedApi = api as unknown as {
  googleStatus: ReturnType<typeof vi.fn>;
  googleConnect: ReturnType<typeof vi.fn>;
  googleDisconnect: ReturnType<typeof vi.fn>;
  gmailMessages: ReturnType<typeof vi.fn>;
  gmailMessage: ReturnType<typeof vi.fn>;
  chat: ReturnType<typeof vi.fn>;
};

describe("GmailPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows loading status initially", () => {
    mockedApi.googleStatus.mockReturnValue(new Promise(() => {}));
    render(<GmailPanel />);
    expect(screen.getByText(/Loading Google status/i)).toBeInTheDocument();
  });

  it("shows configured=false reason", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { gmail: { configured: false, connected: false, reason: "no creds", scopes: [] } },
    });
    render(<GmailPanel />);
    await waitFor(() => expect(screen.getByText("no creds")).toBeInTheDocument());
  });

  it("shows not connected state with connect button", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { gmail: { configured: true, connected: false, reason: "", scopes: [] } },
    });
    render(<GmailPanel />);
    await waitFor(() => expect(screen.getByText(/Gmail is not connected/i)).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /Connect Gmail/i })).toBeInTheDocument();
  });

  it("loads and shows empty state", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { gmail: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.gmailMessages.mockResolvedValue({ query: "", count: 0, emails: [] });
    render(<GmailPanel />);
    await waitFor(() => expect(screen.getByText(/No email in the inbox/i)).toBeInTheDocument());
  });

  it("loads and shows emails", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { gmail: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.gmailMessages.mockResolvedValue({
      query: "",
      count: 1,
      emails: [
        {
          id: "1",
          thread_id: "t1",
          sender: "Alice",
          sender_email: "a@x.com",
          subject: "Hello",
          received_at: "2026-01-01",
          snippet: "hi",
          preview: "preview text",
          body: "body",
          body_truncated: false,
          unread: true,
        },
      ],
    });
    render(<GmailPanel />);
    await waitFor(() => expect(screen.getByText("Hello")).toBeInTheDocument());
    expect(screen.getByText("Alice")).toBeInTheDocument();
  });

  it("search shows no match message", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { gmail: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.gmailMessages.mockResolvedValueOnce({ query: "", count: 0, emails: [] }).mockResolvedValueOnce({ query: "zzz", count: 0, emails: [] });
    render(<GmailPanel />);
    await waitFor(() => expect(screen.getByText(/No email in the inbox/i)).toBeInTheDocument());
    const input = screen.getByPlaceholderText(/Search email/i);
    fireEvent.change(input, { target: { value: "zzz" } });
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(screen.getByText(/No email matched that search/i)).toBeInTheDocument());
  });

  it("opens email detail", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { gmail: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.gmailMessages.mockResolvedValue({
      query: "",
      count: 1,
      emails: [
        {
          id: "1",
          thread_id: "t1",
          sender: "Alice",
          sender_email: "a@x.com",
          subject: "Hello",
          received_at: "2026-01-01",
          snippet: "hi",
          preview: "preview text",
          body: "body text",
          body_truncated: false,
          unread: false,
        },
      ],
    });
    mockedApi.gmailMessage.mockResolvedValue({
      email: {
        id: "1",
        thread_id: "t1",
        sender: "Alice",
        sender_email: "a@x.com",
        subject: "Hello",
        received_at: "2026-01-01",
        snippet: "hi",
        preview: "preview text",
        body: "detailed body",
        body_truncated: false,
        unread: false,
      },
    });
    render(<GmailPanel />);
    await waitFor(() => expect(screen.getByText("Hello")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Hello"));
    await waitFor(() => expect(screen.getByText("detailed body")).toBeInTheDocument());
    expect(screen.getByText(/Back to inbox/i)).toBeInTheDocument();
  });

  it("shows summary error", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { gmail: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.gmailMessages.mockResolvedValue({ query: "", count: 0, emails: [] });
    mockedApi.chat.mockRejectedValue(new Error("summary failed"));
    render(<GmailPanel />);
    await waitFor(() => expect(screen.getByText(/No email in the inbox/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Summarise/i }));
    await waitFor(() => expect(screen.getByText("summary failed")).toBeInTheDocument());
  });

  it("shows load error", async () => {
    mockedApi.googleStatus.mockResolvedValue({
      services: { gmail: { configured: true, connected: true, reason: "", scopes: [] } },
    });
    mockedApi.gmailMessages.mockRejectedValue(new Error("load failed"));
    render(<GmailPanel />);
    await waitFor(() => expect(screen.getByText("load failed")).toBeInTheDocument());
  });
});