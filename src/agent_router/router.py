"""Minimal synchronous Router Core for the first vertical slice."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Callable, Iterator
import threading
import time

from .adapters import ProviderAdapter, ProviderExhaustedError, ProviderChunk
from .models import ContextPackage, Task, TaskStatus
from .storage import TaskStore


class Router:
    def __init__(
        self,
        providers: dict[str, ProviderAdapter] | None = None,
        store: TaskStore | None = None,
    ) -> None:
        self.providers = providers or {}
        self.tasks: dict[str, Task] = {}
        self.store = store
        self._workers: dict[str, threading.Thread] = {}

    def register_provider(self, provider: ProviderAdapter) -> None:
        self.providers[provider.name] = provider

    def list_providers(self) -> list[dict[str, object]]:
        return [
            {
                "name": name,
                "kind": getattr(adapter, "kind", "api_model"),
                "models": adapter.list_models(),
                "capabilities": adapter.capabilities.__dict__
                if hasattr(adapter.capabilities, "__dict__")
                else {
                    field: getattr(adapter.capabilities, field)
                    for field in ("streaming", "tools", "pause", "cancel", "resume", "usage")
                },
            }
            for name, adapter in sorted(self.providers.items())
        ]

    def start_task(
        self,
        prompt: str,
        *,
        provider: str,
        role: str = "plan",
        project_id: str = "current",
        model: str | None = None,
        context: ContextPackage | None = None,
        session_id: str | None = None,
    ) -> Task:
        if provider not in self.providers:
            raise ValueError(f"unknown provider: {provider}")
        task = Task(prompt, provider, role, project_id, model, context=context or ContextPackage(request=prompt), session_id=session_id)
        if getattr(self.providers[provider], "opencode_go", False) and not task.context.source_session_id:
            session = session_id or task.context.extra.get("workflow_id") or task.run_id
            task.context = replace(task.context, source_session_id=str(session))
        self.tasks[task.run_id] = task
        task.add_event("task.created", "Task created", provider=provider, role=role)
        self._persist(task)
        return task

    def run_task(self, run_id: str, *, approved_development: bool = False,
                 review_attachment: str = "",
                 reasoning_effort: str | None = None,
                 cancel_requested: Callable[[], bool] | None = None,
                 validate_result: Callable[[str], None] | None = None) -> Iterator[ProviderChunk]:
        task = self._get_task(run_id)
        if task.status not in {TaskStatus.QUEUED, TaskStatus.PAUSED, TaskStatus.PROVIDER_EXHAUSTED}:
            raise ValueError(f"task cannot run from status {task.status.value}")
        adapter = self.providers[task.provider]
        task.status = TaskStatus.STARTING
        task.started_at = task.started_at or datetime.now(timezone.utc)
        task.add_event("task.started", "Task started", provider=task.provider)
        task.status = TaskStatus.RUNNING
        self._persist(task)
        output: list[str] = []
        next_check = 0.0

        def cancelled():
            nonlocal next_check
            if cancel_requested and time.monotonic() >= next_check:
                next_check = time.monotonic() + 0.2
                if cancel_requested():
                    task.control_requested = "cancel"
            return task.control_requested == "cancel"

        try:
            if cancelled():
                chunks = ()
            elif adapter.kind == "agent_runtime":
                chunks = adapter.execute(
                    task.prompt, task.model, task.context, session_id=task.session_id,
                    allow_write=task.role == "develop" and approved_development is True,
                    cancelled=cancelled,
                )
            else:
                options = {"reasoning_effort": reasoning_effort} if reasoning_effort else {}
                chunks = adapter.stream(task.prompt + review_attachment, task.model, task.context, **options)
            for chunk in chunks:
                if cancelled():
                    task.status = TaskStatus.CANCELLED
                    task.finished_at = datetime.now(timezone.utc)
                    task.control_requested = None
                    task.add_event("task.cancelled", "Task cancelled by user")
                    self._persist(task)
                    return
                if task.control_requested == "pause":
                    task.status = TaskStatus.PAUSED
                    task.control_requested = None
                    task.add_event("task.paused", "Task paused by user")
                    self._persist(task)
                    return
                if chunk.event_type == "session" and chunk.data:
                    task.session_id = str(chunk.data["session_id"])
                    task.add_event("session.started", "Runtime session", session_id=task.session_id)
                if chunk.event_type == "runtime.stats" and chunk.data:
                    task.add_event("runtime.stats", "CLI completed item counts", **chunk.data)
                if chunk.text:
                    output.append(chunk.text)
                    task.add_event("output.delta", chunk.text)
                if chunk.usage:
                    task.usage = chunk.usage.normalized()
                self._persist(task)
                yield chunk
            if validate_result and not task.control_requested:
                validate_result("".join(output))
        except ProviderExhaustedError as exc:
            task.finished_at = datetime.now(timezone.utc)
            task.status = TaskStatus.PROVIDER_EXHAUSTED
            task.error = str(exc)
            task.summary = "额度不足或请求受限，已停止。请选择等待恢复或切换模型，未自动重试。"
            task.add_event("provider.exhausted", task.summary, **exc.details)
            self._persist(task)
            return
        except Exception as exc:
            task.finished_at = datetime.now(timezone.utc)
            task.status = TaskStatus.FAILED
            task.error = str(exc)
            task.add_event("task.failed", str(exc))
            self._persist(task)
            return
        if task.control_requested == "cancel":
            task.status = TaskStatus.CANCELLED
            task.control_requested = None
            task.finished_at = datetime.now(timezone.utc)
            task.add_event("task.cancelled", "Task cancelled by user")
            self._persist(task)
            return
        task.result = "".join(output)
        task.summary = f"{task.role} task completed using {task.provider}."
        task.status = TaskStatus.COMPLETED
        task.finished_at = datetime.now(timezone.utc)
        task.add_event("task.completed", task.summary)
        self._persist(task)

    def cancel_task(self, run_id: str) -> Task:
        task = self._get_task(run_id)
        if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.FAILED, TaskStatus.STALE}:
            return task
        task.control_requested = "cancel"
        if task.status not in {TaskStatus.RUNNING, TaskStatus.STARTING}:
            task.status = TaskStatus.CANCELLED
            task.finished_at = datetime.now(timezone.utc)
            task.control_requested = None
            task.add_event("task.cancelled", "Task cancelled by user")
        self._persist(task)
        return task

    def pause_task(self, run_id: str) -> Task:
        task = self._get_task(run_id)
        if task.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.FAILED, TaskStatus.STALE}:
            return task
        task.control_requested = "pause"
        if task.status not in {TaskStatus.RUNNING, TaskStatus.STARTING}:
            task.status = TaskStatus.PAUSED
            task.control_requested = None
            task.add_event("task.paused", "Task paused by user")
        self._persist(task)
        return task

    def resume_task(self, run_id: str) -> Task:
        task = self._get_task(run_id)
        if task.status is not TaskStatus.PAUSED:
            raise ValueError(f"task cannot resume from status {task.status.value}")
        task.control_requested = None
        task.status = TaskStatus.QUEUED
        task.add_event("task.resumed", "Task resumed by user")
        self._persist(task)
        return task

    def submit_task(self, run_id: str) -> Task:
        worker = self._workers.get(run_id)
        if worker is not None and worker.is_alive():
            return self._get_task(run_id)
        worker = threading.Thread(target=lambda: list(self.run_task(run_id)), daemon=True)
        self._workers[run_id] = worker
        worker.start()
        return self._get_task(run_id)

    def status(self, run_id: str) -> Task:
        if self.store and run_id not in self._workers:
            stored = self.store.get_task(run_id)
            if stored is not None:
                return stored
        return self._get_task(run_id)

    def _get_task(self, run_id: str) -> Task:
        task = self.tasks.get(run_id)
        if task is not None:
            return task
        if self.store is not None:
            task = self.store.get_task(run_id)
            if task is not None:
                self.tasks[run_id] = task
                return task
        raise KeyError(f"unknown run_id: {run_id}")

    def _persist(self, task: Task) -> None:
        if self.store is not None:
            self.store.save_task(task)

