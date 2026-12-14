"""LLM engine with a provider abstraction.

Gemini is the primary provider and supports text, JSON output and function
calling. An optional Groq (OpenAI-compatible) provider gives a fallback path.
Every provider call goes through one place, so error handling stays consistent.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import ConfigError, LLMError

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ToolEvent:
    tool: str
    arguments: dict[str, Any]
    ok: bool
    result: Any


@dataclass
class ToolConversation:
    text: str
    provider: str
    model: str
    tool_events: list[ToolEvent] = field(default_factory=list)


class LLMProvider(Protocol):
    provider_id: str

    def configured(self) -> bool: ...

    def generate(
        self,
        *,
        system: str,
        messages: list[dict[str, str]],
        temperature: float,
        json_mode: bool,
    ) -> LLMResponse: ...


def estimate_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)


def _status_code_of(exc: Exception) -> int | None:
    """Read an HTTP status from an SDK exception without importing the SDK."""
    for attribute in ("status_code", "code", "http_status"):
        value = getattr(exc, attribute, None)
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return None


def _kind_for_status(status: int | None) -> str:
    if status in {401, 403}:
        return "auth"
    if status == 402:
        return "billing"
    if status == 404:
        return "model"
    if status == 429:
        return "rate_limit"
    if status is not None and status >= 500:
        return "outage"
    return "provider"


class GeminiProvider:
    """Google Gemini through the official ``google-genai`` SDK."""

    provider_id = "gemini"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: Any = None

    def configured(self) -> bool:
        return bool(self._settings.gemini_api_key)

    def _get_client(self) -> Any:
        if not self._settings.gemini_api_key:
            raise ConfigError(
                "GEMINI_API_KEY is not set. Add it to .env to use the LLM agents."
            )
        if self._client is None:
            try:
                from google import genai
                from google.genai import types
            except ImportError as exc:  # pragma: no cover - dependency error
                raise ConfigError(
                    "google-genai is not installed. Run: pip install -r requirements.txt"
                ) from exc
            timeout_ms = int(self._settings.gemini_timeout_seconds * 1000)
            try:
                self._client = genai.Client(
                    api_key=self._settings.gemini_api_key,
                    http_options=types.HttpOptions(timeout=timeout_ms),
                )
            except TypeError:
                # An older SDK may not accept http_options; the SDK default applies.
                self._client = genai.Client(api_key=self._settings.gemini_api_key)
        return self._client

    @staticmethod
    def _contents(messages: list[dict[str, str]]) -> list[Any]:
        from google.genai import types

        contents = []
        for message in messages:
            role = "model" if message.get("role") == "assistant" else "user"
            text = str(message.get("content") or "")
            if not text.strip():
                continue
            contents.append(types.Content(role=role, parts=[types.Part(text=text)]))
        return contents

    def generate(
        self,
        *,
        system: str,
        messages: list[dict[str, str]],
        temperature: float,
        json_mode: bool,
    ) -> LLMResponse:
        from google.genai import types

        client = self._get_client()
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            response_mime_type="application/json" if json_mode else None,
        )
        try:
            response = client.models.generate_content(
                model=self._settings.gemini_model,
                contents=self._contents(messages),
                config=config,
            )
        except Exception as exc:
            status = _status_code_of(exc)
            # Provider text can echo request details, so it stays in the log.
            logger.warning("Gemini call failed (status=%s): %s", status, exc)
            raise LLMError(
                f"Gemini request failed (HTTP {status})." if status else "Gemini request failed.",
                kind=_kind_for_status(status),
                status_code=502,
            ) from exc

        text = (getattr(response, "text", "") or "").strip()
        usage = getattr(response, "usage_metadata", None)
        return LLMResponse(
            text=text,
            provider=self.provider_id,
            model=self._settings.gemini_model,
            input_tokens=int(getattr(usage, "prompt_token_count", 0) or 0),
            output_tokens=int(getattr(usage, "candidates_token_count", 0) or 0),
        )

    def chat_with_tools(
        self,
        *,
        system: str,
        message: str,
        tools: list[dict[str, Any]],
        handler: Callable[[str, dict[str, Any]], dict[str, Any]],
        temperature: float = 0.2,
        max_rounds: int = 4,
    ) -> ToolConversation:
        """Run a function-calling loop. ``tools`` use JSON-schema declarations."""
        from google.genai import types

        client = self._get_client()
        declarations = [
            types.FunctionDeclaration(
                name=tool["name"],
                description=tool.get("description") or tool["name"],
                parameters=_to_gemini_schema(tool.get("parameters") or {"type": "object", "properties": {}}),
            )
            for tool in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
        )
        contents: list[Any] = [types.Content(role="user", parts=[types.Part(text=message)])]
        events: list[ToolEvent] = []
        text = ""

        for _ in range(max_rounds):
            try:
                response = client.models.generate_content(
                    model=self._settings.gemini_model,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                status = _status_code_of(exc)
                logger.warning("Gemini tool call failed (status=%s): %s", status, exc)
                raise LLMError(
                    f"Gemini tool call failed (HTTP {status})." if status else "Gemini tool call failed.",
                    kind=_kind_for_status(status),
                ) from exc

            parts = _response_parts(response)
            text = "".join(str(getattr(part, "text", "") or "") for part in parts).strip()
            calls = [getattr(part, "function_call", None) for part in parts]
            calls = [call for call in calls if call]
            if not calls:
                return ToolConversation(
                    text=text, provider=self.provider_id, model=self._settings.gemini_model, tool_events=events
                )

            contents.append(types.Content(role="model", parts=parts))
            response_parts = []
            for call in calls:
                arguments = dict(getattr(call, "args", None) or {})
                try:
                    result = handler(call.name, arguments)
                    ok = True
                except Exception as exc:  # a tool failure becomes a model-visible result
                    logger.warning("Tool %s failed: %s", call.name, exc)
                    result = {"error": str(exc)}
                    ok = False
                events.append(ToolEvent(tool=call.name, arguments=arguments, ok=ok, result=result))
                response_parts.append(
                    types.Part.from_function_response(name=call.name, response={"result": result})
                )
            contents.append(types.Content(role="user", parts=response_parts))

        return ToolConversation(
            text=text or "The model did not finish with the tools it had.",
            provider=self.provider_id,
            model=self._settings.gemini_model,
            tool_events=events,
        )


def _to_gemini_schema(schema: dict[str, Any]) -> Any:
    """Convert a JSON-schema dict into a ``google.genai`` Schema object."""
    from google.genai import types

    type_name = str(schema.get("type") or "object").lower()
    mapping = {
        "object": "OBJECT",
        "array": "ARRAY",
        "string": "STRING",
        "number": "NUMBER",
        "integer": "INTEGER",
        "boolean": "BOOLEAN",
    }
    kwargs: dict[str, Any] = {"type": mapping.get(type_name, "STRING")}
    if schema.get("description"):
        kwargs["description"] = str(schema["description"])
    properties = schema.get("properties")
    if isinstance(properties, dict) and properties:
        kwargs["properties"] = {name: _to_gemini_schema(value) for name, value in properties.items()}
    required = schema.get("required")
    if isinstance(required, list) and required:
        kwargs["required"] = [str(item) for item in required]
    items = schema.get("items")
    if isinstance(items, dict):
        kwargs["items"] = _to_gemini_schema(items)
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        kwargs["enum"] = [str(item) for item in enum]
    return types.Schema(**kwargs)


def _response_parts(response: Any) -> list[Any]:
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return []
    content = getattr(candidates[0], "content", None)
    return list(getattr(content, "parts", None) or [])


class OpenAICompatibleProvider:
    """Fallback provider for an OpenAI-compatible chat API (for example Groq)."""

    provider_id = "openai_compatible"

    def __init__(
        self,
        *,
        provider_id: str,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float,
    ) -> None:
        self.provider_id = provider_id
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout

    def configured(self) -> bool:
        return bool(self._api_key)

    def generate(
        self,
        *,
        system: str,
        messages: list[dict[str, str]],
        temperature: float,
        json_mode: bool,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self._model,
            "temperature": temperature,
            "messages": [{"role": "system", "content": system}, *messages],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = httpx.post(
                f"{self._base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise LLMError("Cannot reach the fallback model provider.", kind="connection") from exc
        if response.status_code >= 400:
            logger.warning("Fallback provider returned HTTP %s", response.status_code)
            raise LLMError(
                f"The fallback provider returned HTTP {response.status_code}.",
                kind=_kind_for_status(response.status_code),
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMError("The fallback provider returned unreadable data.") from exc
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("The fallback provider returned no message.") from exc
        usage = data.get("usage") or {}
        return LLMResponse(
            text=text.strip(),
            provider=self.provider_id,
            model=self._model,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )


class LLMEngine:
    """One entry point for every model call in Maya."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.primary: LLMProvider = GeminiProvider(self.settings)
        self.fallback: LLMProvider | None = None
        if self.settings.groq_api_key:
            self.fallback = OpenAICompatibleProvider(
                provider_id="groq",
                base_url=self.settings.groq_base_url,
                api_key=self.settings.groq_api_key,
                model=self.settings.groq_model,
                timeout=self.settings.http_timeout_seconds,
            )

    # -- status ---------------------------------------------------------
    def configured(self) -> bool:
        return self.primary.configured() or bool(self.fallback and self.fallback.configured())

    def status(self) -> list[dict[str, Any]]:
        entries = [
            {
                "provider": self.primary.provider_id,
                "model": self.settings.gemini_model,
                "configured": self.primary.configured(),
                "role": "primary",
            }
        ]
        if self.fallback is not None:
            entries.append(
                {
                    "provider": self.fallback.provider_id,
                    "model": self.settings.groq_model,
                    "configured": self.fallback.configured(),
                    "role": "fallback",
                }
            )
        return entries

    # -- generation -----------------------------------------------------
    def generate(
        self,
        *,
        system: str,
        prompt: str | None = None,
        messages: list[dict[str, str]] | None = None,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        conversation = list(messages or [])
        if prompt:
            conversation.append({"role": "user", "content": prompt})
        if not conversation:
            raise LLMError("An LLM call needs a prompt or messages.", status_code=500)

        temperature = self.settings.gemini_temperature if temperature is None else temperature
        providers = [self.primary] + ([self.fallback] if self.fallback else [])
        last_error: LLMError | None = None

        for provider in providers:
            if not provider.configured():
                continue
            try:
                return provider.generate(
                    system=system,
                    messages=conversation,
                    temperature=temperature,
                    json_mode=json_mode,
                )
            except ConfigError:
                raise
            except LLMError as exc:
                last_error = exc
                if exc.kind in {"auth", "billing", "model"}:
                    # A retry cannot fix a key or model problem.
                    raise
                logger.info("Provider %s failed (%s); trying the next one.", provider.provider_id, exc.kind)

        if last_error is not None:
            raise last_error
        raise ConfigError(
            "No LLM provider is configured. Add GEMINI_API_KEY to .env and restart the server."
        )

    def text(self, *, system: str, prompt: str, temperature: float | None = None) -> str:
        return self.generate(system=system, prompt=prompt, temperature=temperature).text

    def json(
        self,
        *,
        system: str,
        prompt: str,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        response = self.generate(system=system, prompt=prompt, temperature=temperature, json_mode=True)
        data = parse_json_object(response.text)
        if data is None:
            raise LLMError(
                "The model did not return valid JSON.",
                kind="format",
                status_code=502,
            )
        return data

    def chat_with_tools(
        self,
        *,
        system: str,
        prompt: str,
        tools: list[dict[str, Any]],
        handler: Callable[[str, dict[str, Any]], dict[str, Any]],
        max_rounds: int = 4,
    ) -> ToolConversation:
        if not isinstance(self.primary, GeminiProvider):
            raise ConfigError("Tool calling needs the Gemini provider.")
        return self.primary.chat_with_tools(
            system=system,
            message=prompt,
            tools=tools,
            handler=handler,
            temperature=0.2,
            max_rounds=max_rounds,
        )


def parse_json_object(text: str) -> dict[str, Any] | None:
    """Parse a JSON object from model text, tolerating code fences."""
    cleaned = _FENCE_RE.sub("", (text or "").strip()).strip()
    if not cleaned:
        return None
    candidates = [cleaned]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return None
