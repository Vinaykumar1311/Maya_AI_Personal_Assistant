import type { WeatherData } from "../types";

function metric(label: string, value: string) {
  return (
    <div key={label} className="rounded-lg border border-ink-700 bg-ink-900/60 px-3 py-2">
      <p className="text-[10px] uppercase tracking-wider text-mist-400">{label}</p>
      <p className="text-sm font-medium text-white">{value}</p>
    </div>
  );
}

export default function WeatherCard({ data }: { data: WeatherData }) {
  return (
    <div className="mt-3 rounded-xl border border-ink-700 bg-ink-850/70 p-4">
      <div className="flex items-baseline justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-white">
            {data.location}
            {data.country ? `, ${data.country}` : ""}
          </p>
          <p className="text-xs capitalize text-mist-400">{data.description || "conditions unknown"}</p>
        </div>
        <p className="text-2xl font-semibold text-maya-300">
          {data.temperature_c !== null ? `${Math.round(data.temperature_c)}°C` : "—"}
        </p>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2">
        {metric("Feels like", data.feels_like_c !== null ? `${Math.round(data.feels_like_c)}°C` : "—")}
        {metric("Humidity", data.humidity !== null ? `${data.humidity}%` : "—")}
        {metric("Wind", data.wind_mps !== null ? `${data.wind_mps} m/s` : "—")}
      </div>
      <p className="mt-2 text-[11px] text-mist-400">Source: {data.source}</p>
    </div>
  );
}
