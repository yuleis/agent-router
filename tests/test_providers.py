import json
import os
from unittest.mock import patch

import pytest

from agent_router.adapters import CodexCliAdapter, OpenAICompatibleAdapter
from agent_router.models import ContextPackage
from agent_router.config import ProjectConfig, load_provider_profiles
from agent_router.mcp_server import McpServer
from agent_router.router import Router


class _Response:
    headers = {"Content-Type": "application/json"}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps({"choices": [{"message": {"content": "hello from test"}}], "usage": {"prompt_tokens": 2, "completion_tokens": 3, "total_tokens": 5}}).encode()


def test_limit_payload_and_wait_hint():
    from agent_router.adapters import ProviderExhaustedError, _retry_after
    assert _retry_after("Sun, 06 Nov 1994 08:49:37 GMT") == 0
    assert _retry_after("bad") is None and _retry_after("-2") is None
    adapter = OpenAICompatibleAdapter("sample", "https://sample.invalid/v1", "", ["model"])
    with pytest.raises(ProviderExhaustedError):
        list(adapter._stream_sse([b'data: {"error":{"code":"rate_limit_exceeded"}}'], ""))
    with pytest.raises(ProviderExhaustedError):
        list(adapter._json_result({"error":{"type":"insufficient_quota"}}, ""))
    with pytest.raises(RuntimeError, match="response error"):
        list(adapter._json_result({"error":{"code":"bad_request"}}, ""))


def test_openai_compatible_adapter_parses_json_response():
    adapter = OpenAICompatibleAdapter("test", "https://example.test/v1", "secret", ["test-model"])
    with patch("agent_router.adapters.urlopen", return_value=_Response()) as mocked:
        chunks = list(adapter.stream("hello"))
        assert chunks[0].text == "hello from test"
        assert chunks[-1].usage.total_tokens == 5
        request = mocked.call_args.args[0]
        assert json.loads(request.data)["model"] == "test-model"
        assert request.get_header("Authorization") == "Bearer secret"
        assert not request.has_header("X-opencode-session")
        assert not request.has_header("User-agent")


def test_opencode_go_mcp_session_and_model():
    adapter = OpenAICompatibleAdapter("ds", "https://opencode.ai/inference/go/openai/v1", "secret", ["flash"])
    config = ProjectConfig("test", ".", default_provider="zhipu", default_model="glm")
    router = Router(providers={"ds": adapter})
    server = McpServer(router, project_config=config)
    with patch("agent_router.adapters.urlopen", return_value=_Response()) as mocked:
        def send(server, **kwargs):
            result = server.call("agent_start", {"prompt": "test", "provider": "ds", **kwargs})
            request = mocked.call_args.args[0]
            assert result["model"] == json.loads(request.data)["model"] == "flash"
            assert request.get_header("User-agent").startswith("agent-router/")
            assert request.get_header("Authorization") == "Bearer secret"
            return request.get_header("X-opencode-session")

        session = send(server)
        assert session.startswith("ses_") and session == send(server)
        other = McpServer(router, project_config=config)
        assert session != send(other)
        explicit = send(server, context={"source_session_id": "my-chat"})
        assert "my-chat" not in explicit and explicit == send(other, session_id="my-chat")
        assert explicit != send(server, session_id="another-chat")
        def workflow(identity):
            context = ContextPackage(extra={"workflow_id": identity})
            list(adapter.stream("hello", context=context))
            return mocked.call_args.args[0].get_header("X-opencode-session")
        assert workflow("wf-1") == workflow("wf-1") != workflow("wf-2")


def test_stream_error_after_partial_output():
    adapter = OpenAICompatibleAdapter("test", "https://example.test/v1", "secret", ["flash"])
    stream = adapter._stream_sse([b'data: {"choices":[{"delta":{"content":"partial"}}]}',
                                  b'data: {"error":{"message":"failure"}}'], "test")
    assert next(stream).text == "partial"
    with pytest.raises(RuntimeError, match="stream error"):
        next(stream)


def test_provider_profiles_load_from_json(tmp_path):
    path = tmp_path / "providers.json"
    path.write_text(json.dumps({"providers": [{
        "id": "zhipu", "name": "智谱", "protocol": "openai-compatible",
        "base_url": "https://example.test/v4", "models": ["glm"],
        "default_model": "glm"
    }]}), encoding="utf-8")
    profiles = load_provider_profiles(path)
    assert profiles[0].id == "zhipu"
    assert profiles[0].base_url == "https://example.test/v4"


def test_provider_profiles_load_codex_cli(tmp_path):
    path = tmp_path / "providers.json"
    path.write_text(json.dumps({"providers": [{
        "id": "codex-local", "kind": "agent_runtime", "protocol": "cli",
        "command": "codex", "models": ["gpt-codex"]
    }]}), encoding="utf-8")
    profiles = load_provider_profiles(path)
    assert profiles[0].kind == "agent_runtime"
    assert profiles[0].command == "codex"


def test_context_package_renders_handoff():
    context = ContextPackage(
        request="review the change",
        confirmed_requirements=["keep the API compatible"],
        relevant_files=["src/service.py"],
    )
    rendered = context.render()
    assert "## Request" in rendered
    assert "src/service.py" in rendered


def test_codex_cli_builds_expected_command(monkeypatch):
    calls = {}

    class Process:
        returncode = 0

        def poll(self):
            return self.returncode

        def communicate(self, data, timeout):
            calls["input"] = data
            return '\n'.join([
                '{"type":"thread.started","thread_id":"test-thread"}',
                '{"type":"item.completed","item":{"type":"command_execution","command":"private","aggregated_output":"private"}}',
                '{"type":"item.completed","item":{"type":"command_execution","aggregated_output":"abc"}}',
                '{"type":"item.completed","item":{"type":"command_execution"}}',
                '{"type":"item.completed","item":{"type":"file_change"}}',
                '{"type":"item.completed","item":{"type":"mcp_tool_call"}}',
                '{"type":"item.completed","item":{"type":"agent_message","text":"review result"}}',
                '{"type":"turn.completed","usage":{"input_tokens":7,"output_tokens":4,"cached_input_tokens":5}}',
            ]), ""

    def fake_popen(command, **kwargs):
        calls["command"] = command
        return Process()

    monkeypatch.setattr("agent_router.adapters.subprocess.Popen", fake_popen)
    adapter = CodexCliAdapter(models=["gpt-codex"], windows_sandbox="elevated")
    chunks = list(adapter.stream(
        "review",
        context=ContextPackage(request="check files", relevant_files=["a.py"]),
    ))
    assert chunks[0].data == {"session_id": "test-thread"}
    assert chunks[1].usage.total_tokens == 11
    assert chunks[1].usage.cached_input_tokens == 5
    assert chunks[1].data == {"commands":3, "file_changes":1, "mcp_calls":1,
                              "commands_with_output_stats":2, "command_output_chars":10,
                              "largest_command_output_chars":7}
    assert chunks[2].text == "review result"
    assert calls["command"][1] == "exec"
    assert "--model" in calls["command"]
    assert "read-only" in calls["command"]
    assert ("windows.sandbox=elevated" in calls["command"]) == (os.name == "nt")
    assert "--skip-git-repo-check" in calls["command"]
    assert calls["command"][-1] == "-"
    assert "a.py" in calls["input"]
    list(adapter.execute("continue", None, None, session_id="test-thread", allow_write=True))
    assert calls["command"][-3:] == ["resume", "test-thread", "-"]
    assert "workspace-write" in calls["command"]


def test_invalid_windows_sandbox_rejected():
    with pytest.raises(ValueError, match="sandbox"):
        CodexCliAdapter(windows_sandbox="invalid")
