"""Project and machine configuration loading without embedded secrets."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class ProjectConfig:
    project_id: str
    root: str
    default_provider: str = "mock"
    default_model: str | None = None
    allowed_providers: list[str] = field(default_factory=list)
    roles: dict[str, dict[str, Any]] = field(default_factory=dict)
    permissions: dict[str, Any] = field(default_factory=dict)

    def executor_issue(self, kind: str, role: str) -> str | None:
        if kind == "mock":
            return None
        if self.permissions.get("allow_network") is False:
            return "allow_network is disabled for this project"
        if kind == "agent_runtime":
            if self.permissions.get("allow_shell") is False:
                return "allow_shell is disabled for this project"
            if role == "develop" and (self.permissions.get("allow_file_write") is False or
                                      self.roles.get(role, {}).get("permission_mode") == "read_only"):
                return "development writes are disabled for this project"
        return None


@dataclass(slots=True)
class ProviderProfile:
    """Local API credentials or Codex runtime configuration."""

    id: str
    name: str
    protocol: str
    base_url: str
    api_key: str | None = None
    models: list[str] = field(default_factory=list)
    default_model: str | None = None
    enabled: bool = True
    timeout_seconds: float = 60.0
    kind: str = "api_model"
    command: str | None = None
    cwd: str | None = None
    capabilities: dict[str, Any] = field(default_factory=dict)
    windows_sandbox: str | None = None


def load_provider_profiles(path: str | Path) -> list[ProviderProfile]:
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    raw_profiles = data.get("providers", data) if isinstance(data, dict) else data
    if not isinstance(raw_profiles, list):
        raise ValueError("provider configuration must contain a providers list")
    profiles: list[ProviderProfile] = []
    for raw in raw_profiles:
        if not isinstance(raw, dict):
            raise ValueError("each provider profile must be an object")
        provider_id = raw.get("id")
        if not isinstance(provider_id, str) or not provider_id:
            raise ValueError("provider id must be a non-empty string")
        kind = raw.get("kind", "api_model")
        if kind == "codex_cli":
            kind = "agent_runtime"
        protocol = raw.get("protocol", "openai-compatible" if kind == "api_model" else "cli")
        if provider_id in ("mock", "mock-slow") or any(p.id == provider_id for p in profiles):
            raise ValueError(f"reserved or duplicate provider id: {provider_id}")
        if kind not in {"api_model", "agent_runtime"}:
            raise ValueError(f"unsupported provider kind: {kind}")
        if kind == "api_model" and protocol != "openai-compatible":
            raise ValueError(f"unsupported provider protocol: {protocol}")
        if kind == "agent_runtime" and protocol != "cli":
            raise ValueError(f"unsupported agent runtime protocol: {protocol}")
        base_url = raw.get("base_url")
        if kind == "api_model" and (not isinstance(base_url, str) or not base_url):
            raise ValueError(f"provider {provider_id} requires base_url")
        if type(raw.get("enabled", True)) is not bool:
            raise ValueError("provider enabled must be boolean")
        if kind == "agent_runtime" and (not isinstance(raw.get("command","codex"), str) or not raw.get("command","codex").strip()):
            raise ValueError("runtime command must be text")
        models = raw.get("models", [])
        if not isinstance(models, list) or not all(isinstance(item, str) for item in models):
            raise ValueError(f"provider {provider_id} models must be a list of strings")
        profiles.append(ProviderProfile(
            id=provider_id,
            name=str(raw.get("name", provider_id)),
            protocol=protocol,
            base_url=(base_url or "").rstrip("/"),
            api_key=raw.get("api_key"),
            models=models,
            default_model=raw.get("default_model"),
            enabled=bool(raw.get("enabled", True)),
            timeout_seconds=float(raw.get("timeout_seconds", 3600 if kind == "agent_runtime" else 60)),
            kind=kind,
            command=raw.get("command"),
            cwd=raw.get("cwd"),
            capabilities=dict(raw.get("capabilities", {})),
            windows_sandbox=raw.get("windows_sandbox"),
        ))
    return profiles


def load_project_config(path: str | Path) -> ProjectConfig:
    config_path = Path(path)
    with config_path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError("project configuration must be a JSON object")
    project_id = data.get("project_id")
    root = data.get("root")
    if not isinstance(project_id, str) or not project_id:
        raise ValueError("project_id must be a non-empty string")
    if not isinstance(root, str) or not root:
        raise ValueError("root must be a non-empty string")
    allowed = data.get("allowed_providers", [])
    if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
        raise ValueError("allowed_providers must be a list of strings")
    roles = data.get("roles", {})
    if not isinstance(roles, dict) or not all(isinstance(r, dict) for r in roles.values()):
        raise ValueError("roles must be an object of role settings")
    for role, settings in roles.items():
        if "glm_fix_effort" in settings and (role != "review" or settings["glm_fix_effort"] not in
                                             ("default", "low", "high", "max")):
            raise ValueError("roles.review.glm_fix_effort must be default, low, high or max")
        if "full_fix_context" in settings and type(settings["full_fix_context"]) is not bool:
            raise ValueError(f"full_fix_context must be a boolean for {role}")
        if settings.get("permission_mode") not in (None, "read_only", "confirm_writes"):
            raise ValueError(f"invalid permission_mode for {role}")
    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict):
        raise ValueError("permissions must be an object")
    for flag in ("allow_shell", "allow_file_write", "allow_network"):
        if flag in permissions and type(permissions[flag]) is not bool:
            raise ValueError(f"{flag} must be a boolean")
    return ProjectConfig(
        project_id=project_id,
        root=str((config_path.parent / root).resolve()),
        default_provider=data.get("default_provider", "mock"),
        default_model=data.get("default_model"),
        allowed_providers=allowed,
        roles=data.get("roles", {}),
        permissions=data.get("permissions", {}),
    )


def resolve_project_selection(
    config: ProjectConfig | None,
    *,
    role: str,
    provider: str | None,
    model: str | None,
) -> tuple[str, str | None]:
    """Resolve explicit task values over role and project defaults."""
    if provider is not None or model is not None:
        selected_provider = provider or (config.default_provider if config else "mock")
        selected_model = model or (config.default_model if config else None)
        return selected_provider, selected_model
    if config is not None:
        role_config = config.roles.get(role, {})
        selected_provider = role_config.get("provider", config.default_provider)
        selected_model = role_config.get("model", config.default_model if selected_provider == config.default_provider else None)
        return selected_provider, selected_model
    return "mock", "mock-default"

