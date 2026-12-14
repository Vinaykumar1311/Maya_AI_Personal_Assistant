import { useCallback, useEffect, useRef, useState } from "react";
import { createRecognition, isRecognitionSupported, micErrorMessage } from "./speechRecognition";
import { speak, stopSpeaking as cancelSpeech } from "./speechSynthesis";
import { useVoiceSettings } from "./useVoiceSettings";

export type VoiceState = "idle" | "listening" | "processing" | "speaking" | "error";

export function useVoiceController({ onSubmit }: { onSubmit: (text: string) => void }) {
  const settings = useVoiceSettings();
  const [state, setState] = useState<VoiceState>("idle");
  const [transcript, setTranscript] = useState("");
  const [error, setError] = useState<string | null>(null);

  const sessionIdRef = useRef(0);
  const speakSessionRef = useRef(0);
  const recognitionRef = useRef<any>(null);
  const submittedRef = useRef<number>(0);

  const stopSpeaking = useCallback(() => {
    speakSessionRef.current += 1;
    cancelSpeech();
    setState((prev) => (prev === "speaking" ? "idle" : prev));
  }, []);

  const startListening = useCallback(() => {
    if (state === "listening" || state === "processing") return;
    if (state === "speaking") {
      speakSessionRef.current += 1;
      stopSpeaking();
    }
    if (!isRecognitionSupported()) {
      setError("Speech recognition is not supported in this browser.");
      setState("error");
      return;
    }
    const sid = ++sessionIdRef.current;
    setError(null);
    setTranscript("");
    submittedRef.current = 0;
    setState("listening");

    const rec = createRecognition(
      {
        onStart: () => {
          if (sessionIdRef.current !== sid) return;
          setState("listening");
        },
        onResult: (text, isFinal) => {
          if (sessionIdRef.current !== sid) return;
          setTranscript(text);
          if (isFinal && text.trim()) {
            if (submittedRef.current === sid) return;
            submittedRef.current = sid;
            setState("processing");
            recognitionRef.current?.stop?.();
            onSubmit(text.trim());
          }
        },
        onError: (code) => {
          if (sessionIdRef.current !== sid) return;
          setError(micErrorMessage(code));
          setState("error");
        },
        onEnd: () => {
          if (sessionIdRef.current !== sid) return;
          setState((prev) => (prev === "listening" ? "idle" : prev));
        },
      },
      "en-US",
    );
    recognitionRef.current = rec;
    if (!rec) {
      setError("Speech recognition is not supported in this browser.");
      setState("error");
      return;
    }
    try {
      rec.start();
    } catch {
      setError("Could not start the microphone.");
      setState("error");
    }
  }, [state, onSubmit]);

  const stopListening = useCallback(() => {
    recognitionRef.current?.stop?.();
    recognitionRef.current = null;
    setState((prev) => (prev === "listening" ? "idle" : prev));
  }, []);

  const toggleMic = useCallback(() => {
    if (state === "listening") stopListening();
    else startListening();
  }, [state, startListening, stopListening]);

  const speakResponse = useCallback(
    (text: string) => {
      if (!text) {
        setState("idle");
        return;
      }
      const speakSid = ++speakSessionRef.current;
      setState("speaking");
      speak(text, settings.settings, {
        onstart: () => {
          if (speakSessionRef.current !== speakSid) return;
          setState("speaking");
        },
        onend: () => {
          if (speakSessionRef.current !== speakSid) return;
          setState("idle");
        },
        onerror: (err) => {
          if (speakSessionRef.current !== speakSid) return;
          setError(err || "Speech synthesis failed.");
          setState("error");
        },
      });
    },
    [settings.settings],
  );

  const resetError = useCallback(() => {
    setError(null);
    setState("idle");
  }, []);

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop?.();
      cancelSpeech();
    };
  }, []);

  return {
    state,
    transcript,
    error,
    startListening,
    stopListening,
    stopSpeaking,
    toggleMic,
    speakResponse,
    resetError,
    settings,
    recognitionSupported: isRecognitionSupported(),
  };
}