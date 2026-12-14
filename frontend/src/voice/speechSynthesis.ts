export type VoiceSettings = {
  voiceName: string;
  rate: number;
  pitch: number;
  volume: number;
  lang: string;
};

export type SpeakCallbacks = {
  onstart?: () => void;
  onend?: () => void;
  onerror?: (error: string) => void;
  onboundary?: (event: SpeechSynthesisEvent) => void;
};

const KEY = "mayaVoiceSettings";
const FEMALE_HINTS = [
  "zira", "jenny", "aria", "helena", "samantha", "karen", "moira", "fiona",
  "victoria", "natasha", "katya", "yuna", "seoyeon", "female", "woman", "girl",
  "emma", "amy", "joanna", "kendra", "kimberly", "salli", "ivy", "raveena",
  "aditi", "neerja", "isha", "aanya", "priya", "madhuri", "heera", "sonia",
  "libby", "en-gb", "en-au-natasha",
];

export function isSynthesisSupported(): boolean {
  return "speechSynthesis" in window;
}

export function loadSettings(): VoiceSettings {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      return {
        voiceName: parsed.voiceName || "",
        rate: Number(parsed.rate) || 1.1,
        pitch: Number(parsed.pitch) || 1.0,
        volume: Number(parsed.volume) || 0.82,
        lang: parsed.lang || "en-IN",
      };
    }
  } catch {
    /* ignore */
  }
  return { voiceName: "", rate: 1.1, pitch: 1.0, volume: 0.82, lang: "en-IN" };
}

export function saveSettings(settings: VoiceSettings): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(settings));
  } catch {
    /* ignore */
  }
}

export function listVoices(): SpeechSynthesisVoice[] {
  if (!isSynthesisSupported()) return [];
  return window.speechSynthesis.getVoices() || [];
}

function isFemaleSounding(voice: SpeechSynthesisVoice): boolean {
  const name = (voice.name || "").toLowerCase();
  return FEMALE_HINTS.some((hint) => name.indexOf(hint) !== -1);
}

export function preferFemaleVoice(
  voices: SpeechSynthesisVoice[] | null,
  settings: VoiceSettings,
): SpeechSynthesisVoice | null {
  const available = voices || listVoices();
  const lang = (settings && settings.lang) || "en-IN";
  const langBase = lang.split("-")[0].toLowerCase();
  if (settings?.voiceName) {
    const match = available.find((v) => v.name === settings.voiceName);
    if (match) return match;
  }
  const female = available.filter(isFemaleSounding);
  const byLang = female.filter((v) => (v.lang || "").toLowerCase().indexOf(langBase) === 0);
  if (byLang.length) return byLang[0];
  if (female.length) return female[0];
  const langMatch = available.filter((v) => (v.lang || "").toLowerCase().indexOf(langBase) === 0);
  return langMatch[0] || available[0] || null;
}

let currentUtterance: SpeechSynthesisUtterance | null = null;

function fire(callbacks: SpeakCallbacks, name: keyof SpeakCallbacks, arg?: any): void {
  const fn = callbacks?.[name];
  if (typeof fn === "function") {
    try {
      (fn as any)(arg);
    } catch {
      /* ignore */
    }
  }
}

export function speak(text: string, settings: VoiceSettings, callbacks: SpeakCallbacks = {}): boolean {
  if (!isSynthesisSupported() || !text) return false;
  const resolved = settings || loadSettings();
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text.slice(0, 1800));
  const voice = preferFemaleVoice(null, resolved);
  if (voice) {
    utterance.voice = voice;
    utterance.lang = voice.lang || resolved.lang;
  } else {
    utterance.lang = resolved.lang;
  }
  utterance.rate = Math.min(2, Math.max(0.5, Number(resolved.rate) || 1));
  utterance.pitch = Math.min(2, Math.max(0, Number(resolved.pitch) || 1));
  utterance.volume = Math.min(1, Math.max(0, Number(resolved.volume) || 1));

  let delivered = false;
  utterance.onstart = () => {
    delivered = true;
    if (currentUtterance === utterance) fire(callbacks, "onstart");
  };
  utterance.onboundary = (event) => {
    if (currentUtterance === utterance) fire(callbacks, "onboundary", event);
  };
  utterance.onend = () => {
    if (currentUtterance !== utterance) return;
    currentUtterance = null;
    fire(callbacks, "onend");
  };
  utterance.onerror = (event) => {
    if (currentUtterance !== utterance) return;
    currentUtterance = null;
    fire(callbacks, "onerror", (event as any)?.error || "speech-error");
  };
  currentUtterance = utterance;
  window.speechSynthesis.speak(utterance);
  try {
    window.speechSynthesis.resume();
  } catch {
    /* ignore */
  }
  setTimeout(() => {
    if (!delivered && currentUtterance === utterance && window.speechSynthesis.speaking) {
      fire(callbacks, "onstart");
    }
  }, 400);
  return true;
}

export function stopSpeaking(): void {
  currentUtterance = null;
  if (isSynthesisSupported()) window.speechSynthesis.cancel();
}

export function isSpeaking(): boolean {
  return !!(currentUtterance && isSynthesisSupported() && window.speechSynthesis.speaking);
}