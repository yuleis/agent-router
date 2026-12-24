import threading
import time

import pytest

from agent_router.adapters import MockAdapter, OpenAICompatibleAdapter
from agent_router.config import ProjectConfig
from agent_router.mcp_server import McpServer
from agent_router.router import Router
from agent_router.storage import TaskStore
from agent_router.models import ContextPackage
from agent_router.workflow import WorkflowEngine


def test_worker_failure_after_save_can_be_recovered(tmp_path, monkeypatch):
    router = Router({"mock":MockAdapter()},TaskStore(tmp_path/"db"))
    engine = WorkflowEngine(router)
    wid = engine.start("hello", kind="bugfix", simulate=True).workflow_id
    def broken(*args,**kwargs):
        raise RuntimeError("private data")
    monkeypatch.setattr(engine,"_finish",broken)
    pending = engine.advance(wid,action="approve",confirmed=True)
    assert pending.status=="recovery_required" and "private" not in str(pending.runs)
    other = WorkflowEngine(router)
    result = other.advance(wid,action="recover",confirmed=True,revision=pending.revision)
    assert result.status=="review_pending" and len(result.runs)==1


def test_permissions_and_reload(tmp_path):
    path = tmp_path / "project.json"
    server = McpServer(Router(), project_config=ProjectConfig("demo", str(tmp_path)), project_config_path=path)
    write = dict(role="develop",file_path="sample",content="test",confirmed="false")
    shell = dict(role="develop",command="echo test",confirmed=1)
    assert server.write_file(write)["status"]=="waiting_approval"
    assert server.run_shell(shell)["status"]=="waiting_approval"
    path.write_text('{"project_id":"a","root":".","roles":{"develop":{"permission_mode":"read_only"}}}')
    server.reload_config()
    path.write_text('{"project_id":"a","root":".","roles":{"develop":{"permission_mode":"typo"}}}')
    with pytest.raises(ValueError):
        server.reload_config()
    assert not server.call("agent_check_permission",dict(role="develop",action="filesystem.write"))["allowed"]
    assert server.write_file(dict(write,confirmed=True))["status"]=="denied"
    assert server.run_shell(dict(shell,confirmed=True))["status"]=="denied"
    assert not (tmp_path/"sample").exists()


@pytest.mark.parametrize("control", ["cancel","pause","withdraw"])
def test_live_control_another_connection(tmp_path, control):
    gate = threading.Event()

    class Blocking(MockAdapter):
        def stream(self, *args):
            gate.wait(5)
            yield from super().stream(*args)

    def connect():
        return McpServer(Router({"mock": Blocking()}, TaskStore(tmp_path/"w.db")),
                         project_config=ProjectConfig("test",str(tmp_path)))

    one, two = connect(), connect()
    start = one.call("agent_workflow_start",dict(kind="bugfix",request="example",simulate=True))
    wid = start["workflow_id"]
    def act(server, rev, action, **kwargs):
        return server.call("agent_workflow_advance",dict(workflow_id=wid,revision=rev,action=action,**kwargs))
    try:
        run = act(one, start["revision"],"approve",confirmed=True,background=True)
        rev = run["revision"]
        action = "pause" if control=="withdraw" else control
        assert act(two,rev,action)["pending_control"] == action
        if control=="withdraw":
            assert act(two,rev,"resume")["pending_control"] is None
        if control=="cancel":
            with pytest.raises(ValueError):
                act(two,rev,"resume")
    finally:
        gate.set()
    for _ in range(120):
        flow = two.call("agent_workflow_status",dict(workflow_id=wid))
        if flow["status"] not in ("running","review_pending"):
            break
        time.sleep(0.025)
    assert flow["pending_control"] is None
    if control == "pause":
        assert flow["status"]=="paused" and flow["paused_from"]=="review_pending"
        assert len(flow["runs"])==1
        flow = act(two,flow["revision"],"resume")
    if control == "cancel":
        assert flow["status"]=="cancelled" and len(flow["runs"])==1
    else:
        assert flow["status"]=="completed" and len(flow["runs"])==2


def test_compact_and_context(tmp_path):
    router=Router({"mock":MockAdapter()},TaskStore(tmp_path/"db"))
    server=McpServer(router)
    ctx=ContextPackage(request="private",conversation_summary="private",
                       relevant_files=["page.py","page.py"],decisions=["yes","no","yes"])
    assert ctx.render().count("private")==1 and ctx.render().count("page.py")==1
    assert ctx.render().count("yes")==2
    result=server.call("agent_start",dict(prompt="test",context=ctx.to_dict()))
    assert "context" not in result
    assert router.store.get_task(result["run_id"]).context == ctx
    flow=server.call("agent_workflow_start",dict(request="private",simulate=True))
    result=server.call("agent_workflow_advance",dict(workflow_id=flow["workflow_id"],
           action="approve",confirmed=True,revision=flow["revision"],compact=True))
    assert "plan" not in result["artifacts"] and "review" in result["artifacts"]
    full=server.call("agent_workflow_status",dict(workflow_id=flow["workflow_id"]))
    assert "plan" in full["artifacts"] and len(full["runs"])==3 and full["totals"]==result["totals"]


def test_usage_and_truncated_stream(tmp_path):
    api=OpenAICompatibleAdapter("local","https://example.test","",["model"])
    line=b'data: {"choices":[{"delta":{"content":"a"}}]}'
    with pytest.raises(RuntimeError,match="before completion"):
        list(api._stream_sse([line],""))
    with pytest.raises(RuntimeError,match="length"):
        list(api._stream_sse([line,b'data: {"choices":[{"finish_reason":"length"}]}'],""))
    chunks=list(api._stream_sse([line,b'data: {"usage":{"prompt_tokens":8,"completion_tokens":3,"prompt_tokens_details":{"cached_tokens":5}}}',b'data: [DONE]'],""))
    usage=chunks[-1].usage
    assert usage.total_tokens==11 and usage.cached_input_tokens==5
    router=Router({"mock":MockAdapter()},TaskStore(tmp_path/"db"))
    task=router.start_task("hello",provider="mock")
    task.usage=usage
    router.store.save_task(task)
    assert router.store.get_task(task.run_id).usage==usage
