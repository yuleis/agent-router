"""Official MCP SDK server used by Claude Code integration tests."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .adapters import MockAdapter
from .router import Router
from .storage import TaskStore


def _task_view(task: Any) -> dict[str, Any]:
    return {
        "run_id": task.run_id,
        "status": task.status.value,
        "provider": task.provider,
        "role": task.role,
        "project_id": task.project_id,
        "model": task.model,
        "summary": task.summary,
        "result": task.result,
        "error": task.error,
        "usage": {
            "input_tokens": task.usage.input_tokens,
            "output_tokens": task.usage.output_tokens,
            "total_tokens": task.usage.total_tokens,
            "estimated": task.usage.estimated,
        },
    }


def create_server() -> FastMCP:
    database = Path(os.environ.get("AGENT_ROUTER_DB", "agent-router.db"))
    router = Router(store=TaskStore(database))
    router.register_provider(MockAdapter())
    server = FastMCP("agent-router")

    @server.tool()
    def agent_list_providers() -> list[dict[str, Any]]:
        """List the providers configured for this Router instance."""
        return router.list_providers()

    @server.tool()
    def agent_start(
        prompt: str,
        provider: str = "mock",
        role: str = "plan",
        project_id: str = "current",
        model: str | None = None,
    ) -> dict[str, Any]:
        """Start a Router task and return its current result."""
        task = router.start_task(
            prompt,
            provider=provider,
            role=role,
            project_id=project_id,
            model=model,
        )
        list(router.run_task(task.run_id))
        return _task_view(task)

    @server.tool()
    def agent_status(run_id: str) -> dict[str, Any]:
        """Return the status and usage for a Router task."""
        return _task_view(router.status(run_id))

    @server.tool()
    def agent_events(run_id: str) -> list[dict[str, Any]]:
        """Return the audit events for a Router task."""
        task = router.status(run_id)
        return [
            {
                "type": event.type,
                "message": event.message,
                "timestamp": event.timestamp.isoformat(),
                "data": event.data,
            }
            for event in task.events
        ]

    @server.tool()
    def agent_result(run_id: str) -> dict[str, Any]:
        """Return the result and summary for a Router task."""
        task = router.status(run_id)
        return {
            "run_id": run_id,
            "status": task.status.value,
            "result": task.result,
            "summary": task.summary,
            "error": task.error,
        }

    @server.tool()
    def agent_cancel(run_id: str) -> dict[str, Any]:
        """Cancel a Router task."""
        return _task_view(router.cancel_task(run_id))

    return server


def main() -> None:
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()

