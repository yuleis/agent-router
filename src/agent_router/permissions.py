"""Permission policy primitives shared by providers and future tool runners."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PermissionMode(str, Enum):
    PLAN = "plan"
    DEVELOP = "develop"
    REVIEW = "review"


class PermissionAction(str, Enum):
    FILE_READ = "filesystem.read"
    FILE_WRITE = "filesystem.write"
    FILE_DELETE = "filesystem.delete"
    SHELL_EXECUTE = "shell.execute"
    PACKAGE_INSTALL = "package.install"
    NETWORK_REQUEST = "network.request"
    DATABASE_READ = "database.read"
    DATABASE_WRITE = "database.write"
    GIT_COMMIT = "git.commit"
    GIT_PUSH = "git.push"


@dataclass(frozen=True, slots=True)
class PermissionDecision:
    action: PermissionAction
    allowed: bool
    requires_confirmation: bool
    reason: str


class PermissionPolicy:
    """Default conservative policy. Project configuration can override it later."""

    def decide(self, mode: PermissionMode | str, action: PermissionAction | str) -> PermissionDecision:
        selected_mode = PermissionMode(mode)
        selected_action = PermissionAction(action)

        if selected_action is PermissionAction.FILE_READ:
            return PermissionDecision(selected_action, True, False, "project reads are allowed")

        if selected_mode in {PermissionMode.PLAN, PermissionMode.REVIEW}:
            return PermissionDecision(selected_action, False, False, f"{selected_mode.value} mode is read-only")

        if selected_action in {
            PermissionAction.FILE_WRITE,
            PermissionAction.SHELL_EXECUTE,
            PermissionAction.PACKAGE_INSTALL,
            PermissionAction.NETWORK_REQUEST,
            PermissionAction.DATABASE_READ,
        }:
            return PermissionDecision(selected_action, True, True, "develop mode requires confirmation")

        return PermissionDecision(selected_action, False, True, "action is blocked by the default policy")

