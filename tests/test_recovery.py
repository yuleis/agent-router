import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from agent_router.adapters import CodexCliAdapter, MockAdapter, ProviderChunk
from agent_router.config import ProjectConfig
from agent_router.router import Router
from agent_router.storage import TaskStore
from agent_router.workflow import WorkflowEngine


def engine(path):
    router = Router(store=TaskStore(path / "test.db"))
    router.register_provider(MockAdapter())
    return WorkflowEngine(router, ProjectConfig("demo", str(path)))


def test_fix_and_review(tmp_path, monkeypatch):
    core = engine(tmp_path)
    cli = CodexCliAdapter(cwd=str(tmp_path))
    core.router.register_provider(cli)
    core.config.default_provider = cli.name
    calls = []
    def execute(prompt, model, context, **kw):
        calls.append(kw["allow_write"])
        if len(calls) > 2:
            assert "off by one" in prompt and "fix only the index" in prompt
        yield ProviderChunk(text=json.dumps(dict(status="completed", summary="off by one" if len(calls)==2 else "ok",
            verdict="changes_requested" if len(calls)==2 else "pass",
            changed_files=["a.py"], test_results=["pytest ok"])))
    monkeypatch.setattr(cli, "execute", execute)
    start = core.start("demo", kind="bugfix")
    wid = start.workflow_id
    review = core.advance(wid, action="approve", confirmed=True)
    assert review.status == "needs_changes"
    with pytest.raises(ValueError):
        core.advance(wid, action="accept", confirmed=False, note="ignore")
    waiting = core.advance(wid, action="fix", note="fix only the index")
    assert waiting.status == "waiting_approval" and calls == [True,False]
    with pytest.raises(ValueError):
        core.advance(wid, action="approve")
    done = core.advance(wid, action="approve", confirmed=True)
    assert done.status == "completed" and done.review_rounds[0]["review"] == "off by one"
    assert calls == [True,False,True,False]
    assert done.artifacts["review"] == "ok"
    runs = core.progress(done)["runs"]
    assert [r["fix_round"] for r in runs] == [0,0,1,1]
    assert not any(r["retry"] for r in runs)


def test_unstructured_api_review_requires_human(tmp_path):
    core = engine(tmp_path)
    api = MockAdapter("looks good")
    api.name, api.kind = "api", "api_model"
    core.router.register_provider(api)
    core.selections["review"] = ("api",None)
    wid = core.start("demo",kind="bugfix").workflow_id
    assert core.advance(wid, action="approve", confirmed=True).status == "needs_review"
    done = core.advance(wid, action="accept", confirmed=True, note="manual check")
    assert done.artifacts["acceptance"] == "manual check"


@pytest.mark.parametrize("completed", [True,False])
def test_killed_worker(tmp_path, completed):
    core = engine(tmp_path)
    wid = core.start("demo",kind="bugfix",simulate=True).workflow_id
    code = """
import sys,time
from pathlib import Path
from test_recovery import engine
core=engine(Path.cwd())
def hang(*a,**kw):
    print("ready",flush=True)
    time.sleep(60)
if sys.argv[2]=="True":
    core._finish=hang
else:
    core.router.run_task=hang
core.advance(sys.argv[1],action="approve",confirmed=True)
"""
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(root/"src"),str(root/"tests")]))
    worker = subprocess.Popen([sys.executable,"-c",code,wid,str(completed)],cwd=tmp_path,env=env,
                              stdout=subprocess.PIPE,text=True)
    try:
        assert worker.stdout.readline().strip()=="ready"
        rev=core.load(wid).revision
        with pytest.raises(ValueError,match="still active"):
            core.advance(wid,action="recover",revision=rev,confirmed=True)
    finally:
        worker.kill()
        worker.wait(timeout=10)
    core=engine(tmp_path)
    with pytest.raises(ValueError):
        core.advance(wid,action="recover",revision=rev)
    recovered=core.advance(wid,action="recover",revision=rev,confirmed=True)
    assert len(recovered.runs)==1
    assert recovered.status == ("review_pending" if completed else "interrupted")
    if not completed:
        assert core.router.status(recovered.runs[-1]["run_id"]).status.value == "stale"
    result=core.advance(wid,action="retry")
    assert result.status == ("completed" if completed else "waiting_approval")
    assert [r["role"] for r in result.runs].count("develop")==1
