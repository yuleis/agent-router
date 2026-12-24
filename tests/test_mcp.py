import json
import pytest

from agent_router.adapters import MockAdapter
from agent_router.config import ProjectConfig
from agent_router.mcp_server import McpServer
from agent_router.router import Router
from agent_router.storage import TaskStore
from pathlib import Path


class FakeToolAdapter:
    def list_tools(self):
        return [{"name": "get_repositories", "readOnly": True}]

    def call_tool(self, name, arguments):
        return {"name": name, "arguments": arguments, "ok": True}


def test_project_runtime_and_overrides(tmp_path):
    project = tmp_path / "project.json"
    machine = tmp_path / "providers.json"
    project.write_text(json.dumps(dict(project_id="test", root="work", default_provider="mock",
                                       allowed_providers=["mock", "local"])))
    machine.write_text(json.dumps([dict(id="local", kind="agent_runtime", command="codex")]))
    server = McpServer(Router(), project_config_path=project, providers_path=machine)
    server.reload_config()
    assert Path(server.router.providers["local"].cwd) == tmp_path / "work"
    args = dict(role="review", provider="local", model="(local default)")
    for name in ("", "local default", "default"):
        assert server.call("agent_select_model", dict(args, model=name))["model"] is None
    server.call("agent_select_model", args)
    assert not server.reload_config()["role_errors"]
    roles = {r["role"]: r for r in server.call("agent_current_models", {})}
    assert roles["review"]["temporary"] and roles["review"]["provider"] == "local"
    assert not roles["plan"]["temporary"] and roles["plan"]["provider"] == "mock"
    machine.write_text("[]")
    assert "review" in server.reload_config()["role_errors"]
    with pytest.raises(ValueError, match="unknown provider"):
        server.call("agent_start", dict(prompt="hello", role="review"))
    server.call("agent_clear_model_selection", dict(role="review"))
    assert server.current_model("review")["provider"] == "mock"


def test_project_allowlist_applies_to_menu_and_execution(tmp_path):
    server = McpServer(Router(), project_config=ProjectConfig("test", str(tmp_path), allowed_providers=["mock"]),
                       providers_path=tmp_path / "missing")
    server.reload_config()
    assert [o["provider"] for o in server.list_model_options("plan")["options"]] == ["mock"]
    for tool in ("agent_start", "agent_submit", "agent_select_model"):
        with pytest.raises(ValueError, match="allowed_providers"):
            server.call(tool, dict(role="plan", provider="mock-slow", model="mock-default", prompt="test"))


def test_two_projects_same_database_and_provider_profiles(tmp_path):
    providers = tmp_path / "providers.json"
    providers.write_text(json.dumps([dict(id="local",kind="agent_runtime",command="codex")]))
    project = tmp_path / "project.json"
    def configure(root):
        (tmp_path / root).mkdir()
        project.write_text(json.dumps(dict(project_id="sample",root=root,default_provider="mock")))
    configure("one")
    server = McpServer(Router(store=TaskStore(tmp_path/"shared.db")),
                       project_config_path=project,providers_path=providers)
    server.reload_config()
    server.select_model(dict(role="review",provider="local",model="(local default)"))
    task = server.call("agent_start",dict(prompt="demo"))
    server.call("agent_workflow_start",dict(request="private",kind="discuss"))
    assert server.current_model("review")["temporary"]
    configure("two")
    assert server.reload_config()["project_changed"]
    assert not server.current_model("review")["temporary"]
    assert Path(server.router.providers["local"].cwd)==tmp_path/"two"
    assert server.call("agent_workflow_history",{})["workflows"]==[]
    for name in ["agent_status","agent_events","agent_cancel","agent_result","agent_resume"]:
        with pytest.raises(ValueError, match="another project"):
            server.call(name,dict(run_id=task["run_id"]))
    with pytest.raises(ValueError, match="another project"):
        server.call("agent_start",dict(prompt="demo",project_id="other"))


def test_project_permission_flags(tmp_path):
    profiles = tmp_path / "providers.json"
    profiles.write_text(json.dumps([dict(id="cloud",base_url="https://example.test",models=["test"]),
                                    dict(id="local",kind="agent_runtime",command="codex")]))
    cfg = ProjectConfig("demo",str(tmp_path),permissions=dict(allow_network=False,allow_shell=False,allow_file_write=False))
    server = McpServer(Router(store=TaskStore(tmp_path/"db")),project_config=cfg,providers_path=profiles)
    server.reload_config()
    for provider in ["cloud","local"]:
        with pytest.raises(ValueError,match="allow_network"):
            server.call("agent_start",dict(provider=provider,prompt="demo"))
    with pytest.raises(ValueError,match="allow_network"):
        server.call("agent_list_tools",{})
    assert not server.run_shell(dict(role="develop",command="echo hello",confirmed=True))["executed"]
    assert not server.write_file(dict(role="develop",file_path="test",content="demo",confirmed=True))["written"]
    cfg.permissions["allow_network"]=True
    assert "allow_shell" in server._issue("local")
    cfg.permissions["allow_shell"]=True
    assert not server._issue("local",role="review")
    assert "writes" in server._issue("local",role="develop")


def test_mcp_tools_can_start_and_read_task(tmp_path) -> None:
    router = Router(store=TaskStore(tmp_path / "router.db"))
    router.register_provider(MockAdapter(response="mcp result"))
    server = McpServer(router)

    providers = server.call("agent_list_providers", {})
    started = server.call("agent_start", {"prompt": "test mcp", "provider": "mock"})
    result = server.call("agent_result", {"run_id": started["run_id"]})

    assert providers[0]["name"] == "mock"
    assert result["result"] == "mcp result"
    json.dumps(result)


def test_tool_calls_do_not_require_run_id(tmp_path) -> None:
    router = Router(store=TaskStore(tmp_path / "router.db"))
    server = McpServer(router, {"idea-mcp": FakeToolAdapter()})

    tools = server.call("agent_list_tools", {"tool_id": "idea-mcp"})
    result = server.call(
        "agent_call_tool",
        {"tool_id": "idea-mcp", "name": "get_repositories", "arguments": {"projectPath": "."}},
    )

    assert tools["tools"][0]["name"] == "get_repositories"
    assert result["ok"] is True


def test_reload_config_replaces_provider_and_project_selection(tmp_path) -> None:
    providers_path = tmp_path / "providers.json"
    project_path = tmp_path / "agent-router.json"
    providers_path.write_text(json.dumps({"providers": [{
        "id": "first", "name": "First", "protocol": "openai-compatible",
        "base_url": "https://example.test/v1", "models": ["model-a"]
    }]}), encoding="utf-8")
    project_path.write_text(json.dumps({
        "project_id": "demo", "root": ".", "default_provider": "first",
        "default_model": "model-a", "roles": {"plan": {"provider": "first", "model": "model-a"}}
    }), encoding="utf-8")
    router = Router(store=TaskStore(tmp_path / "router.db"))
    router.register_provider(MockAdapter())
    server = McpServer(
        router,
        project_config_path=project_path,
        providers_path=providers_path,
    )
    providers_path.write_text(json.dumps({"providers": [{
        "id": "second", "name": "Second", "protocol": "openai-compatible",
        "base_url": "https://example.test/v1", "models": ["model-b"]
    }]}), encoding="utf-8")
    project_path.write_text(json.dumps({
        "project_id": "demo", "root": ".", "default_provider": "second",
        "default_model": "model-b", "roles": {"plan": {"provider": "second", "model": "model-b"}}
    }), encoding="utf-8")
    result = server.call("agent_reload_config", {})
    assert result["reloaded"] is True
    assert result["providers"] == ["mock", "mock-slow", "second"]
    started = server.call("agent_start", {"prompt": "test", "role": "plan"})
    assert started["provider"] == "second"
    assert started["model"] == "model-b"


def test_write_file_requires_confirmation_and_respects_read_only_roles(tmp_path) -> None:
    config = ProjectConfig(project_id="demo", root=str(tmp_path), roles={})
    router = Router(store=TaskStore(tmp_path / "router.db"))
    server = McpServer(router, project_config=config)
    waiting = server.call("agent_write_file", {"role": "develop", "file_path": "sample.txt", "content": "hello", "confirmed": False})
    assert waiting["status"] == "waiting_approval"
    assert not (tmp_path / "sample.txt").exists()
    denied = server.call("agent_write_file", {"role": "review", "file_path": "sample.txt", "content": "hello", "confirmed": True})
    assert denied["status"] == "denied"
    written = server.call("agent_write_file", {"role": "develop", "file_path": "sample.txt", "content": "hello", "confirmed": True})
    assert written["written"] is True
    assert (tmp_path / "sample.txt").read_text(encoding="utf-8") == "hello"


def test_shell_requires_confirmation_and_respects_read_only_roles(tmp_path) -> None:
    config = ProjectConfig(project_id="demo", root=str(tmp_path), roles={})
    router = Router(store=TaskStore(tmp_path / "router.db"))
    server = McpServer(router, project_config=config)
    waiting = server.call("agent_run_shell", {"role": "develop", "command": "echo permission-test", "confirmed": False})
    assert waiting["status"] == "waiting_approval"
    denied = server.call("agent_run_shell", {"role": "review", "command": "echo blocked", "confirmed": True})
    assert denied["status"] == "denied"
    executed = server.call("agent_run_shell", {"role": "develop", "command": "echo permission-test", "confirmed": True})
    assert executed["status"] == "completed"
    assert executed["return_code"] == 0


def test_submit_returns_run_id(tmp_path) -> None:
    router = Router(store=TaskStore(tmp_path / "router.db"))
    router.register_provider(MockAdapter(response="background result"))
    server = McpServer(router)
    submitted = server.call("agent_submit", {"prompt": "background", "provider": "mock"})
    assert submitted["run_id"]


def test_role_and_model_selection_are_agent_neutral(tmp_path) -> None:
    config = ProjectConfig(
        project_id="demo", root=str(tmp_path), default_provider="mock", default_model="mock-default",
        roles={"plan": {"provider": "mock", "model": "mock-default"}, "review": {"provider": "mock", "model": "mock-default"}},
    )
    router = Router(store=TaskStore(tmp_path / "router.db"))
    router.register_provider(MockAdapter())
    server = McpServer(router, project_config=config)
    roles = server.call("agent_list_roles", {})
    assert [item["role"] for item in roles] == ["plan", "review"]
    options = server.call("agent_list_model_options", {"role": "plan"})
    assert options["options"][0]["provider"] == "mock"
    selected = server.call("agent_select_model", {"role": "plan", "provider": "mock", "model": "mock-default"})
    assert selected["temporary"] is True
    cleared = server.call("agent_clear_model_selection", {"role": "plan"})
    assert cleared["cleared"] is True
    assert server.temporary_selections == {}

