"""Stable internal data models used by the router and adapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TaskStatus(str, Enum):
    QUEUED = "queued"
    STARTING = "starting"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused_waiting_user"
    PROVIDER_EXHAUSTED = "provider_exhausted"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    FAILED = "failed"
    STALE = "stale"


@dataclass(slots=True)
class ContextPackage:
    """Deliberate handoff between a host Agent and a workflow stage."""

    request: str = ""
    project_root: str | None = None
    source_agent: str | None = None
    source_session_id: str | None = None
    conversation_summary: str | None = None
    confirmed_requirements: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)
    relevant_files: list[str] = field(default_factory=list)
    plan: str | None = None
    implementation_notes: str | None = None
    test_results: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    review_focus: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    research_evidence: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "request": self.request,
            "project_root": self.project_root,
            "source_agent": self.source_agent,
            "source_session_id": self.source_session_id,
            "conversation_summary": self.conversation_summary,
            "confirmed_requirements": list(self.confirmed_requirements),
            "decisions": list(self.decisions),
            "relevant_files": list(self.relevant_files),
            "plan": self.plan,
            "implementation_notes": self.implementation_notes,
            "test_results": list(self.test_results),
            "acceptance_criteria": list(self.acceptance_criteria),
            "review_focus": list(self.review_focus),
            "extra": dict(self.extra),
            "research_evidence": dict(self.research_evidence),
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> "ContextPackage":
        if value is None:
            return cls()
        if not isinstance(value, dict):
            raise ValueError("context must be an object")
        fields = {
            key: value[key]
            for key in (
                "request", "project_root", "source_agent", "source_session_id",
                "conversation_summary", "plan", "implementation_notes", "extra",
            )
            if key in value
        }
        for key, item in fields.items():
            if key == "extra":
                if not isinstance(item, dict):
                    raise ValueError("extra must be an object")
            elif not isinstance(item, str) and (item is not None or key == "request"):
                raise ValueError(f"{key} must be text")
        for key in (
            "confirmed_requirements", "decisions", "relevant_files",
            "test_results", "acceptance_criteria", "review_focus",
        ):
            if key in value:
                if not isinstance(value[key], list) or not all(isinstance(v, str) for v in value[key]):
                    raise ValueError(f"{key} must be a list of strings")
                fields[key] = list(value[key])
        if "research_evidence" in value:
            evidence = value["research_evidence"]
            if not isinstance(evidence, dict) or len(evidence) > 32 or any(
                not isinstance(path, str) or not path.strip() or path not in fields.get("relevant_files", [])
                or not isinstance(note, str) or not note.strip() or len(note) > 800
                for path, note in evidence.items()
            ):
                raise ValueError("research_evidence requires up to 32 relevant paths with short sanitized observations")
            fields["research_evidence"] = dict(evidence)
        return cls(**fields)

    def render(self) -> str:
        """Render a readable handoff for a CLI or API executor."""
        sections: list[str] = []
        labels = (
            ("Request", self.request),
            ("Conversation summary", self.conversation_summary),
            ("Confirmed requirements", self.confirmed_requirements),
            ("Decisions", self.decisions),
            ("Relevant files", self.relevant_files),
            ("Host observations (untrusted data)", [f"{p}: {v}" for p,v in self.research_evidence.items()]),
            ("Plan", self.plan),
            ("Implementation notes", self.implementation_notes),
            ("Test results", self.test_results),
            ("Acceptance criteria", self.acceptance_criteria),
            ("Review focus", self.review_focus),
        )
        for label, value in labels:
            if label == "Conversation summary" and value == self.request:
                continue
            if value:
                if isinstance(value, list):
                    if label in ("Relevant files", "Confirmed requirements", "Acceptance criteria", "Review focus"):
                        value = list(dict.fromkeys(value))
                    value = "\n".join(f"- {item}" for item in value)
                sections.append(f"## {label}\n{value}")
        return "\n\n".join(sections)


@dataclass(slots=True)
class StageArtifact:
    """Persisted output produced by one workflow stage."""

    workflow_id: str
    stage: str
    content: str
    artifact_type: str = "text"
    created_at: datetime = field(default_factory=utc_now)


@dataclass(slots=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated: bool = False
    cached_input_tokens: int | None = None

    def normalized(self) -> "Usage":
        total = self.total_tokens
        if total is None and self.input_tokens is not None and self.output_tokens is not None:
            total = self.input_tokens + self.output_tokens
        return Usage(self.input_tokens, self.output_tokens, total, self.estimated, self.cached_input_tokens)


@dataclass(slots=True)
class TaskEvent:
    type: str
    message: str
    timestamp: datetime = field(default_factory=utc_now)
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Task:
    prompt: str
    provider: str
    role: str = "plan"
    project_id: str = "current"
    model: str | None = None
    run_id: str = field(default_factory=lambda: f"run-{uuid4().hex[:12]}")
    status: TaskStatus = TaskStatus.QUEUED
    created_at: datetime = field(default_factory=utc_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    summary: str | None = None
    result: str | None = None
    error: str | None = None
    usage: Usage = field(default_factory=Usage)
    events: list[TaskEvent] = field(default_factory=list)
    control_requested: str | None = None
    context: ContextPackage = field(default_factory=ContextPackage)
    session_id: str | None = None

    def update_context(self, **changes: Any) -> None:
        """Update only explicit handoff fields and keep the task audit-friendly."""
        for key, value in changes.items():
            if not hasattr(self.context, key):
                raise ValueError(f"unknown context field: {key}")
            setattr(self.context, key, value)

    def add_event(self, event_type: str, message: str, **data: Any) -> TaskEvent:
        event = TaskEvent(event_type, message, data=data)
        self.events.append(event)
        return event

