import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import ChatView from "../ChatView";

const baseProps = {
  messages: [],
  agents: [{ id: "general", label: "Maya (general)", available: true, description: "", reason: "" }],
  agentChoice: "auto",
  busy: false,
  banner: null,
  voiceStatus: "idle" as const,
  liveTranscript: "",
  voiceError: null,
  recognitionSupported: true,
  onAgentChange: vi.fn(),
  onSend: vi.fn(),
  onDismissBanner: vi.fn(),
  onMicClick: vi.fn(),
  onStopSpeaking: vi.fn(),
};

describe("ChatView voice", () => {
  it("renders microphone button enabled when recognition supported", () => {
    render(<ChatView {...baseProps} />);
    const mic = screen.getByRole("button", { name: /listen/i });
    expect(mic).not.toBeDisabled();
  });

  it("disables microphone button when recognition unsupported", () => {
    render(<ChatView {...baseProps} recognitionSupported={false} />);
    const mic = screen.getByRole("button", { name: /listen/i });
    expect(mic).toBeDisabled();
  });

  it("calls onMicClick when microphone button clicked", () => {
    render(<ChatView {...baseProps} />);
    fireEvent.click(screen.getByRole("button", { name: /listen/i }));
    expect(baseProps.onMicClick).toHaveBeenCalled();
  });

  it("shows live transcript while listening", () => {
    render(<ChatView {...baseProps} voiceStatus="listening" liveTranscript="hello world" />);
    expect(screen.getByText(/hearing: hello world/i)).toBeInTheDocument();
  });

  it("enables stop button only while speaking", () => {
    const { rerender } = render(<ChatView {...baseProps} voiceStatus="idle" />);
    expect(screen.getByRole("button", { name: /stop/i })).toBeDisabled();
    rerender(<ChatView {...baseProps} voiceStatus="speaking" />);
    expect(screen.getByRole("button", { name: /stop/i })).not.toBeDisabled();
  });

  it("calls onStopSpeaking when stop clicked", () => {
    render(<ChatView {...baseProps} voiceStatus="speaking" />);
    fireEvent.click(screen.getByRole("button", { name: /stop/i }));
    expect(baseProps.onStopSpeaking).toHaveBeenCalled();
  });

  it("shows voice error message", () => {
    render(<ChatView {...baseProps} voiceError="Permission denied" />);
    expect(screen.getByText(/permission denied/i)).toBeInTheDocument();
  });

  it("switches orb state to listening", () => {
    render(<ChatView {...baseProps} voiceStatus="listening" />);
    // presence-state label
    expect(screen.getByText("LISTENING")).toBeInTheDocument();
  });
});