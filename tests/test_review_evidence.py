import json
from unittest.mock import patch

import pytest

from agent_router.adapters import CodexCliAdapter, OpenAICompatibleAdapter, ProviderChunk
from agent_router.config import ProjectConfig
from agent_router.review_evidence import collect
from agent_router.router import Router
from agent_router.storage import TaskStore
from agent_router.workflow import WorkflowEngine, _parse_report


@pytest.mark.parametrize("fence", ["```json", "```JSON", "```"])
def test_fenced_review_complete_and_missing_sources(tmp_path, fence):
    class FencedResponse(Response):
        def read(self):
            content = fence + '\r\n{"status":"completed","summary":"ok","verdict":"pass"}\r\n```'
            return json.dumps({"choices":[{"message":{"content":content}}]}).encode()

    core = scenario(tmp_path)
    flow = core.start("fix",kind="bugfix",context={"relevant_files":["a.py"]})
    with patch("agent_router.adapters.urlopen",return_value=FencedResponse()):
        result = core.advance(flow.workflow_id, action="approve",confirmed=True)
        assert result.status == "needs_review"
        assert result.runs[-1]["review_warning"] == "incomplete_source_evidence"
        done = core.advance(flow.workflow_id, revision=result.revision, action="rereview",
                            confirmed=True, review_files=["a.py"],review_provider="reviewer")
        assert done.status == "completed" and done.artifacts["review"] == "ok"
        assert done.runs[-1]["verdict"] == "pass"


@pytest.mark.parametrize("invalid", ["before\n```json\n{}\n```", "```json\n{}\n```\nafter",
                                     "```json\n{}\n```\n```json\n{}\n```", "```json\n{}"])
def test_ambiguous_fences_are_rejected(invalid):
    with pytest.raises(ValueError):
        _parse_report(invalid)


class Response:
    headers = {"Content-Type":"application/json"}
    def __enter__(self):
        return self
    def __exit__(self,*args):
        return False
    def read(self):
        content = json.dumps(dict(status="completed",summary="verified",verdict="pass"))
        return json.dumps({"choices":[{"message":{"content":content}}]}).encode()


def scenario(root):
    cli = CodexCliAdapter(cwd=str(root))
    api = OpenAICompatibleAdapter("reviewer","https://example.test","",["test"])
    core = WorkflowEngine(Router({cli.name:cli,api.name:api},TaskStore(root/"db")),
                          ProjectConfig("demo",str(root),roles={"develop":{"provider":cli.name},
                                                               "review":{"provider":api.name}}))
    def execute(*args,**kwargs):
        assert kwargs["allow_write"]
        (root/"a.py").write_text("def marker_123(): return 42")
        yield ProviderChunk(text=json.dumps(dict(status="completed",summary="done",
            changed_files=["a.py"],test_results=["ok"])))
    cli.execute=execute
    return core


@pytest.mark.parametrize("body,status,expected", [
    ("pass", "passed", "completed"),
    ("self.fail('private_failure')", "failed", "needs_changes"),
    ("self.skipTest('skip')", "no_tests", "needs_review"),
    ("__import__('os')._exit(0)", "incomplete", "needs_review"),
])
def test_independent_verification(tmp_path, body, status, expected):
    core = scenario(tmp_path)
    (tmp_path/"test_sample.py").write_text(
        "import unittest\nclass Check(unittest.TestCase):\n    def test_case(self): " + body)
    flow = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"]})
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        done = core.advance(flow.workflow_id, revision=flow.revision, action="approve", confirmed=True,
                            verify_unittest="test_sample", review_provider="reviewer", review_files=["a.py"])
    assert done.status == expected
    compact = core.view(core.load(flow.workflow_id), compact=True)
    check = compact["latest_development"]["verification"]
    assert check["status"] == status and check["elapsed_ms"] == compact["totals"]["verification_ms"]
    assert (check["exit_code"] == 0) == (status in ("passed", "incomplete"))
    if status == "incomplete":
        assert "tests_run" not in check
    else:
        assert check["tests_run"] == 1
        assert check["failures"] == int(status == "failed")
        assert check["skipped"] == int(status == "no_tests")
    content = json.loads(http.call_args.args[0].data)["messages"][0]["content"]
    assert "test_sample" in content and "private_failure" not in content
    assert "private_failure" not in str(compact)


def test_verification_timeout(tmp_path):
    import subprocess
    core = scenario(tmp_path)
    flow = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"]})
    with patch("agent_router.adapters.urlopen", return_value=Response()), patch(
            "agent_router.workflow.subprocess.run", side_effect=subprocess.TimeoutExpired("test", 60)):
        done = core.advance(flow.workflow_id, revision=flow.revision, action="approve", confirmed=True,
                            verify_unittest="test_sample", review_provider="reviewer", review_files=["a.py"])
    assert done.status == "needs_review" and done.runs[-2]["verification"]["status"] == "timeout"


def test_verification_requires_specific_consent(tmp_path):
    core = scenario(tmp_path)
    flow = core.start("fix", kind="bugfix")
    args = dict(action="approve", confirmed=True, revision=flow.revision, verify_unittest="test_sample")
    for invalid in ({"confirmed":False}, {"revision":None}, {"action":"note"},
                    {"verify_unittest":"test_sample; echo x"}, {"verify_unittest":"../test_sample"}):
        with pytest.raises(ValueError):
            core.advance(flow.workflow_id, **(args | invalid))
    core.config.permissions["allow_shell"] = False
    with pytest.raises(ValueError):
        core.advance(flow.workflow_id, **args)
    assert not core.load(flow.workflow_id).runs


def test_maven_approval_boundary(tmp_path):
    core = scenario(tmp_path)
    flow = core.start("fix", kind="bugfix")
    args = dict(action="approve", confirmed=True, revision=flow.revision, verify_maven="lab.CheckoutTest")
    for invalid in ({"confirmed":False}, {"revision":None}, {"action":"note"}, {"verify_unittest":"test_a"}):
        with pytest.raises(ValueError):
            core.advance(flow.workflow_id, **(args | invalid))
    core.config.permissions["allow_shell"] = False
    with pytest.raises(ValueError):
        core.advance(flow.workflow_id, **args)
    assert not core.load(flow.workflow_id).runs


def test_fix_context_is_bounded_and_original_is_preserved(tmp_path):
    core = scenario(tmp_path)
    flow = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"],
                      "decisions":["user decision"],"acceptance_criteria":["important"]})
    with patch("agent_router.adapters.urlopen", return_value=Response()):
        old = core.advance(flow.workflow_id, action="approve", confirmed=True)
        old.context.plan = "p" * 4000
        old.artifacts["review"] = "r" * 3000
        old.save(core.store)
        scope = "current scope" * 150
        core.advance(flow.workflow_id, action="fix", note=scope)
        core.config.roles["review"]["full_fix_context"] = True
        done = core.advance(flow.workflow_id, action="approve", confirmed=True)
    dev, review = done.runs[-2:]
    task = core.store.get_task(dev["run_id"])
    assert len(task.context.plan) <= 1200 and scope in task.prompt
    assert task.context.decisions == ["user decision"] and task.context.acceptance_criteria == ["important"]
    assert dev["handoff"]["history_omitted_chars"] >= 5150
    assert review["handoff"]["history_omitted_chars"] == 0
    assert done.context.plan == old.context.plan and done.review_rounds[0]["review"] == "r" * 3000


@pytest.mark.parametrize("host,model,verify,files,setting,expected", [
    ("open.bigmodel.cn", "glm-5.4", True, True, "low", "low"),
    ("open.bigmodel.cn", "glm-5.4", True, True, "default", None),
    ("open.bigmodel.cn", "glm-5.4", False, True, "low", None),
    ("open.bigmodel.cn", "glm-5.4", True, False, "low", None),
    ("open.bigmodel.cn", "glm-5.3-flash", True, True, "low", None),
    ("example.test", "glm-5.4", True, True, "low", None),
])
def test_scoped_glm_effort(tmp_path, host, model, verify, files, setting, expected):
    core = scenario(tmp_path)
    core.router.providers["reviewer"] = OpenAICompatibleAdapter(
        "reviewer", "https://" + host + "/api/coding/paas/v4", "", [model])
    core.config.roles["review"]["glm_fix_effort"] = setting
    (tmp_path/"test_basic.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_ok(self): pass")
    flow = core.start("demo", kind="bugfix", context={"relevant_files":["a.py"]})
    args = dict(confirmed=True, review_provider="reviewer", review_files=["a.py"] if files else [])
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        first = core.advance(flow.workflow_id, revision=flow.revision, action="approve",
                             verify_unittest="test_basic" if verify else None, **args)
        assert json.loads(http.call_args.args[0].data).get("reasoning_effort") == expected
        assert first.runs[-1].get("reasoning_effort") == expected
        waiting = core.advance(flow.workflow_id, action="fix", note="target", changed_files=["a.py"])
        done = core.advance(flow.workflow_id, revision=waiting.revision, action="approve",
                            verify_unittest="test_basic" if verify else None, **args)
        payload = json.loads(http.call_args.args[0].data)
        assert payload.get("reasoning_effort") == expected and "thinking" not in payload
        assert done.runs[-1].get("reasoning_effort") == expected
        assert core.progress(done)["runs"][-1]["first_output_ms"] >= 0
        assert done.status == ("completed" if files else "needs_review")
        core.advance(flow.workflow_id, revision=done.revision, action="rereview", **args)
        assert "reasoning_effort" not in json.loads(http.call_args.args[0].data)


def test_feature_first_review_keeps_provider_default(tmp_path):
    from agent_router.adapters import MockAdapter
    core = scenario(tmp_path)
    core.router.register_provider(MockAdapter())
    core.router.providers["reviewer"] = OpenAICompatibleAdapter(
        "reviewer", "https://open.bigmodel.cn/api/coding/paas/v4", "", ["glm-5.4"])
    core.config.roles["review"]["glm_fix_effort"] = "low"
    (tmp_path/"test_basic.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_ok(self): pass")
    flow = core.start("feature", context={"relevant_files":["a.py"]})
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        done = core.advance(flow.workflow_id, revision=flow.revision, action="approve", confirmed=True,
                            verify_unittest="test_basic", review_provider="reviewer", review_files=["a.py"])
        assert done.status == "completed"
        assert done.runs[-2]["verification"]["status"] == "passed"
        assert "reasoning_effort" not in json.loads(http.call_args.args[0].data)


@pytest.mark.parametrize("resend", [True, False])
def test_exhausted_fix_retry_requires_new_source_consent(tmp_path, resend):
    from urllib.error import HTTPError
    core = scenario(tmp_path)
    core.router.providers["reviewer"] = OpenAICompatibleAdapter(
        "reviewer", "https://open.bigmodel.cn/api/coding/paas/v4", "", ["glm-5.4"])
    core.config.roles["review"]["glm_fix_effort"] = "low"
    (tmp_path/"test_basic.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_ok(self): pass")
    flow = core.start("demo", kind="bugfix", context={"relevant_files":["a.py"]})
    args = dict(confirmed=True, review_provider="reviewer", review_files=["a.py"])
    with patch("agent_router.adapters.urlopen", side_effect=[
            Response(), HTTPError("test", 429, "limit", {}, None), Response()]) as http:
        core.advance(flow.workflow_id, revision=flow.revision, action="approve", **args)
        waiting = core.advance(flow.workflow_id, action="fix", note="target", changed_files=["a.py"])
        stopped = core.advance(flow.workflow_id, revision=waiting.revision, action="approve",
                               verify_unittest="test_basic", **args)
        assert stopped.status == "provider_exhausted" and http.call_count == 2
        done = core.advance(flow.workflow_id, revision=stopped.revision, action="retry",
                            **(args if resend else {}))
        payload = json.loads(http.call_args.args[0].data)
        assert payload.get("reasoning_effort") == ("low" if resend else None)
        assert ("marker_123" in str(payload)) == resend
        assert done.status == ("completed" if resend else "needs_review")
        assert len(done.runs) == len(stopped.runs) + 1


@pytest.mark.parametrize("switch", [False, True])
def test_quota_interaction_and_review_resume(tmp_path, switch):
    from io import BytesIO
    from urllib.error import HTTPError
    from agent_router.mcp_server import McpServer

    core = scenario(tmp_path)
    other = OpenAICompatibleAdapter("backup", "https://backup.invalid/v1", "", ["flash"])
    core.router.register_provider(other)
    server = McpServer(core.router, project_config=core.config)
    flow = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"]})
    wid = dict(workflow_id=flow.workflow_id)
    error = HTTPError("test", 429, "limit", {"Retry-After":"1200"}, BytesIO(b"private body"))
    with patch("agent_router.adapters.urlopen", side_effect=[error, Response()]) as http:
        failed = server.call("agent_workflow_advance", dict(**wid, action="approve", confirmed=True,
            review_provider="reviewer", review_files=["a.py"], revision=flow.revision, compact=True))
        assert failed["status"] == "provider_exhausted"
        hint = failed["provider_limit"]
        assert hint["http_status"] == 429 and hint["retry_after_seconds"] == 1200
        assert hint["choices"] == ["wait", "switch_model"] and not hint["automatic_retry"]
        assert hint["retry_stage"] == "review" and "private body" not in str(failed)
        server = McpServer(Router(core.router.providers, core.store), project_config=core.config)
        for name in ("agent_workflow_progress", "agent_workflow_status"):
            info = server.call(name, wid)
            assert info["provider_limit"] == hint and info["revision"] == failed["revision"]
        for name in ("agent_status", "agent_result"):
            task = server.call(name, {"run_id":failed["runs"][0]["run_id"]})
            assert task["provider_limit"]["retry_after_seconds"] == 1200
        if switch:
            server.call("agent_select_model", {"role":"review","provider":"backup","model":"flash"})
            with pytest.raises(ValueError, match="provider changed"):
                server.call("agent_workflow_advance", dict(**wid, action="retry", confirmed=True,
                    review_provider="reviewer", review_files=["a.py"], revision=failed["revision"]))
        assert http.call_count == 1
        target = "backup" if switch else "reviewer"
        done = server.call("agent_workflow_advance", dict(**wid, action="retry", confirmed=True,
            review_provider=target, review_files=["a.py"], revision=failed["revision"]))
        assert done["status"] == "completed" and "provider_limit" not in done
        assert [r["role"] for r in done["runs"]] == ["develop", "review", "review"]
        assert done["runs"][-1]["provider"] == target and http.call_count == 2
        assert http.call_args.args[0].full_url.startswith(other.base_url) == switch


def test_research_requires_file_observations_before_api_call(tmp_path):
    core = scenario(tmp_path)
    core.config.roles["plan"] = {"provider":"reviewer"}
    context = {"relevant_files":["a.py", "spec.md"], "research_evidence":{"spec.md":"free at 5000"}}
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        with pytest.raises(ValueError, match="a.py"):
            core.start("check", kind="research", context=context)
        assert not http.called
        context["research_evidence"]["a.py"] = "line 2: subtotal > 5000"
        done = core.start("check", kind="research", context=context)
        message = json.loads(http.call_args.args[0].data)["messages"][0]["content"]
        assert "free at 5000" in message and "subtotal > 5000" in message
        assert core.load(done.workflow_id).context.research_evidence == context["research_evidence"]
        assert done.status == "completed" and len(done.runs) == 1


def test_real_http_payload_once_and_rereview(tmp_path):
    engine=scenario(tmp_path)
    flow=engine.start("fix",kind="bugfix",context={"relevant_files":["a.py"]})
    args=dict(confirmed=True,review_provider="reviewer",review_files=["a.py"])
    with patch("agent_router.adapters.urlopen",return_value=Response()) as http:
        first=engine.advance(flow.workflow_id,revision=flow.revision,action="approve",confirmed=True)
        assert first.status=="needs_review" and "marker_123" not in str(http.call_args.args[0].data)
        assert first.runs[-1]["review_evidence"]["uncovered"]==["a.py"]
        done=engine.advance(flow.workflow_id,revision=first.revision,action="rereview",**args)
        assert done.status=="completed" and done.runs[-1]["review_evidence"]["complete"]
        assert "1: def marker_123()" in json.loads(http.call_args.args[0].data)["messages"][0]["content"]
        assert sum(r["role"]=="develop" for r in done.runs)==1
        assert "marker_123" not in str(engine.store.get_task(done.runs[-1]["run_id"]))
        assert "marker_123" not in str(engine.load(flow.workflow_id))
        again=engine.advance(flow.workflow_id,revision=done.revision,action="rereview",confirmed=True)
        assert again.status=="needs_review" and "marker_123" not in str(http.call_args.args[0].data)


def test_automatic_review_with_scoped_approval(tmp_path):
    core=scenario(tmp_path)
    flow=core.start("fix",kind="bugfix",context={"relevant_files":["a.py"]})
    args=dict(action="approve",revision=flow.revision,confirmed=True,review_files=["a.py"],review_provider="reviewer")
    for bad in (dict(confirmed=False),dict(review_provider="another"),dict(review_files=["extra.py"])):
        with pytest.raises(ValueError):
            core.advance(flow.workflow_id,**{**args,**bad})
    assert not (tmp_path/"a.py").exists()
    with patch("agent_router.adapters.urlopen",return_value=Response()) as http:
        done=core.advance(flow.workflow_id,**args)
        assert done.status=="completed" and b"marker_123" in http.call_args.args[0].data
        assert done.runs[-1]["review_evidence"]["included"]==["a.py"]


def test_review_change_before_development_requires_new_approval(tmp_path):
    core = scenario(tmp_path)
    core.router.register_provider(OpenAICompatibleAdapter("other","https://other.invalid","",["flash"]))
    core.selections["review"] = ("other", "flash")
    waiting = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"]})
    fresh = WorkflowEngine(core.router, core.config)
    change = fresh.view(fresh.load(waiting.workflow_id), compact=True)["review_change"]
    assert change["previous"][0] == "other" and change["current"][0] == "reviewer"
    with patch("agent_router.adapters.urlopen") as http:
        updated = fresh.advance(waiting.workflow_id, revision=waiting.revision, action="approve", confirmed=True)
        assert updated.status == "waiting_approval" and not updated.runs
        assert not http.called and not (tmp_path/"a.py").exists()


def test_report_survives_review_model_change_without_sending_summary(tmp_path):
    from agent_router.adapters import MockAdapter
    core = scenario(tmp_path)
    api = MockAdapter("proposal")
    api.name, api.kind = "suggest", "api_model"
    core.router.register_provider(api)
    core.config.roles["develop"] = {"provider":"suggest"}
    core.router.register_provider(OpenAICompatibleAdapter("reviewer","https://example.test","",["one","two"]))
    core.selections["review"] = ("reviewer","two")
    start = core.start("fix",kind="bugfix",context={"relevant_files":["a.py"]})
    waiting = core.advance(start.workflow_id,action="approve",confirmed=True)
    fresh = WorkflowEngine(core.router, core.config)
    (tmp_path/"a.py").write_text("marker = 1")
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        held = fresh.advance(start.workflow_id, action="report", revision=waiting.revision,
                             implementation_notes="private summary", test_results=["ok"], changed_files=["a.py"])
        assert not http.called and held.status == "review_pending"
        assert fresh.load(start.workflow_id).artifacts["develop"].startswith("private summary")
        assert fresh.progress(held)["review_change"]["previous"][1] == "two"
        with pytest.raises(ValueError, match="target changed"):
            fresh.advance(start.workflow_id, action="retry", revision=held.revision)
        assert not http.called
        done = fresh.advance(start.workflow_id, action="retry", revision=held.revision, confirmed=True,
                             review_provider="reviewer", review_files=["a.py"])
        assert http.call_count == 1 and done.status == "completed"
        assert done.runs[-1]["model"] == "one" and len(done.runs) == 2
        assert "review_change" not in fresh.progress(done)


@pytest.mark.parametrize("role", ["develop", "review"])
@pytest.mark.parametrize("field", ["api_key", "base_url"])
def test_profile_reload_before_approval(tmp_path, role, field):
    from agent_router.mcp_server import McpServer
    path = tmp_path/"providers.json"
    profile = dict(id="same", name="A", base_url="https://account-a.invalid/v1",
                   api_key="private-account-a", models=["test"])
    path.write_text(json.dumps([profile]))
    cfg = ProjectConfig("example", str(tmp_path), roles={role:{"provider":"same"}})
    server = McpServer(Router(store=TaskStore(tmp_path/"db")), project_config=cfg, providers_path=path)
    server.reload_config()
    start = server.call("agent_workflow_start", {"kind":"bugfix", "request":"check"})
    wid = dict(workflow_id=start["workflow_id"])
    profile.update(name="renamed", timeout_seconds=99)
    path.write_text(json.dumps([profile]))
    server.reload_config()
    key = "development_change" if role == "develop" else "review_change"
    assert key not in server.call("agent_workflow_status", wid)
    profile[field] = "private-account-b" if field == "api_key" else "https://account-b.invalid/v1"
    path.write_text(json.dumps([profile]))
    server.reload_config()
    info = server.call("agent_workflow_status", wid)
    assert info[key]["reason"] == "api_profile_changed"
    assert info[key]["previous"] == info[key]["current"]
    assert "api_bindings" not in info
    with patch("agent_router.adapters.urlopen") as http:
        held = server.call("agent_workflow_advance", dict(**wid, action="approve", confirmed=True,
                                                       revision=start["revision"]))
        assert held["status"] == "waiting_approval" and not held["runs"] and not http.called
        assert held["refresh_notice"] == {role:"api_profile_changed"}
        assert held["revision"] > start["revision"]
        with pytest.raises(ValueError, match="refresh"):
            server.call("agent_workflow_advance", dict(**wid, action="approve", confirmed=True,
                                                       revision=start["revision"]))
    state = server.router.store.get_workflow(start["workflow_id"])[1]
    assert state["api_bindings"][role] not in str(held)
    assert "private-account" not in str((state, start, info, held))
    assert ".invalid" not in str((state, start, info, held))


@pytest.mark.parametrize("legacy", [False, True])
def test_profile_rotation_invalidates_rereview_consent(tmp_path, legacy):
    core = scenario(tmp_path)
    flow = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"]})
    args = dict(confirmed=True, review_provider="reviewer", review_files=["a.py"])
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        done = core.advance(flow.workflow_id, revision=flow.revision, action="approve", **args)
        assert done.status == "completed"
        if legacy:
            done.api_bindings.clear()
            done.save(core.store)
        core.router.providers["reviewer"].api_key = "new-account"
        info = core.progress(done)["review_change"]
        assert info["applies_to"] == "future_rereview_only"
        assert info["reason"] == ("api_profile_unverified" if legacy else "api_profile_changed")
        args.update(action="rereview", revision=done.revision)
        with pytest.raises(ValueError, match="configuration changed"):
            core.advance(flow.workflow_id, **args)
        core.router.providers["reviewer"].api_key = "another-account"
        with pytest.raises(ValueError, match="configuration changed"):
            core.advance(flow.workflow_id, review_confirmation_id=info["confirmation_id"], **args)
        assert http.call_count == 1
        token = core.progress(done)["review_change"]["confirmation_id"]
        reviewed = core.advance(flow.workflow_id, review_confirmation_id=token, **args)
        assert reviewed.status == "completed" and http.call_count == 2
        assert "review_change" not in core.progress(reviewed)
        assert "another-account" not in str(core.view(reviewed))


def test_profile_changed_after_development_blocks_summary_and_files(tmp_path):
    core = scenario(tmp_path)
    start = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"]})
    execute = core.router.providers["codex-local"].execute
    def rotate(*args, **kwargs):
        yield from execute(*args, **kwargs)
        core.router.providers["reviewer"].api_key = "replacement"
    core.router.providers["codex-local"].execute = rotate
    args = dict(confirmed=True, review_provider="reviewer", review_files=["a.py"])
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        held = core.advance(start.workflow_id, revision=start.revision, action="approve", **args)
        assert held.status == "review_pending" and not held.review_files and not http.called
        change = core.progress(held)["review_change"]
        assert change["applies_to"] == "before_review"
        with pytest.raises(ValueError, match="configuration changed"):
            core.advance(start.workflow_id, revision=held.revision, action="retry", **args)
        assert not http.called
        done = core.advance(start.workflow_id, revision=held.revision, action="retry",
                            review_confirmation_id=change["confirmation_id"], **args)
        assert http.call_count == 1 and done.status == "completed"
        assert [r["role"] for r in done.runs] == ["develop", "review"]


@pytest.mark.parametrize("mode", ["default", "diff", "sensitive", "new"])
def test_diff_authorization_and_ephemeral_payload(tmp_path, mode):
    core = scenario(tmp_path)
    old = "password = 'removed_marker'" if mode == "sensitive" else "removed_marker = 1"
    if mode != "new":
        (tmp_path/"a.py").write_text(old)
    flow = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"]})
    args = dict(confirmed=True, review_provider="reviewer", review_files=["a.py"])
    def advance(f, action, **kw):
        return core.advance(f.workflow_id, revision=f.revision, action=action, **args, **kw)
    with pytest.raises(ValueError, match="review_diff_files"):
        advance(flow, "approve", review_diff_files=["other.py"])
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        done = advance(flow, "approve", **({} if mode == "default" else {"review_diff_files":["a.py"]}))
        request = http.call_args.args[0].data
        assert (b"removed_marker" in request) == (mode == "diff")
        assert b"marker_123" in request
        assert b"removed_marker" not in (tmp_path/"db").read_bytes()
        assert "removed_marker" not in str(core.view(core.load(flow.workflow_id)))
        meta = core.progress(done)["runs"][-1]["review_evidence"]
        if mode == "sensitive":
            assert done.status == "needs_review" and meta["diff"]["skipped"]["a.py"] == "possible_secret"
        else:
            assert done.status == "completed"
        if mode == "diff":
            assert b"-removed_marker" in request and b"+def marker_123" in request
            assert meta["diff"]["included"] == ["a.py"]
            assert core.progress(core.load(flow.workflow_id))["runs"][-1]["review_evidence"]["diff"]["line_counts"] == {
                "a.py": {"added": 1, "removed": 1}}
            with pytest.raises(ValueError, match="review_diff_files"):
                advance(done, "rereview", review_diff_files=["a.py"])
            again = advance(done, "rereview")
            assert b"removed_marker" not in http.call_args.args[0].data
            assert "diff" not in again.runs[-1]["review_evidence"]
        elif mode == "default":
            assert "diff" not in meta
        elif mode == "new":
            assert meta["diff"]["skipped"] == {"a.py":"created"}


def test_file_replaced_during_verification_is_not_attached(tmp_path):
    core = scenario(tmp_path)
    (tmp_path/"a.py").write_text("old_marker = 1")
    (tmp_path/"test_modify.py").write_text(
        "import unittest\nfrom pathlib import Path\nclass Check(unittest.TestCase):\n"
        "    def test_replace(self): Path('a.py').write_text('unexpected_marker = 2')")
    flow = core.start("fix", kind="bugfix", context={"relevant_files":["a.py"]})
    with patch("agent_router.adapters.urlopen", return_value=Response()) as http:
        done = core.advance(flow.workflow_id, revision=flow.revision, action="approve", confirmed=True,
                            verify_unittest="test_modify", review_provider="reviewer",
                            review_files=["a.py"], review_diff_files=["a.py"])
    assert done.status == "needs_review"
    assert done.runs[-1]["review_evidence"]["skipped"] == {"a.py":"file_changed"}
    assert b"unexpected_marker" not in http.call_args.args[0].data
    assert b"old_marker" not in http.call_args.args[0].data


def test_diff_counts_change_lines_only(tmp_path):
    (tmp_path/"a.md").write_bytes(b"++note\r\nextra\r\nkeep\r\nlast")
    meta, _ = collect(tmp_path, ["a.md"], ["a.md"], {"a.md":"modified"},
                      {"a.md":("--note\r\nkeep\r\nprevious", None)})
    assert meta["diff"]["line_counts"] == {"a.md":{"added":3, "removed":2}}


def test_diff_budget_prefers_current_snapshots(tmp_path):
    names = ["a.py","b.py"]
    for n in names:
        (tmp_path/n).write_text("x"*19000)
    meta, data = collect(tmp_path, names, names, dict.fromkeys(names,"modified"),
                         {"a.py":("old_marker"*2000, None)})
    assert meta["complete"] and meta["diff"]["skipped"] == {"a.py":"budget"}
    assert meta["diff"]["line_counts"] == {}
    assert "old_marker" not in data and len(data.encode()) <= 48000


def test_filter_and_budget(tmp_path):
    bad={"providers.json":"no", "no.py":"API_KEY = 'private-value'", "big.py":"x"*24001,
         ".hidden.py":"private-value","binary.py":"abc\x00","config.py":"private-value"}
    for key,value in bad.items():
        (tmp_path/key).write_text(value)
    names=[*bad,"../outside.py","C:/outside.py","missing.py","a.py","b.py","c.py"]
    for name in names[-3:]:
        (tmp_path/name).write_text("y"*20000)
    meta,data=collect(tmp_path,names,names,{})
    assert not meta["complete"] and "private-value" not in data
    assert meta["included"]==["a.py","b.py"] and meta["skipped"]["c.py"]=="budget"
    assert len(meta["uncovered"])==len(names)-2
    assert len(data.encode())<=48000
