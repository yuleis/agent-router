"""Build a local source bundle from a fixed list of distributable files."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
MODULES = "__init__ adapters cli config file_checks maven mcp_server models permissions review_evidence router sdk_server storage tools workflow workflow_lock workflow_tools"
COMMANDS = "cancel change default dev discuss doctor flow history models pause plan reload research result resume review status submit switch"


def build(target: Path):
    files = ["scripts/setup_project.py", "scripts/serve_project.py", "scripts/package_router.py",
             "QUICKSTART.md", "config.example.json", "providers.example.json", "pyproject.toml"]
    files.extend("src/agent_router/" + module + ".py" for module in MODULES.split())
    files.extend(".claude/commands/ag-" + name + ".md" for name in COMMANDS.split())
    contents = {}
    for name in files:
        path = ROOT / name
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("unexpected link in bundle")
        contents[name] = path.read_bytes()
    target.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in contents.items():
            archive.writestr("agent-router/" + name, data)
    return len(files)


if __name__ == "__main__":
    from datetime import datetime
    target_dir = ROOT / "dist"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = target_dir / ("agent-router-" + stamp + ".zip")
    try:
        count = build(target)
    except PermissionError:
        # Some Windows folders retain an older archive as read-only. Keep the
        # build usable by writing a unique archive beside it.
        target = target_dir / ("agent-router-" + stamp + "-" + str(datetime.now().microsecond) + ".zip")
        count = build(target)
    print(count, target)
