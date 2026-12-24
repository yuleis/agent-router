"""Minimal stdio JSON-RPC MCP server for the first local integration slice."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from .adapters import CodexCliAdapter, MockAdapter, OpenAICompatibleAdapter, SlowMockAdapter
from .config import ProjectConfig, load_project_config, load_provider_profiles, resolve_project_selection
from .router import Router
from .storage import TaskStore
from .tools import McpToolAdapter, ToolProfile
from .permissions import PermissionAction, PermissionPolicy, PermissionDecision
from .models import ContextPackage
from .workflow import WorkflowEngine
from .workflow_tools import WORKFLOW_TOOLS, call_workflow
from . import maven


TOOLS = [
    {"name": "agent_doctor", "description": "Check local project settings and executable availability without network requests or credentials", "inputSchema":{"type":"object"}},
    *WORKFLOW_TOOLS,
    {"name": "agent_current_models", "description": "Show effective and configured role models, overrides and issues without starting tasks", "inputSchema": {"type": "object"}},
    {"name": "agent_list_providers", "description": "List configured providers", "inputSchema": {"type": "object"}},
    {"name": "agent_list_roles", "description": "List project roles available for model selection", "inputSchema": {"type": "object"}},
    {"name": "agent_list_model_options", "description": "List model choices for a role without exposing credentials", "inputSchema": {"type": "object", "properties": {"role": {"type": "string"}}}},
    {"name": "agent_select_model", "description": "Temporarily select a role model. Copy the exact model from agent_list_model_options. A local runtime without listed models accepts an empty string.", "inputSchema": {"type": "object", "required": ["role", "provider", "model"], "properties": {"role": {"type": "string"}, "provider": {"type": "string"}, "model": {"type": "string"}}}},
    {"name": "agent_clear_model_selection", "description": "Clear a temporary model selection and return a role to project configuration", "inputSchema": {"type": "object", "properties": {"role": {"type": "string"}}}},
    {"name": "agent_reload_config", "description": "Reload providers.json and the project agent-router.json without restarting the MCP process", "inputSchema": {"type": "object"}},
    {"name": "agent_check_permission", "description": "Check whether an action is allowed for a role", "inputSchema": {"type": "object", "required": ["role", "action"], "properties": {"role": {"type": "string"}, "action": {"type": "string"}}}},
    {"name": "agent_write_file", "description": "Write a project file after explicit confirmation. Plan and review roles are read-only.", "inputSchema": {"type": "object", "required": ["role", "file_path", "content", "confirmed"], "properties": {"role": {"type": "string"}, "file_path": {"type": "string"}, "content": {"type": "string"}, "confirmed": {"type": "boolean"}}}},
    {"name": "agent_run_shell", "description": "Run a shell command after explicit confirmation. Plan and review roles are read-only.", "inputSchema": {"type": "object", "required": ["role", "command", "confirmed"], "properties": {"role": {"type": "string"}, "command": {"type": "string"}, "confirmed": {"type": "boolean"}, "timeout_seconds": {"type": "number"}}}},
    {"name": "agent_submit", "description": "Submit a task in the background and return its run_id", "inputSchema": {"type": "object", "required": ["prompt"], "properties": {"prompt": {"type": "string"}, "provider": {"type": "string"}, "role": {"type": "string"}, "project_id": {"type": "string"}, "model": {"type": "string"}, "context": {"type": "object"}, "session_id": {"type": "string"}}}},
    {"name": "agent_start", "description": "Start a task. Provider and model are optional and resolved from the project role configuration. Context is an explicit stage handoff package.", "inputSchema": {"type": "object", "required": ["prompt"], "properties": {"prompt": {"type": "string"}, "provider": {"type": "string"}, "role": {"type": "string"}, "project_id": {"type": "string"}, "model": {"type": "string"}, "context": {"type": "object"}, "session_id": {"type": "string"}}}},
    {"name": "agent_status", "description": "Get a task status", "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "agent_events", "description": "Get task events", "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "agent_result", "description": "Get a task result", "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "agent_cancel", "description": "Cancel a task", "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "agent_pause", "description": "Pause a running or queued task", "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "agent_resume", "description": "Resume a paused task in the background", "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "agent_list_tools", "description": "List tools exposed by a configured tool profile", "inputSchema": {"type": "object", "properties": {"tool_id": {"type": "string"}}}},
    {"name": "agent_call_tool", "description": "Call a read-only tool through a configured tool profile", "inputSchema": {"type": "object", "required": ["tool_id", "name"], "properties": {"tool_id": {"type": "string"}, "name": {"type": "string"}, "arguments": {"type": "object"}}}},
]


def _task_view(task: Any) -> dict[str, Any]:
    result = {
        "run_id": task.run_id, "status": task.status.value, "provider": task.provider,
        "role": task.role, "project_id": task.project_id, "model": task.model,
        "session_id": task.session_id,
        "summary": task.summary, "result": task.result, "error": task.error,
        "usage": asdict(task.usage),
        "elapsed_ms": _elapsed_ms(task),
    }
    if task.status.value == "provider_exhausted":
        event = next((e for e in reversed(task.events) if e.type == "provider.exhausted"), None)
        result["provider_limit"] = {
            "choices": ["wait", "switch_model"], "automatic_retry": False,
            "observed_at": event.timestamp.isoformat() if event else None,
            **(event.data if event else {}),
        }
    return result


def _elapsed_ms(task: Any) -> int | None:
    start = getattr(task, "started_at", None)
    if start is None:
        return None
    end = getattr(task, "finished_at", None) or datetime.now(timezone.utc)
    return max(0, int((end - start).total_seconds() * 1000))


class McpServer:
    def __init__(
        self,
        router: Router,
        tool_adapters: dict[str, McpToolAdapter] | None = None,
        project_config: ProjectConfig | None = None,
        providers_path: Path | None = None,
        project_config_path: Path | None = None,
    ) -> None:
        self.router = router
        self.tool_adapters = tool_adapters or {}
        self.project_config = project_config
        self.providers_path = providers_path
        self.project_config_path = project_config_path
        self.permission_policy = PermissionPolicy()
        self.temporary_selections: dict[str, tuple[str, str | None]] = {}
        self._connection_id = uuid4().hex

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        request_id = message.get("id")
        method = message.get("method")
        if request_id is None and method == "notifications/initialized":
            return None
        try:
            if method == "initialize":
                result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "agent-router", "version": "0.1.0"}}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = {"content": [{"type": "text", "text": json.dumps(self.call(message.get("params", {}).get("name"), message.get("params", {}).get("arguments", {})), ensure_ascii=False)}]}
            else:
                return self._error(request_id, -32601, f"method not found: {method}")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except Exception as exc:
            return self._error(request_id, -32000, str(exc))

    def call(self, name: str, arguments: dict[str, Any]) -> Any:
        if name == "agent_doctor":
            return self.diagnostics()
        if name.startswith("agent_workflow_"):
            engine = WorkflowEngine(self.router, self.project_config, self.temporary_selections)
            return call_workflow(engine, name, arguments)
        if name == "agent_list_providers":
            return self.router.list_providers()
        if name == "agent_current_models":
            return [self.current_model(item["role"]) for item in self.call("agent_list_roles", {})]
        if name == "agent_list_roles":
            roles = sorted((self.project_config.roles if self.project_config else {}).keys() or {"plan", "develop", "review"})
            return [{"index": index + 1, "role": role, "label": role} for index, role in enumerate(roles)]
        if name == "agent_list_model_options":
            role = arguments.get("role", "plan")
            return self.list_model_options(role)
        if name == "agent_select_model":
            return self.select_model(arguments)
        if name == "agent_clear_model_selection":
            role = arguments.get("role")
            if role:
                self.temporary_selections.pop(role, None)
                cleared_roles = [role]
            else:
                cleared_roles = sorted(self.temporary_selections)
                self.temporary_selections.clear()
            return {"cleared": True, "roles": cleared_roles, "uses_project_config": True}
        if name == "agent_reload_config":
            return self.reload_config()
        if name == "agent_check_permission":
            role = arguments["role"]
            action = arguments["action"]
            decision = self._permission(role, action)
            return {
                "role": role,
                "action": decision.action.value,
                "allowed": decision.allowed,
                "requires_confirmation": decision.requires_confirmation,
                "reason": decision.reason,
            }
        if name == "agent_write_file":
            return self.write_file(arguments)
        if name == "agent_run_shell":
            return self.run_shell(arguments)
        if name in {"agent_start", "agent_submit"}:
            task_arguments = dict(arguments)
            if "context" in task_arguments:
                task_arguments["context"] = ContextPackage.from_dict(task_arguments["context"])
            role = task_arguments.get("role", "plan")
            provider, model = resolve_project_selection(
                self.project_config,
                role=role,
                provider=task_arguments.get("provider"),
                model=task_arguments.get("model"),
            )
            if task_arguments.get("provider") is None and task_arguments.get("model") is None and role in self.temporary_selections:
                provider, model = self.temporary_selections[role]
            adapter = self.router.providers.get(provider)
            if adapter and task_arguments.get("provider") and not task_arguments.get("model"):
                if adapter.kind == "agent_runtime" or not self.project_config or provider != self.project_config.default_provider:
                    model = getattr(adapter, "default_model", None) or next(iter(adapter.list_models()), None)
            if issue := self._issue(provider, model, role):
                raise ValueError(issue)
            if getattr(adapter, "opencode_go", False):
                context = task_arguments.setdefault("context", ContextPackage(request=task_arguments["prompt"]))
                if not context.source_session_id:
                    context.source_session_id = task_arguments.get("session_id") or self._connection_id
            task_arguments["provider"] = provider
            task_arguments["model"] = model
            if self.project_config is not None:
                if task_arguments.get("project_id", self.project_config.project_id) != self.project_config.project_id:
                    raise ValueError("task belongs to another project")
                task_arguments["project_id"] = self.project_config.project_id
                if "context" not in task_arguments:
                    task_arguments["context"] = ContextPackage(request=task_arguments["prompt"])
                task_arguments["context"].project_root = str(Path(self.project_config.root).resolve())
            task = self.router.start_task(**task_arguments)
            if name == "agent_submit":
                task = self.router.submit_task(task.run_id)
                return _task_view(task)
            list(self.router.run_task(task.run_id))
            return _task_view(task)
        if name == "agent_list_tools":
            self._check_tool_access()
            tool_id = arguments.get("tool_id", "idea-mcp")
            adapter = self.tool_adapters[tool_id]
            return {"tool_id": tool_id, "tools": adapter.list_tools()}
        if name == "agent_call_tool":
            self._check_tool_access()
            tool_id = arguments["tool_id"]
            adapter = self.tool_adapters[tool_id]
            return adapter.call_tool(arguments["name"], arguments.get("arguments", {}))
        task = self.router.status(arguments["run_id"])
        if self.project_config and (task.project_id != self.project_config.project_id or
                (task.context.project_root and Path(task.context.project_root).resolve() != Path(self.project_config.root).resolve())):
            raise ValueError("task belongs to another project")
        if task.context.extra.get("workflow_id") and name in ("agent_pause", "agent_resume", "agent_cancel"):
            raise ValueError("use agent_workflow_advance with the workflow ID for workflow controls")
        if name == "agent_status":
            return _task_view(task)
        if name == "agent_events":
            return [{"type": event.type, "message": event.message, "timestamp": event.timestamp.isoformat(), "data": event.data} for event in task.events]
        if name == "agent_result":
            return _task_view(task)
        if name == "agent_cancel":
            return _task_view(self.router.cancel_task(task.run_id))
        if name == "agent_pause":
            return _task_view(self.router.pause_task(task.run_id))
        if name == "agent_resume":
            resumed = self.router.resume_task(task.run_id)
            return _task_view(self.router.submit_task(resumed.run_id))
        raise ValueError(f"unknown tool: {name}")

    def diagnostics(self):
        config = self.project_config
        root = Path(config.root if config else ".").resolve()
        issues = []
        if not config:
            issues.append("project_config_missing")
        if not root.is_dir():
            issues.append("project_directory_missing")
        if not self.providers_path or not self.providers_path.is_file():
            issues.append("provider_file_missing")
        elif self.providers_path.resolve().is_relative_to(root):
            issues.append("provider_file_inside_workspace")
        providers = []
        for name, adapter in sorted(self.router.providers.items()):
            if config and config.allowed_providers and name not in config.allowed_providers:
                continue
            item = {"provider":name, "kind":adapter.kind}
            if adapter.kind == "agent_runtime":
                item["cli_found"] = bool(shutil.which(adapter.command))
                if not item["cli_found"]:
                    issues.append(f"{name}: cli_missing")
            if adapter.kind == "api_model":
                item["key_present"] = bool(adapter.api_key)
                if not item["key_present"]:
                    issues.append(f"{name}: key_missing_or_local_api")
            providers.append(item)
        roles = self.call("agent_current_models", {})
        for row in roles:
            if row["configuration_error"]:
                issues.append(f"{row['role']}: configuration_error")
        build = maven.diagnostics(root)
        if build["pom_found"] and not build["launcher_found"]:
            issues.append("maven_home_missing_or_invalid")
        return {"project_id": config.project_id if config else None, "maven": build,
                "roles":roles, "providers":providers, "warnings":issues,
                "remote_checked":False}

    def _issue(self, provider: str, model: str | None = None, role: str = "plan") -> str | None:
        adapter = self.router.providers.get(provider)
        if not adapter:
            return f"unknown provider: {provider}"
        config = self.project_config
        if config and config.allowed_providers and provider not in config.allowed_providers:
            return f"{provider} is not in allowed_providers"
        if config and (issue := config.executor_issue(adapter.kind, role)):
            return issue
        if config and adapter.kind == "agent_runtime" and Path(adapter.cwd or ".").resolve() != Path(config.root).resolve():
            return "Codex working directory differs from the project root"
        models = adapter.list_models()
        if provider == "mock-slow" and model == "mock-default":
            return None
        if model and models and model not in models:
            return f"unavailable model {model} for {provider}"
        return None

    def current_model(self, role: str) -> dict[str, Any]:
        configured = resolve_project_selection(self.project_config, role=role, provider=None, model=None)
        provider, model = self.temporary_selections.get(role, configured)
        adapter = self.router.providers.get(provider)
        model = model or getattr(adapter, "default_model", None) or next(iter(adapter.list_models() if adapter else []), None)
        return {"role": role, "provider": provider, "model": model,
                "kind": getattr(adapter, "kind", None), "temporary": role in self.temporary_selections,
                "configured": {"provider": configured[0], "model": configured[1]},
                "configuration_error": self._issue(provider, model, role)}

    def list_model_options(self, role: str) -> dict[str, Any]:
        current = self.current_model(role)
        selected = current["provider"], current["model"]
        options: list[dict[str, Any]] = []
        for provider_name, adapter in sorted(self.router.providers.items()):
            if self._issue(provider_name, role=role):
                continue
            models = adapter.list_models()
            if adapter.kind == "agent_runtime" and not models:
                models = ["(local default)"]
            for model_name in models:
                options.append({
                    "index": len(options) + 1,
                    "provider": provider_name,
                    "model": model_name,
                    "selected": (provider_name, None if model_name == "(local default)" else model_name) == selected,
                })
        return {"role": role, "selected": {"provider": selected[0], "model": selected[1]}, "options": options}

    def select_model(self, arguments: dict[str, Any]) -> dict[str, Any]:
        role = arguments["role"]
        provider = arguments["provider"]
        model = arguments["model"]
        if provider not in self.router.providers:
            raise ValueError(f"unknown provider: {provider}")
        adapter = self.router.providers[provider]
        if provider == "mock-slow" and model == "mock-default":
            model = "mock-slow"
        if (adapter.kind == "agent_runtime" and not adapter.list_models()
                and model in ("(local default)", "local default", "default", "")):
            model = None
        elif model not in adapter.list_models():
            raise ValueError(f"model {model} is not available from provider {provider}")
        if issue := self._issue(provider, model, role):
            raise ValueError(issue)
        self.temporary_selections[role] = (provider, model)
        return {"selected": True, "temporary": True, "role": role, "provider": provider, "model": model}

    def _check_tool_access(self):
        if self.project_config and self.project_config.permissions.get("allow_network") is False:
            raise ValueError("allow_network disabled for this project")

    def _permission(self, role: str, action: str) -> PermissionDecision:
        decision = self.permission_policy.decide(role, action)
        if self.project_config:
            flags = {PermissionAction.FILE_WRITE: "allow_file_write", PermissionAction.FILE_DELETE: "allow_file_write",
                     PermissionAction.SHELL_EXECUTE: "allow_shell", PermissionAction.NETWORK_REQUEST: "allow_network"}
            flag = flags.get(decision.action)
            if flag and self.project_config.permissions.get(flag) is False:
                return PermissionDecision(decision.action, False, False, f"{flag} disabled for this project")
        if self.project_config and self.project_config.roles.get(role, {}).get("permission_mode") == "read_only":
            if decision.action != PermissionAction.FILE_READ:
                return PermissionDecision(decision.action, False, False, f"{role} is read-only in this project")
        return decision

    def write_file(self, arguments: dict[str, Any]) -> dict[str, Any]:
        role = arguments["role"]
        decision = self._permission(role, PermissionAction.FILE_WRITE)
        if not decision.allowed:
            return {"written": False, "status": "denied", "reason": decision.reason}
        if decision.requires_confirmation and arguments.get("confirmed") is not True:
            return {
                "written": False,
                "status": "waiting_approval",
                "requires_confirmation": True,
                "reason": decision.reason,
                "file_path": arguments["file_path"],
            }
        file_path = Path(arguments["file_path"])
        if not file_path.is_absolute():
            root = Path(self.project_config.root if self.project_config is not None else ".").resolve()
            file_path = (root / file_path).resolve()
        else:
            file_path = file_path.resolve()
            root = Path(self.project_config.root if self.project_config is not None else ".").resolve()
        try:
            file_path.relative_to(root)
        except ValueError as exc:
            raise ValueError("file_path must stay inside the configured project root") from exc
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(arguments["content"], encoding="utf-8")
        return {"written": True, "status": "completed", "file_path": str(file_path), "bytes": len(arguments["content"].encode("utf-8"))}

    def run_shell(self, arguments: dict[str, Any]) -> dict[str, Any]:
        role = arguments["role"]
        decision = self._permission(role, PermissionAction.SHELL_EXECUTE)
        if not decision.allowed:
            return {"executed": False, "status": "denied", "reason": decision.reason}
        if decision.requires_confirmation and arguments.get("confirmed") is not True:
            return {
                "executed": False,
                "status": "waiting_approval",
                "requires_confirmation": True,
                "reason": decision.reason,
                "command": arguments["command"],
            }
        root = Path(self.project_config.root if self.project_config is not None else ".").resolve()
        timeout = float(arguments.get("timeout_seconds", 60))
        try:
            completed = subprocess.run(
                arguments["command"], cwd=root, shell=True, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {"executed": False, "status": "timeout", "command": arguments["command"], "timeout_seconds": timeout}
        return {
            "executed": True,
            "status": "completed" if completed.returncode == 0 else "failed",
            "command": arguments["command"],
            "return_code": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
        }

    def reload_config(self) -> dict[str, Any]:
        """Reload configuration atomically, retaining the old state on error."""
        if self.providers_path is None and self.project_config_path is None:
            raise ValueError("configuration paths are not configured")
        new_adapters: dict[str, Any] = {
            "mock": self.router.providers.get("mock", MockAdapter()),
            "mock-slow": self.router.providers.get("mock-slow", SlowMockAdapter()),
        }
        if self.providers_path is not None and self.providers_path.exists():
            for profile in load_provider_profiles(self.providers_path):
                if profile.enabled:
                    if profile.kind == "agent_runtime" and profile.protocol == "cli":
                        new_adapters[profile.id] = CodexCliAdapter(
                            profile.id, profile.command or "codex", profile.models,
                            profile.default_model, profile.cwd, profile.timeout_seconds,
                            windows_sandbox=profile.windows_sandbox,
                        )
                    elif profile.kind == "api_model":
                        new_adapters[profile.id] = OpenAICompatibleAdapter(
                            profile.id, profile.base_url, profile.api_key, profile.models,
                            profile.default_model, profile.timeout_seconds,
                        )
        new_project_config = self.project_config
        if self.project_config_path is not None and self.project_config_path.exists():
            new_project_config = load_project_config(self.project_config_path)
        if new_project_config:
            for adapter in new_adapters.values():
                if adapter.kind == "agent_runtime" and not adapter.cwd:
                    adapter.cwd = new_project_config.root
        candidate = McpServer(Router(providers=new_adapters), project_config=new_project_config)
        changed_project = bool(self.project_config and new_project_config and
                               (self.project_config.project_id != new_project_config.project_id or
                                Path(self.project_config.root).resolve() != Path(new_project_config.root).resolve()))
        if not changed_project:
            candidate.temporary_selections = self.temporary_selections
        issues = {row["role"]: row["configuration_error"]
                  for row in candidate.call("agent_current_models", {}) if row["configuration_error"]}
        self.router.providers = new_adapters
        self.project_config = new_project_config
        if changed_project:
            self.temporary_selections.clear()
            self._connection_id = uuid4().hex
        return {
            "reloaded": True,
            "role_errors": issues,
            "project_changed": changed_project,
            "providers": sorted(new_adapters),
            "project_config_loaded": new_project_config is not None,
        }

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def main() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="strict")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="strict")
    db_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(os.environ.get("AGENT_ROUTER_DB", "agent-router.db"))
    router = Router(store=TaskStore(db_path))
    router.register_provider(MockAdapter())
    router.register_provider(SlowMockAdapter())
    providers_path = Path(os.environ.get("AGENT_ROUTER_PROVIDERS", "providers.json"))
    project_config_path = Path(os.environ.get("AGENT_ROUTER_PROJECT_CONFIG", "agent-router.json"))
    tool_adapters: dict[str, McpToolAdapter] = {}
    idea_endpoint = os.environ.get("AGENT_ROUTER_IDEA_ENDPOINT")
    if idea_endpoint:
        tool_adapters["idea-mcp"] = McpToolAdapter(
            ToolProfile(tool_id="idea-mcp", transport="streamable-http", endpoint=idea_endpoint)
        )
    server = McpServer(
        router,
        tool_adapters,
        providers_path=providers_path,
        project_config_path=project_config_path,
    )
    server.reload_config()
    for line in sys.stdin:
        if not line.strip():
            continue
        response = server.handle(json.loads(line))
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

