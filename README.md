[English](README.en.md) | [中文](README.zh-CN.md)

# Agent Router

For a new computer, download the Windows or macOS ZIP from [GitHub Releases](https://github.com/yuleis/agent-router/releases). No source checkout is required. Run `agent-router-config` after extraction. The package includes `使用说明.zh-CN.md` for the complete Chinese guide.

Agent Router is a lightweight, provider-agnostic workflow router for Claude Code and other agent runtimes.

> **Status: 0.1.x experimental preview**
>
> This repository is still under active testing. It is not a 1.0 release and interfaces may change.

## What it does

- Runs plan, develop, review and related workflow stages
- Routes each role to an API model or a local agent runtime such as Codex CLI
- Keeps project configuration separate from machine-level provider credentials
- Supports explicit approval before file writes and shell commands
- Persists workflow state locally in SQLite
- Provides Claude Code commands through `.claude/commands`
- Produces a portable source bundle with `scripts/package_router.py`

## Quick start

Requirements are Python 3.11 or newer and Git if you want to clone the repository.

```powershell
git clone https://github.com/yuleis/agent-router.git
cd agent-router
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m pytest -q
```

To connect a project, run the setup script from this checkout:

```powershell
python scripts/setup_project.py C:\path\to\your-project --apply
```

The setup script installs the project MCP entry and Claude Code commands. Provider credentials stay outside the project. Copy `providers.example.json` to a machine-level file such as `%USERPROFILE%\\.agent-router\\providers.json`, fill it locally, and pass its path with `--providers` when needed.

## Installation and updates

The 0.1 preview uses a script-based installer rather than an MSI. This keeps the layout visible while the interface is being validated.

- `INSTALL.md` explains first installation and updates.
- `scripts/setup_project.py` is idempotent and preserves local command edits.
- Pull a newer checkout, run the same setup command, then use `/ag-reload` for JSON-only changes.
- Restart the MCP host after Python code changes.

A future stable release may add signed Windows and macOS installers. The installer format will be chosen after the workflow and provider configuration are stable.

## Configuration and secrets

Never commit `providers.json`, API keys, OAuth tokens, local databases or Claude local settings. The repository includes examples only. See `providers.example.json` and `config.example.json`.

## Tests

```powershell
python -m pytest -q
```

## License

MIT. See `LICENSE`.

## Documentation

- `README.zh-CN.md` Chinese guide
- `README.en.md` English guide
- `INSTALL.md` installation and update guide
- `QUICKSTART.md` detailed local workflow guide
- `AGENT-ROUTER-MVP-PLAN.md` MVP scope

