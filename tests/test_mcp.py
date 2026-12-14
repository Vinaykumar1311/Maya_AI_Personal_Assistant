"""MCP tests.

These use the real local stdio server from ``backend/mcp_servers.json``. No
external service is involved, so the test is fast and repeatable.
"""

from __future__ import annotations

import pytest

from app.core.errors import ConfigError
from app.mcp_client.client import McpManager


def test_config_lists_the_demo_server():
    servers = McpManager().status()
    assert servers
    assert servers[0]["name"] == "maya-tools"


async def test_list_tools_discovers_real_tools():
    manager = McpManager()
    tools = await manager.list_tools("maya-tools")
    names = {tool["name"] for tool in tools}
    assert {"get_current_time", "calculate", "word_stats"} <= names
    calculate = next(tool for tool in tools if tool["name"] == "calculate")
    assert calculate["parameters"]["type"] == "object"


async def test_call_tool_returns_the_result():
    manager = McpManager()
    result = await manager.call_tool("maya-tools", "calculate", {"expression": "(12 * 3) + 4"})
    assert result["is_error"] is False
    assert "40" in " ".join(result["content"])


async def test_call_unknown_tool_reports_an_error():
    manager = McpManager()
    result = await manager.call_tool("maya-tools", "missing_tool", {})
    assert result["is_error"] is True


async def test_tool_catalog_prefixes_server_names():
    manager = McpManager()
    catalog = await manager.tool_catalog()
    assert catalog
    assert all(item["name"].startswith("maya-tools__") for item in catalog)


def test_unknown_server_is_refused():
    with pytest.raises(ConfigError):
        McpManager().server("nope")
