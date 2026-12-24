import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1]/"scripts"/"setup_project.py"


def setup(root,home,*args,success=True):
    result=subprocess.run([sys.executable,str(SCRIPT),str(root),"--home",str(home),*args],
                          text=True,capture_output=True,timeout=15)
    assert (result.returncode==0)==success, result.stderr
    return json.loads(result.stdout) if success else result.stderr


def invoke(root,name,**args):
    cfg=json.loads((root/".mcp.json").read_bytes())["mcpServers"]["agent-router"]
    msg=dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name=name,arguments=args))
    proc=subprocess.run([cfg["command"],*cfg["args"]],env=dict(os.environ,**cfg["env"]),
                        input=json.dumps(msg)+"\n",capture_output=True,text=True,encoding="utf8",
                        cwd=root,timeout=12,check=True)
    return json.loads(json.loads(proc.stdout)["result"]["content"][0]["text"])


def test_restart_losing_temporary_review_selection(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    setup(project, tmp_path/"machine", "--apply")
    cfg = json.loads((project/".mcp.json").read_bytes())["mcpServers"]["agent-router"]
    requests = [
        ("agent_select_model", dict(role="review", provider="mock-slow", model="mock-slow")),
        ("agent_workflow_start", dict(kind="bugfix", request="fix shipping", compact=True)),
    ]
    packets = "".join(json.dumps(dict(jsonrpc="2.0", id=i, method="tools/call",
                      params=dict(name=name, arguments=args)))+"\n"
                      for i, (name,args) in enumerate(requests, 1))
    first = subprocess.run([cfg["command"], *cfg["args"]], env=dict(os.environ, **cfg["env"]),
                           input=packets, cwd=project, text=True, encoding="utf8",
                           capture_output=True, timeout=15, check=True)
    initial = json.loads(json.loads(first.stdout.splitlines()[-1])["result"]["content"][0]["text"])
    assert initial["review_candidate"][0] == "mock-slow"
    wid = initial["workflow_id"]
    info = invoke(project, "agent_workflow_status", workflow_id=wid, compact=True)
    assert info["review_change"]["previous"][0] == "mock-slow"
    assert info["review_change"]["current"][0] == "mock"
    held = invoke(project, "agent_workflow_advance", workflow_id=wid, action="approve",
                  confirmed=True, revision=initial["revision"])
    assert held["awaiting_approval"] and not held["runs"]
    done = invoke(project, "agent_workflow_advance", workflow_id=wid, action="approve",
                  confirmed=True, revision=held["revision"])
    assert done["status"] == "completed"
    assert [r["role"] for r in done["runs"]] == ["develop", "review"]


def test_restart_with_rotated_review_credentials(tmp_path):
    project, home = tmp_path/"project", tmp_path/"machine"
    project.mkdir()
    home.mkdir()
    profile = dict(id="review-api", base_url="https://example.invalid/v1", models=["demo"], api_key="test-a")
    settings = home/"providers.json"
    settings.write_text(json.dumps([profile]))
    setup(project, home, "--apply")
    path = project/"agent-router.json"
    cfg = json.loads(path.read_bytes())
    cfg["allowed_providers"].append(profile["id"])
    cfg["roles"]["review"].update(provider=profile["id"], model="demo")
    path.write_text(json.dumps(cfg))
    start = invoke(project, "agent_workflow_start", kind="bugfix", request="demo")
    wid = start["workflow_id"]
    assert "review_change" not in invoke(project, "agent_workflow_progress", workflow_id=wid)
    profile["api_key"] = "test-b"
    settings.write_text(json.dumps([profile]))
    changed = invoke(project, "agent_workflow_progress", workflow_id=wid)
    assert changed["review_change"]["reason"] == "api_profile_changed"
    assert changed["review_change"]["applies_to"] == "before_development"
    assert "test-b" not in str(changed)
    held = invoke(project, "agent_workflow_advance", workflow_id=wid, action="approve",
                  confirmed=True, revision=start["revision"])
    assert held["refresh_notice"] == {"review":"api_profile_changed"}
    assert held["status"] == "waiting_approval" and not held["runs"]


def test_setup_two_projects(tmp_path):
    home=tmp_path/"machine"
    home.mkdir()
    key="fake-credential-for-setup-test"
    (home/"providers.json").write_text(json.dumps([dict(id="my-api",base_url="https://example.test",api_key=key,models=["y"])]))
    first=tmp_path/"one project"
    second=tmp_path/"two"
    ids=[]
    for root in (first,second):
        root.mkdir()
        assert setup(root,home)["files"]
        assert not list(root.iterdir())
        (root/".mcp.json").write_text('{"mcpServers":{"other":{"command":"example"}}}')
        ids.append(setup(root,home,"--apply")["database_key"])
        assert not setup(root,home,"--apply")["files"]
        assert not setup(root,home,"--doctor")["missing_commands"]
        assert json.loads((root/".mcp.json").read_bytes())["mcpServers"]["other"]=={"command":"example"}
        assert all(key.encode() not in f.read_bytes() for f in root.rglob("*") if f.is_file())
        config=json.loads((root/"agent-router.json").read_bytes())
        config["allowed_providers"].append("my-api")
        (root/"agent-router.json").write_text(json.dumps(config))
        info=invoke(root,"agent_doctor")
        assert not info["warnings"] and key not in str(info)
        assert any(p.get("key_present") for p in info["providers"])
        assert not invoke(root,"agent_workflow_history")["workflows"]
        invoke(root,"agent_workflow_start",request="demo",simulate=True)
        assert len(invoke(root,"agent_workflow_history")["workflows"])==1
        assert not (root/"agent-router.db").exists()
    assert ids[0]!=ids[1]


def test_relink_copy_preserves_settings_and_local_edits(tmp_path):
    import shutil
    old, new = tmp_path/"old", tmp_path/"new project"
    a, b = tmp_path/"machineA", tmp_path/"machineB"
    old.mkdir()
    a.mkdir()
    b.mkdir()
    for home in (a, b):
        (home/"providers.json").write_text(json.dumps([dict(id=home.name, api_key="local-only",
            base_url="https://example.invalid", models=["demo"])]))
    (old/".mcp.json").write_text('{"mcpServers":{"other":{"command":"other-service"}}}')
    setup(old,a,"--apply")
    invoke(old,"agent_workflow_start",request="only on A",kind="discuss")
    shutil.copytree(old,new)
    custom = new/".claude"/"commands"/"ag-plan.md"
    custom.write_text("my custom plan")
    config = new/"agent-router.json"
    user_cfg = json.loads(config.read_bytes())
    user_cfg["allowed_providers"].extend(["machineA","machineB"])
    config.write_text(json.dumps(user_cfg))
    snapshot = {p:p.read_bytes() for p in new.rglob("*") if p.is_file()}
    assert "--relink" in setup(new,b,"--doctor",success=False)
    assert "--relink" in setup(new,b,"--apply",success=False)
    preview = setup(new,b,"--relink")
    assert preview["files"] == [".mcp.json"] and preview["preserved_commands"] == ["ag-plan.md"]
    assert set(preview["relinked_fields"]) == {"AGENT_ROUTER_DB","AGENT_ROUTER_PROVIDERS","AGENT_ROUTER_PROJECT_CONFIG"}
    assert snapshot == {p:p.read_bytes() for p in new.rglob("*") if p.is_file()}
    assert not (b/"projects").exists()
    setup(new,b,"--relink","--apply")
    assert not setup(new,b,"--relink","--apply")["files"]
    assert custom.read_text()=="my custom plan" and config.read_bytes()==snapshot[config]
    assert all(b"local-only" not in p.read_bytes() for p in snapshot)
    assert json.loads((new/".mcp.json").read_bytes())["mcpServers"]["other"]=={"command":"other-service"}
    ids = [p["provider"] for p in invoke(new,"agent_doctor")["providers"]]
    assert "machineB" in ids and "machineA" not in ids
    assert invoke(new,"agent_workflow_history")["workflows"] == []
    assert len(invoke(old,"agent_workflow_history")["workflows"]) == 1


def test_relink_does_not_replace_custom_mcp(tmp_path):
    project = tmp_path/"demo"
    project.mkdir()
    setup(project,tmp_path/"a","--apply")
    mcp = project/".mcp.json"
    settings = json.loads(mcp.read_bytes())
    settings["mcpServers"]["agent-router"]["env"]["EXTRA"] = "private"
    mcp.write_text(json.dumps(settings))
    before = mcp.read_bytes()
    error = setup(project,tmp_path/"b","--relink","--apply",success=False)
    assert "Custom agent-router" in error and "private" not in error
    assert mcp.read_bytes()==before


def test_command_conflict_no_partial_write(tmp_path):
    root=tmp_path/"project"
    commands=root/".claude"/"commands"
    commands.mkdir(parents=True)
    existing=commands/"ag-flow.md"
    existing.write_text("custom")
    setup(root,tmp_path/"machine","--apply",success=False)
    assert existing.read_text()=="custom"
    assert not (root/"agent-router.json").exists()
    assert not (root/".mcp.json").exists()


def test_updates_only_previously_managed_unmodified_commands(tmp_path):
    import hashlib
    home=tmp_path/"machine"
    root=tmp_path/"work"
    root.mkdir()
    result=setup(root,home,"--apply")
    target=root/".claude"/"commands"/"ag-flow.md"
    original=target.read_bytes()
    target.write_bytes(b"previous release")
    manifest=home/"projects"/result["database_key"]/"commands.json"
    data=json.loads(manifest.read_bytes())
    data[target.name]=hashlib.sha256(target.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(data))
    assert setup(root,home)["files"]==[str(target.relative_to(root))]
    assert target.read_bytes()==b"previous release"
    setup(root,home,"--apply")
    assert target.read_bytes()==original
    target.write_bytes(b"user edits")
    setup(root,home,"--apply",success=False)
    assert target.read_bytes()==b"user edits"
