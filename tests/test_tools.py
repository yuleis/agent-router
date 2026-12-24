from agent_router.tools import ToolProfile


def test_tool_profile_defaults_to_read_only() -> None:
    profile = ToolProfile(tool_id="idea-mcp", transport="sse", endpoint="http://127.0.0.1:1/stream")

    assert profile.read_only is True

