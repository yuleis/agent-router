[English](README.en.md) | [中文](README.zh-CN.md)`r`n`r`n# Agent Router (English guide)

Agent Router is a lightweight, provider-agnostic workflow router for Claude Code and other agent runtimes.

> **Status: 0.1.x experimental preview**
>
> The project is still being tested. Interfaces and configuration may change before a 1.0 release.

## Capabilities

- Plan, develop, review, discussion, research, change and fix workflows
- Per-role routing to API models or local agent runtimes such as Codex CLI
- Separate project configuration from machine-level credentials
- Explicit approval before file writes and shell commands
- Local SQLite persistence for workflow state, events, summaries and usage
- Claude Code commands under `.claude/commands`
- Portable source bundles from `scripts/package_router.py`

## Quick start

Python 3.11 or newer is required. Git is required when cloning from GitHub.

```powershell
git clone https://github.com/yuleis/agent-router.git
cd agent-router
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m pytest -q
```

Connect Router to a project:

```powershell
python scripts/setup_project.py C:\path\to\your-project --apply
```

The setup script installs the project MCP entry and Claude Code commands. Provider credentials are never copied into the project. Copy `providers.example.json` to a machine-level location such as `%USERPROFILE%\\.agent-router\\providers.json`, edit it locally, and pass its path with `--providers` when required.

## Installation and updates

The 0.1 preview intentionally uses a script installer instead of an MSI. The layout remains visible while the workflow is being validated.

- See `INSTALL.md` for first installation and updates.
- `scripts/setup_project.py` is repeatable and preserves local command edits.
- Pull the new source and run the same setup command.
- Use `/ag-reload` after JSON-only changes.
- Restart the MCP host after Python code changes.

Windows and macOS installers can be added after the workflow and provider configuration become stable. There is no 1.0 promise yet.

## Configuration and secrets

Never commit `providers.json`, API keys, OAuth tokens, local databases or Claude local settings. The repository contains examples only. See `providers.example.json` and `config.example.json`.

## Tests

```powershell
python -m pytest -q
```

## License

MIT. See `LICENSE`.

## Documentation

- `README.zh-CN.md` Chinese guide
- `INSTALL.md` installation and update guide
- `QUICKSTART.md` detailed local workflow guide
- `AGENT-ROUTER-MVP-PLAN.md` MVP scope

