"""Weather and MCP routes."""

from __future__ import annotations

import anyio
from fastapi import APIRouter

from app.api.schemas import McpAskRequest, McpCallRequest, McpToolsRequest, WeatherRequest
from app.deps import get_services
from app.integrations.weather_api import format_report

router = APIRouter(prefix="/api", tags=["tools"])

MCP_SYSTEM_PROMPT = (
    "You are Maya with access to MCP tools. Use a tool when it is the only way to "
    "answer correctly. Report only what the tool returned. If a tool fails, say what "
    "failed in one sentence. Never invent a tool result."
)


@router.post("/weather")
def weather(body: WeatherRequest) -> dict:
    services = get_services()
    report = services.weather.current(body.location)
    return {"report": report.as_dict(), "answer": format_report(report)}


@router.get("/mcp/servers")
def mcp_servers() -> dict:
    services = get_services()
    return {"servers": services.mcp.status()}


@router.post("/mcp/tools")
async def mcp_tools(body: McpToolsRequest) -> dict:
    services = get_services()
    return {"server": body.server, "tools": await services.mcp.list_tools(body.server)}


@router.post("/mcp/call")
async def mcp_call(body: McpCallRequest) -> dict:
    services = get_services()
    return await services.mcp.call_tool(body.server, body.tool, body.arguments)


@router.post("/mcp/ask")
def mcp_ask(body: McpAskRequest) -> dict:
    """Let the model call MCP tools through real function calling."""
    services = get_services()
    catalog = anyio.from_thread.run(services.mcp.tool_catalog)
    if not catalog:
        return {
            "answer": "No MCP tools are available. Check backend/mcp_servers.json and the server command.",
            "tool_events": [],
        }
    conversation = services.engine.chat_with_tools(
        system=MCP_SYSTEM_PROMPT,
        prompt=body.message,
        tools=catalog,
        handler=services.mcp.sync_handler(catalog),
    )
    return {
        "answer": conversation.text,
        "tool_events": [
            {"tool": event.tool, "arguments": event.arguments, "ok": event.ok, "result": event.result}
            for event in conversation.tool_events
        ],
        "provider": conversation.provider,
        "model": conversation.model,
    }
