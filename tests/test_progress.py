import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from agent_router.adapters import MockAdapter
from agent_router.config import ProjectConfig
from agent_router.mcp_server import McpServer
from agent_router.router import Router
from agent_router.storage import TaskStore
from agent_router.workflow import WorkflowEngine


def test_same_stdio_connection_reads_live_progress(tmp_path):
    project = tmp_path / "project.json"
    project.write_text(json.dumps({"project_id":"sample", "root":".","default_provider":"mock-slow"}))
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]/"src"),
               AGENT_ROUTER_PROJECT_CONFIG=str(project), AGENT_ROUTER_PROVIDERS=str(tmp_path/"missing"))
    process = subprocess.Popen([sys.executable, "-u", "-m", "agent_router.mcp_server"],
                               cwd=tmp_path, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               text=True, encoding="utf8")
    timer = threading.Timer(12, process.kill)
    timer.start()
    def call(name, **arguments):
        packet = {"id":1, "jsonrpc":"2.0", "method":"tools/call",
                  "params":{"name":"agent_workflow_"+name,"arguments":arguments}}
        process.stdin.write(json.dumps(packet)+"\n")
        process.stdin.flush()
        return json.loads(json.loads(process.stdout.readline())["result"]["content"][0]["text"])
    try:
        start = call("start", request="private prompt", background=True)
        assert start["status"] == "running"
        wid = start["workflow_id"]
        for _ in range(35):
            progress = call("progress", workflow_id=wid)
            if progress["runs"][0].get("output_chunks"):
                break
            time.sleep(0.1)
        assert progress["runs"][0]["last_event"] == "output.delta"
        assert progress["runs"][0]["event_age_ms"] >= 0
        assert progress["totals"]["execution_ms"] >= 900
        assert progress["totals"]["total_tokens"] is None
        assert progress["totals"]["missing_usage"] == 1
        assert "private prompt" not in json.dumps(progress)
        assert "artifacts" not in progress
        assert call("history")["workflows"][0]["workflow_id"] == wid
    finally:
        timer.cancel()
        process.kill()
        process.wait(timeout=5)


def test_background_pins_selection_and_requires_approval(tmp_path):
    gate = threading.Event()
    class Blocking(MockAdapter):
        name = "blocking"

        def stream(self, prompt, model=None, context=None):
            gate.wait(5)
            yield from super().stream(prompt, model, context)
    router = Router(store=TaskStore(tmp_path/"db"))
    router.register_provider(Blocking())
    router.register_provider(MockAdapter())
    server = McpServer(router, project_config=ProjectConfig("test",str(tmp_path)))
    server.temporary_selections.update(develop=("blocking",None), review=("blocking",None))
    start = server.call("agent_workflow_start", dict(request="demo",kind="bugfix",background=True))
    assert start["status"] == "waiting_approval" and not start["runs"]
    args = dict(workflow_id=start["workflow_id"], revision=start["revision"], action="approve", background=True)
    with pytest.raises(ValueError, match="confirmation"):
        server.call("agent_workflow_advance", args)
    args["confirmed"] = True
    try:
        running = server.call("agent_workflow_advance", args)
        assert running["status"] == "running"
        server.temporary_selections.clear()
        with pytest.raises(ValueError, match="refresh"):
            server.call("agent_workflow_advance", args)
    finally:
        gate.set()
    for _ in range(100):
        result = server.call("agent_workflow_progress", dict(workflow_id=start["workflow_id"]))
        if result["status"] not in ("running", "review_pending"):
            break
        time.sleep(0.025)
    assert result["status"] == "completed"
    assert [run["provider"] for run in result["runs"]] == ["blocking","blocking"]
    assert result["totals"]["attempts"] == 2
    assert result["totals"]["total_tokens"] == sum(r["usage"]["total_tokens"] for r in result["runs"])


def test_partial_totals_include_failed_attempt(tmp_path):
    engine = WorkflowEngine(Router(store=TaskStore(tmp_path/"db")))
    flow = engine.start("demo",kind="discuss")
    flow.runs = [dict(role="plan",run_id="a",status="failed",elapsed_ms=120),
                 dict(role="plan",run_id="b",status="completed",elapsed_ms=200,
                      usage={"input_tokens":2,"output_tokens":4,"total_tokens":6,"estimated":True}),
                 dict(role="develop",status="failed",error="configuration")]
    totals = engine.progress(flow)["totals"]
    assert engine.progress(flow)["runs"][1]["retry"]
    assert totals == dict(execution_ms=320, missing_elapsed=0, attempts=2, missing_usage=1, input_tokens=2,
                          output_tokens=4,total_tokens=6,estimated=True)
    flow.runs[1]["usage"]["cached_input_tokens"] = 1
    assert "uncached_input_tokens" not in engine.progress(flow)["totals"]
    flow.runs[0]["usage"] = dict(input_tokens=10, cached_input_tokens=6)
    assert engine.progress(flow)["totals"]["uncached_input_tokens"] == 5
    progress = engine.progress(flow)
    assert [r["usage"]["uncached_input_tokens"] for r in progress["runs"][:2]] == [4, 1]
    assert "uncached_input_tokens" not in flow.runs[0]["usage"]
    flow.runs[0]["usage"]["cached_input_tokens"] = 11
    progress = engine.progress(flow)
    assert "uncached_input_tokens" not in progress["runs"][0]["usage"]
    assert "uncached_input_tokens" not in progress["totals"]
