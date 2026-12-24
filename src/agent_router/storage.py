"""SQLite persistence for router tasks and their audit events."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import ContextPackage, Task, TaskEvent, TaskStatus, Usage


def _datetime(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _parse_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class TaskStore:
    """Small SQLite store. The schema is intentionally local and versionable."""

    def __init__(self, path: str | Path = "agent-router.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.row_factory = sqlite3.Row
            yield connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    run_id TEXT PRIMARY KEY,
                    prompt TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    role TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    model TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    summary TEXT,
                    result TEXT,
                    error TEXT,
                    input_tokens INTEGER,
                    output_tokens INTEGER,
                    total_tokens INTEGER,
                    usage_estimated INTEGER NOT NULL DEFAULT 0,
                    context_json TEXT NOT NULL DEFAULT '{}',
                    session_id TEXT
                );
                CREATE TABLE IF NOT EXISTS task_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL REFERENCES tasks(run_id),
                    type TEXT NOT NULL,
                    message TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    data_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_task_events_run_id
                    ON task_events(run_id, id);
                CREATE TABLE IF NOT EXISTS workflows (
                    workflow_id TEXT PRIMARY KEY,
                    revision INTEGER NOT NULL,
                    state_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS workflow_controls (
                    workflow_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, action TEXT NOT NULL
                );
                """
            )
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(tasks)")}
            if "context_json" not in columns:
                connection.execute("ALTER TABLE tasks ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'")
            if "session_id" not in columns:
                connection.execute("ALTER TABLE tasks ADD COLUMN session_id TEXT")
            if "cached_input_tokens" not in columns:
                connection.execute("ALTER TABLE tasks ADD COLUMN cached_input_tokens INTEGER")

    def request_control(self, workflow_id: str, revision: int, action: str) -> None:
        if action not in ("pause", "cancel", "resume"):
            raise ValueError("invalid control")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT revision,json_extract(state_json,'$.status') FROM workflows WHERE workflow_id=?",
                             (workflow_id,)).fetchone()
            if not row or row[0] != revision or row[1] != "running":
                raise ValueError("workflow changed, refresh status")
            current = db.execute("SELECT action FROM workflow_controls WHERE workflow_id=? AND revision=?",
                                 (workflow_id, revision)).fetchone()
            if current and current[0] == "cancel" and action != "cancel":
                raise ValueError("cancellation already requested")
            if action == "resume":
                if not current or current[0] != "pause":
                    raise ValueError("no pending pause")
                db.execute("DELETE FROM workflow_controls WHERE workflow_id=?", (workflow_id,))
            else:
                db.execute("INSERT OR REPLACE INTO workflow_controls VALUES (?,?,?)", (workflow_id, revision, action))

    def control(self, workflow_id: str, revision: int) -> str | None:
        with self._connect() as db:
            row = db.execute("SELECT action FROM workflow_controls WHERE workflow_id=? AND revision=?",
                             (workflow_id, revision)).fetchone()
        return row[0] if row else None

    def save_workflow(self, workflow_id: str, revision: int, state: dict[str, Any]) -> int:
        """Claim a transition before starting a stage, including across MCP processes."""
        payload = json.dumps(state, ensure_ascii=False)
        with self._connect() as connection:
            if revision == 0:
                connection.execute("INSERT INTO workflows VALUES (?, 1, ?)", (workflow_id, payload))
            else:
                connection.execute("BEGIN IMMEDIATE")
                control = connection.execute("SELECT action FROM workflow_controls WHERE workflow_id=? AND revision=?",
                                             (workflow_id, revision)).fetchone()
                if control and state["status"] != "running":
                    if control[0] == "cancel":
                        state["status"] = "cancelled"
                    elif state["status"] in ("waiting_approval", "waiting_implementation", "review_pending"):
                        state["paused_from"], state["status"] = state["status"], "paused"
                    payload = json.dumps(state, ensure_ascii=False)
                    connection.execute("DELETE FROM workflow_controls WHERE workflow_id=?", (workflow_id,))
                changed = connection.execute(
                    "UPDATE workflows SET state_json=?, revision=revision+1 WHERE workflow_id=? AND revision=?",
                    (payload, workflow_id, revision),
                )
                if not changed.rowcount:
                    raise ValueError("workflow already changed, refresh status")
        return revision + 1

    def recent_workflows(self, project_id: str, root: str, limit: int, query: str) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("limit must be 1..50")
        with self._connect() as connection:
            rows = connection.execute("""
                SELECT workflow_id, revision, json_extract(state_json,'$.kind') AS kind,
                       json_extract(state_json,'$.status') AS status,
                       json_extract(state_json,'$.stage') AS stage,
                       json_extract(state_json,'$.parent_id') AS parent_id,
                       json_extract(state_json,'$.updated_at') AS updated_at,
                       json_extract(state_json,'$.simulate') AS simulate,
                       substr(json_extract(state_json,'$.context.request'),1,120) AS title
                FROM workflows
                WHERE json_extract(state_json,'$.project_id')=?
                  AND json_extract(state_json,'$.context.project_root')=?
                  AND (instr(lower(json_extract(state_json,'$.context.request')),lower(?))
                       OR workflow_id=? OR parent_id=?)
                ORDER BY updated_at DESC, rowid DESC LIMIT ?
            """, (project_id, root, query, query, query, limit)).fetchall()
        return [dict(dict(row), simulate=bool(row["simulate"])) for row in rows]

    def task_progress(self, run_id: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute("""
                SELECT status, started_at, finished_at, input_tokens, output_tokens,
                       total_tokens, usage_estimated, cached_input_tokens,
                       (SELECT type FROM task_events WHERE run_id=t.run_id ORDER BY id DESC LIMIT 1) AS event,
                       (SELECT timestamp FROM task_events WHERE run_id=t.run_id ORDER BY id DESC LIMIT 1) AS event_at,
                       (SELECT count(*) FROM task_events WHERE run_id=t.run_id AND type='output.delta') AS chunks
                FROM tasks t WHERE run_id=?
            """, (run_id,)).fetchone()
        return dict(row) if row else None

    def get_workflow(self, workflow_id: str) -> tuple[int, dict[str, Any]]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT revision, state_json FROM workflows WHERE workflow_id=?", (workflow_id,)
            ).fetchone()
        if row is None:
            raise ValueError(f"unknown workflow_id: {workflow_id}")
        return row["revision"], json.loads(row["state_json"])

    def save_task(self, task: Task) -> None:
        usage = task.usage.normalized()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO tasks (
                    run_id, prompt, provider, role, project_id, model, status,
                    created_at, started_at, finished_at, summary, result, error,
                    input_tokens, output_tokens, total_tokens, usage_estimated,
                    context_json, session_id, cached_input_tokens
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    prompt=excluded.prompt, provider=excluded.provider,
                    role=excluded.role, project_id=excluded.project_id,
                    model=excluded.model, status=excluded.status,
                    created_at=excluded.created_at, started_at=excluded.started_at,
                    finished_at=excluded.finished_at, summary=excluded.summary,
                    result=excluded.result, error=excluded.error,
                    input_tokens=excluded.input_tokens,
                    cached_input_tokens=excluded.cached_input_tokens,
                    output_tokens=excluded.output_tokens,
                    total_tokens=excluded.total_tokens,
                    usage_estimated=excluded.usage_estimated,
                    context_json=excluded.context_json,
                    session_id=excluded.session_id
                """,
                (
                    task.run_id, task.prompt, task.provider, task.role, task.project_id,
                    task.model, task.status.value, _datetime(task.created_at),
                    _datetime(task.started_at), _datetime(task.finished_at), task.summary,
                    task.result, task.error, usage.input_tokens, usage.output_tokens,
                    usage.total_tokens, int(usage.estimated),
                    json.dumps(task.context.to_dict(), ensure_ascii=False), task.session_id,
                    usage.cached_input_tokens,
                ),
            )

            existing = connection.execute(
                "SELECT COUNT(*) FROM task_events WHERE run_id = ?", (task.run_id,)
            ).fetchone()[0]
            for event in task.events[existing:]:
                connection.execute(
                    """
                    INSERT INTO task_events (run_id, type, message, timestamp, data_json)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (task.run_id, event.type, event.message, _datetime(event.timestamp),
                     json.dumps(event.data, ensure_ascii=False)),
                )

    def get_task(self, run_id: str) -> Task | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM tasks WHERE run_id = ?", (run_id,)).fetchone()
            if row is None:
                return None
            events = connection.execute(
                "SELECT type, message, timestamp, data_json FROM task_events WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
        task = Task(
            prompt=row["prompt"], provider=row["provider"], role=row["role"],
            project_id=row["project_id"], model=row["model"], run_id=row["run_id"],
            status=TaskStatus(row["status"]), created_at=_parse_datetime(row["created_at"]),
            started_at=_parse_datetime(row["started_at"]), finished_at=_parse_datetime(row["finished_at"]),
            summary=row["summary"], result=row["result"], error=row["error"],
            usage=Usage(row["input_tokens"], row["output_tokens"], row["total_tokens"], bool(row["usage_estimated"]),
                        row["cached_input_tokens"]),
            context=ContextPackage.from_dict(json.loads(row["context_json"] or "{}")),
            session_id=row["session_id"],
        )
        task.events = [
            TaskEvent(event["type"], event["message"], _parse_datetime(event["timestamp"]), json.loads(event["data_json"]))
            for event in events
        ]
        return task

