"""Small command-line interface for local Router smoke tests."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .adapters import CodexCliAdapter, MockAdapter, OpenAICompatibleAdapter
from .config import load_provider_profiles
from .router import Router
from .storage import TaskStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-router")
    parser.add_argument("--db", default="agent-router.db", help="SQLite database path")
    parser.add_argument("--providers", default="providers.json", help="Provider profile JSON path")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("providers", help="list providers")

    start = subparsers.add_parser("start", help="start a task")
    start.add_argument("prompt")
    start.add_argument("--provider", default="mock")
    start.add_argument("--role", default="plan")
    start.add_argument("--project", default="current")
    start.add_argument("--model")

    for name in ("status", "events", "result", "cancel"):
        command = subparsers.add_parser(name)
        command.add_argument("run_id")
    return parser


def _router(db_path: str, providers_path: str = "providers.json") -> Router:
    router = Router(store=TaskStore(Path(db_path)))
    router.register_provider(MockAdapter())
    path = Path(providers_path)
    if path.exists():
        for profile in load_provider_profiles(path):
            if profile.enabled:
                if profile.kind == "agent_runtime" and profile.protocol == "cli":
                    router.register_provider(CodexCliAdapter(
                        profile.id,
                        profile.command or "codex",
                        profile.models,
                        profile.default_model,
                        profile.cwd,
                        profile.timeout_seconds,
                        windows_sandbox=profile.windows_sandbox,
                    ))
                elif profile.kind == "api_model":
                    router.register_provider(OpenAICompatibleAdapter(
                        profile.id, profile.base_url, profile.api_key, profile.models,
                        profile.default_model, profile.timeout_seconds,
                    ))
    return router


def _task_view(task) -> dict[str, object]:
    elapsed_ms = None
    if task.started_at is not None:
        end = task.finished_at or datetime.now(timezone.utc)
        elapsed_ms = max(0, int((end - task.started_at).total_seconds() * 1000))
    return {
        "run_id": task.run_id,
        "status": task.status.value,
        "provider": task.provider,
        "role": task.role,
        "project_id": task.project_id,
        "summary": task.summary,
        "result": task.result,
        "error": task.error,
        "usage": {
            "input_tokens": task.usage.input_tokens,
            "cached_input_tokens": task.usage.cached_input_tokens,
            "output_tokens": task.usage.output_tokens,
            "total_tokens": task.usage.total_tokens,
        },
        "elapsed_ms": elapsed_ms,
    }


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    router = _router(args.db, args.providers)
    if args.command == "providers":
        print(json.dumps(router.list_providers(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "start":
        task = router.start_task(
            args.prompt,
            provider=args.provider,
            role=args.role,
            project_id=args.project,
            model=args.model,
        )
        list(router.run_task(task.run_id))
        print(json.dumps(_task_view(task), ensure_ascii=False, indent=2))
        return 0
    task = router.status(args.run_id)
    if args.command == "status":
        print(json.dumps(_task_view(task), ensure_ascii=False, indent=2))
    elif args.command == "events":
        print(json.dumps([
            {"type": event.type, "message": event.message, "timestamp": event.timestamp.isoformat(), "data": event.data}
            for event in task.events
        ], ensure_ascii=False, indent=2))
    elif args.command == "result":
        print(json.dumps({"result": task.result, "summary": task.summary, "error": task.error}, ensure_ascii=False, indent=2))
    elif args.command == "cancel":
        print(json.dumps(_task_view(router.cancel_task(args.run_id)), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

