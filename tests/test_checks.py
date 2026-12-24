import json

from agent_router.file_checks import fingerprint, compare
from agent_router.adapters import CodexCliAdapter, ProviderChunk
from agent_router.config import ProjectConfig
from agent_router.router import Router
from agent_router.storage import TaskStore
from agent_router.workflow import WorkflowEngine


def test_host_baseline_survives_reconnect(tmp_path):
    from agent_router.adapters import MockAdapter
    api = MockAdapter("proposal")
    api.name, api.kind = "api", "api_model"
    store = TaskStore(tmp_path/"test.db")
    cfg = ProjectConfig("demo", str(tmp_path), roles={"develop":{"provider":"api"}})
    providers = {"api":api, "mock":MockAdapter()}
    engine = WorkflowEngine(Router(providers, store), cfg)
    (tmp_path/"a.py").write_text("old")
    flow = engine.start("fix", kind="bugfix", context={"relevant_files":["a.py","b.py","providers.json"]})
    assert engine.progress(flow)["awaiting_approval"]
    waiting = engine.advance(flow.workflow_id, action="approve", confirmed=True)
    assert waiting.status == "waiting_implementation"
    assert "host_baseline" not in engine.view(waiting)
    assert waiting.host_baseline["providers.json"] == "skipped"
    (tmp_path/"a.py").write_text("changed")
    (tmp_path/"b.py").write_text("new")
    engine = WorkflowEngine(Router(providers, store), cfg)
    done = engine.advance(flow.workflow_id, action="report", implementation_notes="fixed",
                          changed_files=["a.py"], test_results=["test passed"])
    info = engine.view(done, compact=True)
    assert not info["awaiting_approval"] and done.status == "completed"
    assert info["latest_development"]["file_checks"] == {
        "a.py":"modified", "b.py":"created", "providers.json":"skipped"}
    assert not engine.load(flow.workflow_id).host_baseline


def test_bounded_comparison(tmp_path):
    (tmp_path/"old").write_text("original")
    names = ["new", "old", "missing", "../escape", "providers.json", ".env", str(tmp_path/"old")]
    before = {name: fingerprint(tmp_path, name) for name in names}
    (tmp_path/"old").unlink()
    (tmp_path/"new").write_text("new")
    assert list(compare(tmp_path, before).values()) == ["created","deleted","missing"] + ["skipped"]*4


def test_review_receives_actual_checks(tmp_path, monkeypatch):
    adapter = CodexCliAdapter(cwd=str(tmp_path))
    router = Router({adapter.name: adapter}, TaskStore(tmp_path/"test.db"))
    engine = WorkflowEngine(router, ProjectConfig("demo", str(tmp_path), default_provider=adapter.name))
    (tmp_path/"page.py").write_text("original")
    (tmp_path/"test.py").write_text("unchanged test")
    def execute(prompt, model, context, **kwargs):
        if kwargs["allow_write"]:
            (tmp_path/"page.py").write_text("new contents")
        else:
            assert "modified" in context.render() and "unchanged" in context.render()
            assert "new contents" not in context.render()
        yield ProviderChunk(text=json.dumps(dict(summary="ok", status="completed", verdict="pass",
                                                 changed_files=["page.py"], test_results=["ok"])))
    monkeypatch.setattr(adapter, "execute", execute)
    flow = engine.start("fix", kind="bugfix", context={"relevant_files":["page.py","test.py"]})
    assert engine.view(flow)["relevant_files"] == ["page.py","test.py"]
    done = engine.advance(flow.workflow_id, action="approve", confirmed=True)
    assert done.status == "completed"
    assert engine.load(flow.workflow_id).runs[0]["file_checks"] == {"page.py":"modified","test.py":"unchanged"}
