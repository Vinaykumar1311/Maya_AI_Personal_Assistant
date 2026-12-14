import type { VoiceSettingsHook } from "../voice/useVoiceSettings";

export default function VoiceSettingsPanel({ settings }: { settings: VoiceSettingsHook }) {
  const {
    voices,
    voiceName,
    setVoiceName,
    rate,
    setRate,
    pitch,
    setPitch,
    volume,
    setVolume,
    testVoice,
    resetDefaults,
    supported,
  } = settings;

  if (!supported) {
    return <p className="text-xs text-amber-soft">Speech synthesis is not supported in this browser.</p>;
  }

  return (
    <div className="space-y-5">
      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Voice</p>
        <label className="mt-2 block text-xs text-mist-400">
          Available voices
          <select
            value={voiceName}
            onChange={(e) => setVoiceName(e.target.value)}
            className="mt-1 w-full rounded-lg border border-ink-700 bg-ink-850 px-2.5 py-1.5 text-xs text-mist-200 outline-none focus:border-cyan-400"
          >
            <option value="">Auto (female preferred)</option>
            {voices.map((v) => (
              <option key={v.name} value={v.name}>
                {v.name} ({v.lang})
              </option>
            ))}
          </select>
        </label>
      </div>

      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Rate</p>
        <input
          type="range"
          min={0.5}
          max={2}
          step={0.05}
          value={rate}
          onChange={(e) => setRate(Number(e.target.value))}
          className="mt-2 w-full"
          aria-label="Speech rate"
        />
        <p className="text-xs text-mist-400">{rate.toFixed(2)}</p>
      </div>

      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Pitch</p>
        <input
          type="range"
          min={0}
          max={2}
          step={0.05}
          value={pitch}
          onChange={(e) => setPitch(Number(e.target.value))}
          className="mt-2 w-full"
          aria-label="Speech pitch"
        />
        <p className="text-xs text-mist-400">{pitch.toFixed(2)}</p>
      </div>

      <div>
        <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-mist-400">Volume</p>
        <input
          type="range"
          min={0}
          max={1}
          step={0.05}
          value={volume}
          onChange={(e) => setVolume(Number(e.target.value))}
          className="mt-2 w-full"
          aria-label="Speech volume"
        />
        <p className="text-xs text-mist-400">{volume.toFixed(2)}</p>
      </div>

      <div className="flex gap-2">
        <button
          onClick={testVoice}
          className="rounded-lg bg-gradient-to-r from-cyan-400 to-violet-400 px-3 py-1.5 text-xs font-semibold text-ink-950"
        >
          Test voice
        </button>
        <button
          onClick={resetDefaults}
          className="rounded-lg border border-ink-700 px-3 py-1.5 text-xs text-mist-200 hover:border-cyan-400/50"
        >
          Reset to default
        </button>
      </div>

      <p className="text-[11px] text-mist-400">
        Voice settings affect spoken replies only. Text chat is unchanged.
      </p>
    </div>
  );
}