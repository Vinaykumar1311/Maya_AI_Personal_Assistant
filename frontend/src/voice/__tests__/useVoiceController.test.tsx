import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, act } from "@testing-library/react";
import { useVoiceController } from "../useVoiceController";

class FakeRecognition {
  continuous = false;
  interimResults = false;
  lang = "en-US";
  onstart: (() => void) | null = null;
  onresult: ((e: any) => void) | null = null;
  onerror: ((e: any) => void) | null = null;
  onend: (() => void) | null = null;
  start = vi.fn(() => {
    setTimeout(() => this.onstart?.(), 0);
  });
  stop = vi.fn(() => {
    setTimeout(() => this.onend?.(), 0);
  });
  emitResult(text: string, isFinal: boolean) {
    this.onresult?.({
      resultIndex: 0,
      results: [{ 0: { transcript: text }, isFinal }],
    });
  }
  emitEnd() {
    this.onend?.();
  }
}

let latest: FakeRecognition | null = null;

beforeEach(() => {
  latest = null;
  (window as any).SpeechRecognition = function () {
    latest = new FakeRecognition();
    return latest as any;
  };
  (window as any).webkitSpeechRecognition = (window as any).SpeechRecognition;
});

describe("useVoiceController", () => {
  it("starts in idle", () => {
    const onSubmit = vi.fn();
    const { result } = renderHook(() => useVoiceController({ onSubmit }));
    expect(result.current.state).toBe("idle");
  });

  it("transitions idle -> listening on toggleMic", async () => {
    const onSubmit = vi.fn();
    const { result } = renderHook(() => useVoiceController({ onSubmit }));
    act(() => {
      result.current.toggleMic();
    });
    await act(async () => {
      await new Promise((r) => setTimeout(r, 10));
    });
    expect(result.current.state).toBe("listening");
  });

  it("submits final transcript once", async () => {
    const onSubmit = vi.fn();
    const { result } = renderHook(() => useVoiceController({ onSubmit }));
    act(() => {
      result.current.toggleMic();
    });
    await act(async () => {
      await new Promise((r) => setTimeout(r, 10));
    });
    act(() => {
      latest?.emitResult("hello", true);
    });
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith("hello");
  });

  it("prevents duplicate submission on repeated final", async () => {
    const onSubmit = vi.fn();
    const { result } = renderHook(() => useVoiceController({ onSubmit }));
    act(() => {
      result.current.toggleMic();
    });
    await act(async () => {
      await new Promise((r) => setTimeout(r, 10));
    });
    act(() => {
      latest?.emitResult("hello", true);
      latest?.emitResult("hello", true);
    });
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });
});