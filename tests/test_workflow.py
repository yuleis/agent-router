import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from agent_router.adapters import CodexCliAdapter, MockAdapter, ProviderChunk
from agent_router.config import ProjectConfig
from agent_router.mcp_server import McpServer
from agent_router.router import Router
from agent_router.storage import TaskStore
from agent_router.workflow import WorkflowEngine


def engine(tmp_path, **roles):
    router = Router(store=TaskStore(tmp_path / "flow.db"))
    router.register_provider(MockAdapter())
    return WorkflowEngine(router, ProjectConfig("test", str(tmp_path), roles=roles))


def test_discuss_change_history_and_project_boundary(tmp_path):
    core = engine(tmp_path)
    server = McpServer(core.router, project_config=core.config)
    start = server.call("agent_workflow_start", dict(request="分页", kind="discuss", simulate=True))
    wid = start["workflow_id"]
    assert not start["runs"] and start["status"] == "discussing"
    draft = core.advance(wid, revision=1, action="note", note="每页20")
    assert engine(tmp_path).load(wid).notes[0]["text"] == "每页20"
    with pytest.raises(ValueError, match="refresh"):
        core.change(wid, 1, "50", "减少翻页")
    change = server.call("agent_workflow_change", dict(workflow_id=wid, revision=2,
                         request="每页50", reason="减少翻页", source="口头", previous_requirement="每页20"))
    child = change["workflow_id"]
    snapshot = core.view(core.load(child), compact=True)["artifacts"]
    assert snapshot["previous_requirement"] == "每页20" and snapshot["requirement"] == "每页50"
    assert "每页20" not in core.load(child).context.render()
    assert core.load(wid) == draft
    assert change["parent_id"] == wid and change["parent_revision"] == 2 and change["simulate"]
    history = server.call("agent_workflow_history", {"query":wid})["workflows"]
    assert [row["workflow_id"] for row in history] == [child, wid]
    assert "context" not in history[0] and "artifacts" not in history[0]
    assert core.history(query="分页")["workflows"][0]["workflow_id"] == wid
    with pytest.raises(ValueError):
        core.history(limit=51)
    with pytest.raises(ValueError):
        core.advance(child, action="plan")
    planned = core.advance(child, action="plan", confirmed=True)
    assert planned.status == "waiting_approval" and len(planned.runs) == 1
    assert "减少翻页" in core.store.get_task(planned.runs[0]["run_id"]).context.render()
    other = WorkflowEngine(core.router, ProjectConfig("test", str(tmp_path/"other")))
    assert other.history()["workflows"] == []
    with pytest.raises(ValueError, match="another project"):
        other.change(wid, 2, "new", "test")


def test_last_discussion_answer_reaches_plan_once(tmp_path):
    core = engine(tmp_path)
    draft = core.start("免邮", kind="discuss", simulate=True)
    wid = draft.workflow_id
    saved = core.advance(wid, revision=1, action="note", note="付费会员")
    args = dict(action="plan", revision=saved.revision, note="实付满50元")
    with pytest.raises(ValueError, match="confirm discussion"):
        core.advance(wid, **args)
    assert core.load(wid) == saved
    planned = core.advance(wid, confirmed=True, **args)
    with pytest.raises(ValueError, match="refresh"):
        core.advance(wid, confirmed=True, **args)
    view = core.view(engine(tmp_path).load(wid), compact=True)
    assert view["discussion_notes"] == ["付费会员", "实付满50元"]
    assert view["approval_notes"] == [] and view["artifacts"]["requirement"] == "免邮"
    assert view["status"] == "waiting_approval" and len(planned.runs) == 1
    assert core.store.get_task(planned.runs[0]["run_id"]).context.decisions == view["discussion_notes"]


def test_research_stops_without_implementation(tmp_path):
    core = engine(tmp_path)
    flow = core.start("read only", kind="research", simulate=True)
    assert flow.status == "completed" and "research" in flow.artifacts
    assert [r["role"] for r in flow.runs] == ["plan"]
    with pytest.raises(ValueError):
        core.advance(flow.workflow_id, action="approve", confirmed=True)


def test_research_followup_rechecks_and_keeps_parent(tmp_path):
    core = engine(tmp_path)
    server = McpServer(core.router, project_config=core.config)
    path = tmp_path / "sample.py"
    path.write_text("a")
    parent = core.start("inspect", kind="research", context=dict(
        relevant_files=["sample.py"], conversation_summary="private notes"))
    assert parent.status == "completed"
    args = dict(workflow_id=parent.workflow_id, revision=parent.revision, kind="bugfix",
                request="repair", summary="observed a", relevant_files=["sample.py"])
    call = lambda **kw: server.call("agent_workflow_followup", {**args, **kw})
    with pytest.raises(ValueError, match="refresh"):
        call(revision=0)
    with pytest.raises(ValueError, match="paths"):
        call(relevant_files=["other.py"])
    path.write_text("b")
    with pytest.raises(ValueError, match="modified"):
        call()
    child = call(rechecked_files=["sample.py"], summary="observed b")
    assert child["status"] == "waiting_approval" and not child["runs"]
    assert child["parent_id"] == parent.workflow_id and child["parent_revision"] == parent.revision
    assert child["research_checks"] == {"sample.py": "modified"}
    assert "research_baseline" not in child
    wid = child["workflow_id"]
    saved = engine(tmp_path).load(wid)
    assert core.view(saved, compact=True)["artifacts"] == {"requirement":"repair", "research_summary":"observed b"}
    assert "observed b" in saved.context.render() and "private notes" not in saved.context.render()
    with pytest.raises(ValueError, match="confirmation"):
        core.advance(wid, action="approve", revision=saved.revision)
    path.write_text("c")
    with pytest.raises(ValueError, match="changed since draft"):
        core.advance(wid, action="approve", revision=saved.revision, confirmed=True)
    assert not core.load(wid).runs and core.load(parent.workflow_id) == parent
    path.unlink()
    with pytest.raises(ValueError, match="unavailable"):
        call()


def test_research_discussion_and_legacy_followup(tmp_path):
    core = engine(tmp_path)
    (tmp_path / "sample.py").write_text("a")
    parent = core.start("inspect", kind="research", context=dict(relevant_files=["sample.py"]))
    args = dict(kind="discuss", request="new behavior", summary="a", relevant_files=["sample.py"])
    child = core.followup(parent.workflow_id, parent.revision, **args)
    assert child.status == "discussing" and child.research_checks == {"sample.py":"unchanged"}
    assert core.view(child, compact=True)["artifacts"]["research_summary"] == "a"
    planned = core.advance(child.workflow_id, action="plan", confirmed=True, revision=child.revision)
    assert planned.status == "waiting_approval"
    parent.research_baseline.clear()
    parent.save(core.store)
    with pytest.raises(ValueError, match="unverified"):
        core.followup(parent.workflow_id, parent.revision, **args)
    with pytest.raises(ValueError, match="completed research"):
        core.followup(planned.workflow_id, planned.revision, **args)
    mock = core.start("simulate", kind="research", simulate=True, context=dict(relevant_files=["sample.py"]))
    draft = core.followup(mock.workflow_id, mock.revision, **dict(args, kind="bugfix"))
    assert draft.simulate and not draft.research_baseline
    done = core.advance(draft.workflow_id, action="approve", confirmed=True, revision=draft.revision)
    assert done.status == "completed" and [r["role"] for r in done.runs] == ["develop","review"]


def test_post_plan_decisions_survive_restart_and_reach_both_stages(tmp_path):
    core = engine(tmp_path)
    flow = core.start("mask",simulate=True)
    wid = flow.workflow_id
    with pytest.raises(ValueError, match="confirmation"):
        core.advance(wid,action="approve",note="not approved")
    saved = core.advance(wid,revision=flow.revision,action="note",note="mask local part",
                         changed_files=["sandbox/masking/masker.py"])
    assert saved.status=="waiting_approval" and len(saved.runs)==1
    other = engine(tmp_path)
    assert other.view(other.load(wid),compact=True)["approval_notes"]==["mask local part"]
    done = other.advance(wid,revision=saved.revision,action="approve",confirmed=True,note="use unittest")
    assert done.status=="completed"
    for run in done.runs[1:]:
        ctx = other.store.get_task(run["run_id"]).context
        assert "mask local part" in ctx.render() and "use unittest" in ctx.render()
        assert "not approved" not in ctx.render()
        assert ctx.relevant_files==["sandbox/masking/masker.py"]


def test_feature_handoff_and_restart(tmp_path):
    first = engine(tmp_path)
    flow = first.start("分页", context={"decisions": ["兼容旧接口"]}, simulate=True)
    assert flow.status == "waiting_approval"
    assert list(flow.artifacts) == ["requirement", "plan"]
    second = engine(tmp_path)
    with pytest.raises(ValueError, match="confirmation"):
        second.advance(flow.workflow_id, action="approve", confirmed="true")
    done = second.advance(flow.workflow_id, action="approve", confirmed=True, revision=flow.revision)
    assert done.status == "completed"
    assert [run["role"] for run in done.runs] == ["plan", "develop", "review"]
    tasks = [second.store.get_task(run["run_id"]) for run in done.runs]
    assert tasks[0].context.plan is None
    assert tasks[1].context.plan == tasks[0].result
    assert tasks[2].context.implementation_notes == tasks[1].result
    assert tasks[2].context.decisions == ["兼容旧接口"]
    assert tasks[2].context.test_results
    assert all(run["usage"]["total_tokens"] and run["elapsed_ms"] >= 0 for run in done.runs)
    with pytest.raises(ValueError, match="changed"):
        flow.save(first.store)
    with pytest.raises(ValueError, match="completed"):
        first.advance(flow.workflow_id, action="approve", confirmed=True)


def test_bugfix_pause_resume_cancel(tmp_path):
    core = engine(tmp_path)
    flow = core.start("fix", kind="bugfix", simulate=True)
    assert flow.stage == "develop" and not flow.runs
    assert core.advance(flow.workflow_id, action="pause").status == "paused"
    with pytest.raises(ValueError):
        core.advance(flow.workflow_id, action="approve", confirmed=True)
    assert core.advance(flow.workflow_id, action="resume").status == "waiting_approval"
    assert core.advance(flow.workflow_id, action="cancel").status == "cancelled"
    with pytest.raises(ValueError):
        core.advance(flow.workflow_id, action="approve", confirmed=True)


def test_api_requires_actual_report(tmp_path):
    core = engine(tmp_path, develop={"provider": "api"})
    api = MockAdapter("suggested fix")
    api.name, api.kind = "api", "api_model"
    core.router.register_provider(api)
    flow = core.start("fix", kind="bugfix")
    waiting = core.advance(flow.workflow_id, action="approve", confirmed=True)
    assert waiting.status == "waiting_implementation"
    assert core.view(waiting, compact=True)["review_candidate"][0] == "mock"
    assert "develop" not in waiting.artifacts
    with pytest.raises(ValueError):
        core.advance(flow.workflow_id, action="report", implementation_notes="suggestion")
    done = core.advance(flow.workflow_id, action="report", implementation_notes="fixed",
                        changed_files=["src/a.py"], test_results=["pytest passed"])
    assert done.status == "completed"
    review = core.store.get_task(done.runs[-1]["run_id"])
    assert review.context.implementation_notes == "fixed"
    assert review.context.relevant_files == ["src/a.py"]
    assert review.context.test_results == ["pytest passed"]


def test_no_automatic_switch_and_retry(tmp_path):
    core = engine(tmp_path)
    exhausted = MockAdapter(exhausted=True)
    exhausted.name = "limited"
    core.router.register_provider(exhausted)
    core.selections["plan"] = ("limited", "mock-default")
    flow = core.start("feature")
    assert flow.status == "provider_exhausted" and len(flow.runs) == 1
    core.selections.clear()
    retried = core.advance(flow.workflow_id, action="retry")
    assert retried.status == "waiting_approval"
    assert [run["provider"] for run in retried.runs] == ["limited", "mock"]


def test_codex_role_permissions_and_session(tmp_path, monkeypatch):
    core = engine(tmp_path)
    codex = CodexCliAdapter(cwd=str(tmp_path))
    core.router.register_provider(codex)
    core.config.default_provider = "codex-local"
    seen = []

    def execute(prompt, model, context, **kwargs):
        if context and context.extra.get("workflow_id"):
            assert context.extra["workflow_id"] in prompt
        seen.append(kwargs["allow_write"])
        yield ProviderChunk(event_type="session", data={"session_id": f"thread-{len(seen)}"})
        yield ProviderChunk(text=json.dumps({"status": "completed", "summary": "ok",
                                             "changed_files": ["a.py"],
                                             "test_results": [{"command": "pytest", "result": "passed"}]}))

    monkeypatch.setattr(codex, "execute", execute)
    flow = core.start("demo")
    assert seen == [False]
    done = core.advance(flow.workflow_id, action="approve", confirmed=True)
    assert seen == [False, True, False]
    assert done.context.test_results == ["pytest — passed"]
    assert done.context.relevant_files == ["a.py"]
    assert done.artifacts["review"] == "ok"
    assert all(core.store.get_task(r["run_id"]).context.extra["workflow_id"] == flow.workflow_id for r in done.runs)
    assert [run["session_id"] for run in done.runs] == ["thread-1", "thread-2", "thread-3"]
    assert core.store.get_task(done.runs[1]["run_id"]).session_id == "thread-2"
    server = McpServer(core.router, project_config=core.config)
    server.call("agent_start", {"prompt": "demo", "role": "develop"})
    assert not seen[-1]


@pytest.mark.parametrize("output", [
    "approval request failed",
    '{"status":"blocked","summary":"no permission"}',
    '{"status":"completed","summary":"ok","changed_files":["a.py"],"test_results":[]}',
])
def test_codex_incomplete_work_stops_before_review(tmp_path, monkeypatch, output):
    core = engine(tmp_path)
    codex = CodexCliAdapter(cwd=str(tmp_path))
    core.router.register_provider(codex)
    core.config.default_provider = codex.name
    monkeypatch.setattr(codex, "execute", lambda *a, **kw: iter([ProviderChunk(text=output)]))
    flow = core.start("fix", kind="bugfix")
    failed = core.advance(flow.workflow_id, action="approve", confirmed=True)
    assert failed.status == "failed" and failed.stage == "develop" and len(failed.runs) == 1
    task = core.store.get_task(failed.runs[0]["run_id"])
    assert task.status.value == "failed" and task.error
    assert "task.completed" not in [event.type for event in task.events]


def test_new_executor_requires_fresh_confirmation(tmp_path):
    core = engine(tmp_path)
    flow = core.start("fix", kind="bugfix")
    codex = CodexCliAdapter(cwd=str(tmp_path))
    core.router.register_provider(codex)
    core.selections["develop"] = ("codex-local", None)
    updated = core.advance(flow.workflow_id, action="approve", confirmed=True)
    assert updated.status == "waiting_approval" and not updated.runs
    assert updated.approval_target == ["codex-local", None, "agent_runtime"]
    with pytest.raises(ValueError, match="refresh status"):
        core.advance(flow.workflow_id, action="approve", confirmed=True, revision=flow.revision)


def test_simulation_never_uses_a_remote_mock_alias(tmp_path):
    core = engine(tmp_path)
    core.router.providers["mock"].kind = "api_model"
    flow = core.start("demo", simulate=True)
    assert flow.status == "failed"
    assert not core.router.tasks


def test_workflow_is_project_scoped(tmp_path):
    core = engine(tmp_path)
    flow = core.start("demo", simulate=True)
    core.config.project_id = "other-project"
    with pytest.raises(ValueError, match="another project"):
        core.advance(flow.workflow_id, action="approve", confirmed=True)


def test_mcp_stdio_across_restarts(tmp_path):
    project = tmp_path / "agent-router.json"
    project.write_text(json.dumps({"project_id": "demo", "root": ".", "default_provider": "missing"}))
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"),
               AGENT_ROUTER_PROJECT_CONFIG=str(project), AGENT_ROUTER_PROVIDERS=str(tmp_path / "empty"))

    def send(name, **arguments):
        packet = {"id": 1, "jsonrpc": "2.0", "method": "tools/call",
                  "params": {"name": name, "arguments": arguments}}
        result = subprocess.run([sys.executable, "-m", "agent_router.mcp_server"], env=env,
                                cwd=tmp_path, input=json.dumps(packet) + "\n", capture_output=True,
                                check=True, text=True, encoding="utf-8", timeout=10)
        return json.loads(json.loads(result.stdout)["result"]["content"][0]["text"])

    flow = send("agent_workflow_start", request="分页", simulate=True)
    assert flow["status"] == "waiting_approval"
    done = send("agent_workflow_advance", workflow_id=flow["workflow_id"], revision=flow["revision"],
                action="approve", confirmed=True)
    assert done["status"] == "completed"
    assert all(run["provider"] == "mock" for run in done["runs"])
    assert send("agent_workflow_status", workflow_id=flow["workflow_id"]) == done
