"""Local checkout setup. Never copy provider secrets or replace existing commands."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath, PurePosixPath
import re
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
COMMANDS = BASE / ".claude" / "commands"
sys.path.insert(0, str(BASE / "src"))

from agent_router.config import load_project_config, load_provider_profiles
from agent_router.mcp_server import McpServer
from agent_router.router import Router


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf8")


def digest(content):
    return hashlib.sha256(content.replace(b"\r\n",b"\n")).hexdigest()


class SetupConflict(ValueError):
    """A safe, actionable error without configuration values."""


def managed_entry(entry):
    """Recognize the installer layout without opening or executing old paths."""
    if not isinstance(entry, dict) or set(entry) != {"command", "args", "env"}:
        return False
    args, env = entry["args"], entry["env"]
    def absolute(value):
        return isinstance(value, str) and (PureWindowsPath(value).is_absolute() or PurePosixPath(value).is_absolute())

    if not (isinstance(args, list) and len(args) == 3 and args[:2] == ["-I", "-u"]
            and absolute(args[2]) and PureWindowsPath(args[2]).parts[-2:] == ("scripts", "serve_project.py")):
        return False
    return (absolute(entry["command"])
            and re.fullmatch(r"python[0-9.]*w?(?:\.exe)?", PureWindowsPath(entry["command"]).name, re.I) is not None
            and isinstance(env, dict)
            and set(env) == {"AGENT_ROUTER_PROVIDERS", "AGENT_ROUTER_DB", "AGENT_ROUTER_PROJECT_CONFIG"}
            and all(absolute(value) for value in env.values())
            and PureWindowsPath(env["AGENT_ROUTER_DB"]).name == "tasks.db"
            and PureWindowsPath(env["AGENT_ROUTER_PROJECT_CONFIG"]).name == "agent-router.json")


def setup(root: Path, home: Path, apply=False, providers=None, relink=False):
    root, home = root.resolve(strict=True), home.resolve()
    if not root.is_dir() or home.is_relative_to(root):
        raise ValueError("Choose a machine directory outside the project")
    account = (providers or home / "providers.json").resolve()
    if account.is_relative_to(root):
        raise ValueError("Keep the shared providers file outside the target project")
    if account.is_file():
        load_provider_profiles(account)
    key = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:24]
    state = home/"projects"/key
    if state.resolve().is_relative_to(root) or state.resolve()!=state:
        raise ValueError("Unsafe machine state directory")
    manifest = state/"commands.json"
    if manifest.is_symlink():
        raise ValueError("Invalid command manifest")
    saved = manifest.read_bytes() if manifest.is_file() else None
    previous = json.loads(saved) if saved else {}
    current = {}
    existing = {}
    cfg = root / "agent-router.json"
    mcp = root / ".mcp.json"
    commands = root / ".claude" / "commands"
    for path in (cfg, mcp, commands, root / ".claude"):
        if path.resolve() != path or path.is_symlink():
            raise ValueError("Linked setup targets are not supported")
    profiles = {"project_id":root.name, "root":".", "default_provider":"mock",
                "default_model":"mock-default", "allowed_providers":["mock","mock-slow"],
                "roles":{r:{"permission_mode":"confirm_writes" if r=="develop" else "read_only"}
                         for r in ("plan","develop","review")}}
    if cfg.exists():
        if Path(load_project_config(cfg).root) != root:
            raise ValueError("Existing project root differs from target")
    original = mcp.read_bytes() if mcp.exists() else None
    data = json.loads(original) if original is not None else {}
    if not isinstance(data, dict) or not isinstance(data.setdefault("mcpServers",{}),dict):
        raise ValueError("Invalid .mcp.json structure")
    servers = data["mcpServers"]
    entry = {"command":sys.executable, "args":["-I","-u",str(BASE/"scripts"/"serve_project.py")],
             "env":{"AGENT_ROUTER_PROVIDERS":str(account),
                    "AGENT_ROUTER_DB":str(state/"tasks.db"),
                    "AGENT_ROUTER_PROJECT_CONFIG":str(cfg)}}
    changed = []
    if "agent-router" in servers and servers["agent-router"] != entry:
        old = servers["agent-router"]
        if not managed_entry(old):
            raise SetupConflict("Custom agent-router entry. Review .mcp.json manually. Nothing replaced.")
        if not relink:
            raise SetupConflict("Router paths differ. Preview --relink with this machine's --home and --providers.")
        changed = [key for key in ("command", "args") if old[key] != entry[key]]
        changed.extend(key for key in entry["env"] if old["env"][key] != entry["env"][key])
    pending = {}
    if not cfg.exists():
        pending[cfg] = encode(profiles)
    conflicts = []
    for source in sorted(COMMANDS.glob("ag-*.md")):
        target = commands / source.name
        if target.is_symlink() or target.resolve() != target:
            raise ValueError("Linked command target")
        payload = source.read_bytes()
        current[source.name] = digest(payload)
        if not target.exists():
            pending[target] = payload
        else:
            original_command = target.read_bytes()
            checksum = digest(original_command)
            if checksum == current[source.name]:
                continue
            if checksum != previous.get(source.name):
                conflicts.append(source.name)
            else:
                existing[target] = original_command
                pending[target] = payload
    if conflicts and not relink:
        raise SetupConflict("Existing commands differ: " + ", ".join(conflicts))
    for name in conflicts:
        # Never treat a preserved local edit as an installed template on future updates.
        current.pop(name)
    if "agent-router" not in servers or changed:
        servers["agent-router"] = entry
        pending[mcp] = encode(data)
        if original is not None:
            existing[mcp] = original
    files = [str(p.relative_to(root)) for p in pending]
    if saved != encode(current):
        pending[manifest] = encode(current)
        if saved is not None:
            existing[manifest] = saved
    if apply:
        for path, payload in pending.items():
            path.parent.mkdir(parents=True,exist_ok=True)
            if path in existing:
                with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as file:
                    tmp = Path(file.name)
                    file.write(payload)
                try:
                    if path.read_bytes() != existing[path]:
                        raise ValueError("File changed during setup")
                    tmp.replace(path)
                finally:
                    tmp.unlink(missing_ok=True)
            else:
                with path.open("xb") as out:
                    out.write(payload)
    return {"applied":apply, "files":files, "update_manifest":manifest in pending,
            "relinked_fields":changed, "preserved_commands":conflicts,
            "provider_file_present":account.is_file(), "database_key":key}


def doctor(root):
    root = root.resolve(strict=True)
    settings = json.loads((root/".mcp.json").read_bytes())["mcpServers"]["agent-router"]
    env = settings.get("env",{})
    project = Path(env.get("AGENT_ROUTER_PROJECT_CONFIG",root/"agent-router.json"))
    machine = Path(env.get("AGENT_ROUTER_PROVIDERS",root/"providers.json"))
    if managed_entry(settings) and project != root/"agent-router.json":
        raise SetupConflict("Router points to another project. Preview --relink before starting the host.")
    cfg = load_project_config(project)
    if Path(cfg.root) != root:
        raise ValueError("Project root mismatch")
    server = McpServer(Router(),project_config=cfg,providers_path=machine)
    server.reload_config()
    report = server.diagnostics()
    report["missing_commands"] = [p.stem for p in COMMANDS.glob("ag-*.md")
                                    if not (root/".claude"/"commands"/p.name).is_file()]
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("project",type=Path)
    parser.add_argument("--home",type=Path,default=Path.home()/".agent-router")
    parser.add_argument("--providers",type=Path)
    parser.add_argument("--relink",action="store_true",
                        help="Rebind installer-generated MCP paths to this machine. Preview unless --apply is given.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--doctor",action="store_true")
    options = parser.parse_args()
    if options.relink and options.doctor:
        parser.error("--relink cannot be combined with --doctor")
    try:
        output = doctor(options.project) if options.doctor else setup(
            options.project,options.home,options.apply,options.providers,options.relink)
        print(json.dumps(output,ensure_ascii=False,indent=2))
    except SetupConflict as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    except (ValueError, KeyError, OSError, TypeError, AttributeError) as error:
        print("Setup failed. Check project paths, JSON files and existing command conflicts.",
              type(error).__name__, file=sys.stderr)
        sys.exit(1)
