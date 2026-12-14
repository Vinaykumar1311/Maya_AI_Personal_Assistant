"""MCP client over stdio.

Each call opens a short session, lists or invokes tools, and closes it. Short
sessions keep the app simple and free of long-lived child processes. Servers are
described in ``backend/mcp_servers.json``; secrets belong in the environment,
not in that file.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import BACKEND_ROOT
from app.core.errors import ConfigError, ToolError

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = BACKEND_ROOT / "mcp_servers.json"


@dataclass
class McpServer:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str = ""
    description: str = ""


def _substitute(value: str, backend_dir: Path) -> str:
    return (
        value.replace("${PYTHON}", sys.executable)
        .replace("${BACKEND_DIR}", str(backend_dir))
        .replace("${PROJECT_ROOT}", str(backend_dir.parent))
    )


class McpManager:
    """Reads the server config and talks to servers on demand."""

    def __init__(self, config_path: Path | None = None, *, timeout: float = 45.0) -> None:
        self.config_path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
        self.timeout = timeout
        self._servers: list[McpServer] | None = None

    # -- config ---------------------------------------------------------
    def servers(self) -> list[McpServer]:
        if self._servers is not None:
            return self._servers
        self._servers = []
        if not self.config_path.exists():
            return self._servers
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("MCP config could not be read: %s", exc)
            return self._servers
        for entry in data.get("servers") or []:
            if not isinstance(entry, dict) or not entry.get("command"):
                continue
            self._servers.append(
                McpServer(
                    name=str(entry.get("name") or "server"),
                    command=_substitute(str(entry["command"]), BACKEND_ROOT),
                    args=[_substitute(str(item), BACKEND_ROOT) for item in entry.get("args") or []],
                    env={str(k): _substitute(str(v), BACKEND_ROOT) for k, v in (entry.get("env") or {}).items()},
                    cwd=_substitute(str(entry.get("cwd") or ""), BACKEND_ROOT),
                    description=str(entry.get("description") or ""),
                )
            )
        return self._servers

    def server(self, name: str) -> McpServer:
        for server in self.servers():
            if server.name == name:
                return server
        raise ConfigError(f"Unknown MCP server '{name}'. Check backend/mcp_servers.json.")

    def status(self) -> list[dict[str, Any]]:
        return [
            {
                "name": server.name,
                "description": server.description,
                "command": Path(server.command).name,
                "args": server.args,
            }
            for server in self.servers()
        ]

    # -- session helpers ------------------------------------------------
    def _parameters(self, server: McpServer) -> Any:
        try:
            from mcp import StdioServerParameters
        except ImportError as exc:  # pragma: no cover - dependency error
            raise ConfigError("The mcp package is not installed. Run: pip install -r requirements.txt") from exc

        env = dict(os.environ)
        env.update(server.env)
        kwargs: dict[str, Any] = {"command": server.command, "args": server.args, "env": env}
        if server.cwd:
            kwargs["cwd"] = server.cwd
        try:
            return StdioServerParameters(**kwargs)
        except TypeError:
            kwargs.pop("cwd", None)
            return StdioServerParameters(**kwargs)

    async def _with_session(self, server: McpServer, action):
        """Open one stdio session and run ``action(session)`` inside it."""
        import anyio

        try:
            from mcp import ClientSession
            from mcp.client.stdio import stdio_client
        except ImportError as exc:  # pragma: no cover - dependency error
            raise ConfigError("The mcp package is not installed. Run: pip install -r requirements.txt") from exc

        parameters = self._parameters(server)
        try:
            with anyio.fail_after(self.timeout):
                async with stdio_client(parameters) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        return await action(session)
        except TimeoutError as exc:
            raise ToolError(f"MCP server '{server.name}' did not answer in time.") from exc
        except ConfigError:
            raise
        except Exception as exc:
            logger.warning("MCP server %s failed: %s", server.name, exc)
            raise ToolError(f"MCP server '{server.name}' could not complete the request.") from exc

    # -- tools ----------------------------------------------------------
    async def list_tools(self, server_name: str) -> list[dict[str, Any]]:
        server = self.server(server_name)

        async def action(session):
            listed = await session.list_tools()
            tools = []
            for tool in listed.tools:
                tools.append(
                    {
                        "name": tool.name,
                        "description": tool.description or "",
                        "parameters": tool.inputSchema or {"type": "object", "properties": {}},
                        "server": server.name,
                    }
                )
            return tools

        return await self._with_session(server, action)

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        server = self.server(server_name)

        async def action(session):
            result = await session.call_tool(tool_name, arguments or {})
            texts = []
            for item in getattr(result, "content", None) or []:
                text = getattr(item, "text", None)
                if text:
                    texts.append(text)
            payload: dict[str, Any] = {
                "server": server.name,
                "tool": tool_name,
                "is_error": bool(getattr(result, "isError", False)),
                "content": texts,
            }
            structured = getattr(result, "structuredContent", None)
            if structured:
                payload["structured"] = structured
            return payload

        return await self._with_session(server, action)

    # -- helpers for the LLM --------------------------------------------
    async def tool_catalog(self) -> list[dict[str, Any]]:
        """Every tool from every configured server, with a server prefix."""
        catalog: list[dict[str, Any]] = []
        for server in self.servers():
            try:
                tools = await self.list_tools(server.name)
            except ToolError as exc:
                logger.info("MCP server %s unavailable: %s", server.name, exc)
                continue
            for tool in tools:
                catalog.append(
                    {
                        "name": f"{server.name}__{tool['name']}",
                        "description": f"[{server.name}] {tool['description']}",
                        "parameters": tool["parameters"],
                        "server": server.name,
                        "tool": tool["name"],
                    }
                )
        return catalog

    def sync_handler(self, catalog: list[dict[str, Any]]):
        """Build a blocking handler for the Gemini function-calling loop."""
        lookup = {item["name"]: item for item in catalog}

        def handler(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
            item = lookup.get(name)
            if item is None:
                return {"error": f"Unknown tool '{name}'."}
            import anyio

            return anyio.from_thread.run(self.call_tool, item["server"], item["tool"], arguments)

        return handler
