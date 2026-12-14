"""Tavily search client used by the Job Agent.

Only real results are returned. Nothing is generated or filled in here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import ConfigError, ToolError


@dataclass
class SearchResult:
    title: str
    url: str
    content: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"title": self.title, "url": self.url, "content": self.content}


class SearchClient:
    """Small wrapper around one search API."""

    def __init__(
        self,
        settings: Settings | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._client = client

    def configured(self) -> bool:
        return bool(self.settings.tavily_api_key)

    def search(self, query: str, max_results: int = 6) -> list[SearchResult]:
        text = (query or "").strip()
        if not text:
            raise ToolError("A search query is needed.")
        if not self.settings.tavily_api_key:
            raise ConfigError(
                "TAVILY_API_KEY is not set. Add a Tavily key to .env to search for live job listings."
            )
        payload: dict[str, Any] = {
            "api_key": self.settings.tavily_api_key,
            "query": text,
            "max_results": max(1, min(max_results, 10)),
            "search_depth": "basic",
        }
        try:
            if self._client is not None:
                response = self._client.post(self.settings.tavily_url, json=payload)
            else:
                response = httpx.post(
                    self.settings.tavily_url,
                    json=payload,
                    timeout=self.settings.http_timeout_seconds,
                )
        except httpx.TimeoutException as exc:
            raise ToolError("The job search service did not answer in time. Try again.") from exc
        except httpx.HTTPError as exc:
            raise ToolError("The job search service is not reachable from this machine.") from exc

        if response.status_code in {401, 403}:
            raise ConfigError("TAVILY_API_KEY is not valid. Update it in .env and restart the server.")
        if response.status_code == 429:
            raise ToolError("The job search rate limit was reached. Try again later.")
        if response.status_code >= 500:
            raise ToolError("The job search service is unavailable right now.")
        if response.status_code >= 400:
            raise ToolError(f"The job search returned HTTP {response.status_code}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise ToolError("The job search service returned unreadable data.") from exc

        results: list[SearchResult] = []
        for item in (data.get("results") or [])[:10]:
            url = str(item.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                continue
            results.append(
                SearchResult(
                    title=str(item.get("title") or url),
                    url=url,
                    content=str(item.get("content") or "").strip()[:600],
                )
            )
        return results
