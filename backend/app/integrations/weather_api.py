"""OpenWeatherMap client for the Weather Agent.

The response is normalised into one small object so the agent, the API and the
UI all use the same fields.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import ConfigError, ToolError


@dataclass
class WeatherReport:
    location: str
    country: str = ""
    description: str = ""
    temperature_c: float | None = None
    feels_like_c: float | None = None
    humidity: int | None = None
    wind_mps: float | None = None
    source: str = "OpenWeatherMap"
    raw: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "location": self.location,
            "country": self.country,
            "description": self.description,
            "temperature_c": self.temperature_c,
            "feels_like_c": self.feels_like_c,
            "humidity": self.humidity,
            "wind_mps": self.wind_mps,
            "source": self.source,
        }


class WeatherClient:
    """Current weather for one city."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._client = client

    def configured(self) -> bool:
        return bool(self.settings.weather_api_key)

    def current(self, location: str) -> WeatherReport:
        place = (location or "").strip()
        if not place:
            raise ToolError("A city is needed for the weather. Say, for example: weather in Bengaluru.")
        if not self.settings.weather_api_key:
            raise ConfigError(
                "WEATHER_API_KEY is not set. Add an OpenWeatherMap key to .env to use the weather agent."
            )
        params = {"q": place, "appid": self.settings.weather_api_key, "units": "metric"}
        try:
            if self._client is not None:
                response = self._client.get(self.settings.weather_base_url, params=params)
            else:
                response = httpx.get(
                    self.settings.weather_base_url,
                    params=params,
                    timeout=self.settings.http_timeout_seconds,
                )
        except httpx.TimeoutException as exc:
            raise ToolError("The weather service did not answer in time. Try again.") from exc
        except httpx.HTTPError as exc:
            raise ToolError("The weather service is not reachable from this machine.") from exc

        if response.status_code in {401, 403}:
            raise ConfigError("WEATHER_API_KEY is not valid. Update it in .env and restart the server.")
        if response.status_code == 404:
            raise ToolError(f"I could not find a city called '{place}'. Check the spelling.")
        if response.status_code == 429:
            raise ToolError("The weather service rate limit was reached. Try again later.")
        if response.status_code >= 500:
            raise ToolError("The weather service is unavailable right now.")
        if response.status_code >= 400:
            raise ToolError(f"The weather lookup returned HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise ToolError("The weather service returned unreadable data.") from exc

        main = data.get("main") or {}
        weather = (data.get("weather") or [{}])[0] or {}
        return WeatherReport(
            location=str(data.get("name") or place),
            country=str((data.get("sys") or {}).get("country") or ""),
            description=str(weather.get("description") or "").strip(),
            temperature_c=main.get("temp"),
            feels_like_c=main.get("feels_like"),
            humidity=main.get("humidity"),
            wind_mps=(data.get("wind") or {}).get("speed"),
            raw=data,
        )


def format_report(report: WeatherReport) -> str:
    """Readable answer that needs no model call."""
    place = f"{report.location}, {report.country}" if report.country else report.location
    parts = [f"**{place}:** {report.description or 'conditions unknown'}"]
    if report.temperature_c is not None:
        parts.append(f"{round(report.temperature_c)} °C")
    if report.feels_like_c is not None:
        parts.append(f"(feels like {round(report.feels_like_c)} °C)")
    line = " ".join(parts)
    detail = []
    if report.humidity is not None:
        detail.append(f"humidity {report.humidity}%")
    if report.wind_mps is not None:
        detail.append(f"wind {report.wind_mps} m/s")
    if detail:
        line += ". " + ", ".join(detail).capitalize() + "."
    else:
        line += "."
    return line + f" Source: {report.source}."
