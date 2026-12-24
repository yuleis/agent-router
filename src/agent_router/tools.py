"""Tool profiles and a small MCP client adapter for code-intelligence tools."""

from __future__ import annotations

import json
from urllib.request import Request, urlopen
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ToolProfile:
    tool_id: str
    transport: str
    endpoint: str | None = None
    command: str | None = None
    args: tuple[str, ...] = ()
    read_only: bool = True


class McpToolAdapter:
    """Connect to an external MCP server and expose its tools to Router code."""

    def __init__(self, profile: ToolProfile) -> None:
        self.profile = profile

    def list_tools(self) -> list[dict[str, Any]]:
        if self.profile.transport == "streamable-http":
            return self._list_http_tools()
        import anyio

        return anyio.run(self._list_tools)

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        if self.profile.transport == "streamable-http":
            return self._call_http_tool(name, arguments or {})
        import anyio

        return anyio.run(self._call_tool, name, arguments or {})

    async def _list_tools(self) -> list[dict[str, Any]]:
        from mcp import ClientSession

        async with self._connection() as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()
                return [tool.model_dump(mode="json") for tool in result.tools]

    async def _call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        from mcp import ClientSession

        async with self._connection() as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
                return result.model_dump(mode="json")

    def _list_http_tools(self) -> list[dict[str, Any]]:
        result = self._http_request("tools/list", {})
        return result.get("result", {}).get("tools", [])

    def _call_http_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._http_request("tools/call", {"name": name, "arguments": arguments})

    def _http_request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.profile.endpoint:
            raise ValueError(f"tool profile {self.profile.tool_id} has no endpoint")

        initialize = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "agent-router", "version": "0.1.0"},
            },
        }
        session_id, _ = self._post_json(initialize, None)
        request = {"jsonrpc": "2.0", "id": 2, "method": method, "params": params}
        _, response = self._post_json(request, session_id)
        return response

    def _post_json(self, payload: dict[str, Any], session_id: str | None) -> tuple[str | None, dict[str, Any]]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if session_id:
            headers["mcp-session-id"] = session_id
        request = Request(
            self.profile.endpoint or "",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urlopen(request, timeout=15) as response:
            response_body = response.read().decode("utf-8")
            response_session = response.headers.get("mcp-session-id") or session_id
        if response_body.startswith("event:"):
            data_lines = [line[5:].strip() for line in response_body.splitlines() if line.startswith("data:")]
            response_body = "\n".join(data_lines)
        return response_session, json.loads(response_body)

    def _connection(self):
        if self.profile.transport == "sse":
            from mcp.client.sse import sse_client

            if not self.profile.endpoint:
                raise ValueError(f"tool profile {self.profile.tool_id} has no endpoint")
            return sse_client(self.profile.endpoint)
        if self.profile.transport == "stdio":
            from mcp.client.stdio import StdioServerParameters, stdio_client

            if not self.profile.command:
                raise ValueError(f"tool profile {self.profile.tool_id} has no command")
            parameters = StdioServerParameters(command=self.profile.command, args=list(self.profile.args))
            return stdio_client(parameters)
        raise ValueError(f"unsupported tool transport: {self.profile.transport}")

