import { useCallback, useEffect, useState } from "react";
import { speak, stopSpeaking } from "./speechSynthesis";
import type { VoiceSettings } from "./speechSynthesis";

const KEY = "mayaVoiceSettings";
const DEFAULTS: VoiceSettings = { voiceName: "", rate: 1.1, pitch: 1.0, volume: 0.82, lang: "en-IN" };

function load(): VoiceSettings {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) {
      const p = JSON.parse(raw);
      return {
        voiceName: typeof p.voiceName === "string" ? p.voiceName : "",
        rate: Number.isFinite(p.rate) ? p.rate : DEFAULTS.rate,
        pitch: Number.isFinite(p.pitch) ? p.pitch : DEFAULTS.pitch,
        volume: Number.isFinite(p.volume) ? p.volume : DEFAULTS.volume,
        lang: typeof p.lang === "string" ? p.lang : DEFAULTS.lang,
      };
    }
  } catch {
    /* ignore */
  }
  return { ...DEFAULTS };
}

export type VoiceSettingsHook = ReturnType<typeof useVoiceSettings>;

export function useVoiceSettings() {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voiceName, setVoiceName] = useState("");
  const [rate, setRate] = useState(DEFAULTS.rate);
  const [pitch, setPitch] = useState(DEFAULTS.pitch);
  const [volume, setVolume] = useState(DEFAULTS.volume);
  const [lang, setLang] = useState(DEFAULTS.lang);

  // Load persisted settings once.
  useEffect(() => {
    const s = load();
    setVoiceName(s.voiceName);
    setRate(s.rate);
    setPitch(s.pitch);
    setVolume(s.volume);
    setLang(s.lang);
  }, []);

  // Discover voices.
  useEffect(() => {
    if (!("speechSynthesis" in window)) return;
    const update = () => {
      const list = window.speechSynthesis.getVoices();
      setVoices(list);
      setVoiceName((current) => (current && !list.some((v) => v.name === current) ? "" : current));
    };
    update();
    window.speechSynthesis.addEventListener("voiceschanged", update);
    return () => window.speechSynthesis.removeEventListener("voiceschanged", update);
  }, []);

  // Persist.
  useEffect(() => {
    try {
      localStorage.setItem(
        KEY,
        JSON.stringify({ voiceName, rate, pitch, volume, lang, version: 2 }),
      );
    } catch {
      /* ignore */
    }
  }, [voiceName, rate, pitch, volume, lang]);

  const settings: VoiceSettings = { voiceName, rate, pitch, volume, lang };

  const testVoice = useCallback(() => {
    stopSpeaking();
    speak("This is a test of Maya's voice.", settings, {});
  }, [settings]);

  const resetDefaults = useCallback(() => {
    setVoiceName(DEFAULTS.voiceName);
    setRate(DEFAULTS.rate);
    setPitch(DEFAULTS.pitch);
    setVolume(DEFAULTS.volume);
    setLang(DEFAULTS.lang);
  }, []);

  return {
    voices,
    voiceName,
    setVoiceName,
    rate,
    setRate,
    pitch,
    setPitch,
    volume,
    setVolume,
    lang,
    setLang,
    settings,
    testVoice,
    resetDefaults,
    supported: "speechSynthesis" in window,
  };
}