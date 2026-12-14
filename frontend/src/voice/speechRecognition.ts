export type RecognitionHandlers = {
  onStart?: () => void;
  onResult: (transcript: string, isFinal: boolean) => void;
  onError: (code: string) => void;
  onEnd: () => void;
};

export function isRecognitionSupported(): boolean {
  const w = window as any;
  return !!(w.SpeechRecognition || w.webkitSpeechRecognition);
}

export function micErrorMessage(code: string): string {
  switch (code) {
    case "not-allowed":
    case "service-not-allowed":
      return "Microphone permission was denied. Allow microphone access in the browser, then try again.";
    case "audio-capture":
      return "No microphone was found. Connect a microphone, then try again.";
    case "network":
      return "Dictation could not reach a service. Type your message or try the microphone again.";
    case "no-speech":
      return "I did not hear anything. Tap the microphone and speak again.";
    case "aborted":
      return "Listening stopped.";
    default:
      return "The microphone did not work. Check the browser permission, or type your message.";
  }
}

export function createRecognition(handlers: RecognitionHandlers, lang = "en-US"): any | null {
  const w = window as any;
  const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
  if (!Ctor) return null;
  const rec = new Ctor();
  rec.continuous = false;
  rec.interimResults = true;
  rec.lang = lang;
  rec.onstart = () => handlers.onStart?.();
  rec.onresult = (event: any) => {
    let finalText = "";
    let interimText = "";
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const transcript = event.results[i][0].transcript;
      if (event.results[i].isFinal) finalText += transcript;
      else interimText += transcript;
    }
    if (interimText) handlers.onResult(interimText, false);
    if (finalText) handlers.onResult(finalText, true);
  };
  rec.onerror = (event: any) => handlers.onError(event?.error || "unknown");
  rec.onend = () => handlers.onEnd();
  return rec;
}