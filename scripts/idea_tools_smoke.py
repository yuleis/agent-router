"""List tools exposed by the running IntelliJ IDEA MCP server."""

from agent_router.tools import McpToolAdapter, ToolProfile


profile = ToolProfile(
    tool_id="idea-mcp",
    transport="streamable-http",
    endpoint="http://127.0.0.1:64342/stream",
)
tools = McpToolAdapter(profile).list_tools()
for tool in tools:
    print(tool["name"])

