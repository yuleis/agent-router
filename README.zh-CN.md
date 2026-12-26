[English](README.en.md) | [中文](README.zh-CN.md)

# Agent Router（中文说明）

新电脑请从 [GitHub Releases](https://github.com/yuleis/agent-router/releases) 下载 ZIP，不需要下载源码。解压后运行 `agent-router-config`，完整使用步骤见发布包中的 `使用说明.zh-CN.md`。

## 配置层级

- **程序级**：Router、GUI、MCP 和升级器所在的程序目录。
- **机器级**：Provider 账号、API Key、Codex CLI 登录状态和本机工作流数据库，位于用户目录下。
- **项目级**：项目的 `agent-router.json`、`.mcp.json`、Claude Code 命令、角色模型和权限。每个项目可以独立配置。

GUI 接入项目时只写入项目级配置，不会把 API Key 复制到项目中。

Agent Router 是一个轻量级、与模型提供商无关的 Agent 工作流路由器，用于 Claude Code 和其它 Agent Runtime。

> **当前状态：0.1.x 测试预览版**
>
> 目前仍在持续试用，接口和配置可能调整，暂不代表 1.0 正式版。

## 主要能力

- 计划、开发、评审以及需求讨论、调研、变更、修复等工作流
- 每个角色可选择 API 模型或本机 Agent Runtime，例如 Codex CLI
- 项目配置与机器级账号密钥分离
- 写文件和运行命令前保留明确的权限确认
- 使用本地 SQLite 保存工作流状态、事件、摘要和用量
- 通过 `.claude/commands` 提供 Claude Code 命令
- 使用 `scripts/package_router.py` 生成可迁移的源码包

## 快速开始

要求 Python 3.11 或更高版本。需要从 GitHub 获取源码时还需要 Git。

```powershell
git clone https://github.com/yuleis/agent-router.git
cd agent-router
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m pytest -q
```

把 Router 接入一个项目：

```powershell
python scripts/setup_project.py C:\path\to\your-project --apply
```

脚本会配置项目 MCP 入口和 Claude Code 命令。Provider 账号密钥不会复制到项目目录。可将 `providers.example.json` 复制到机器级目录，例如 `%USERPROFILE%\\.agent-router\\providers.json`，只在本机填写，再通过 `--providers` 指定。

## 安装与更新

0.1 测试版先采用脚本安装，不制作 MSI。这样可以在验证阶段保持目录和修改范围透明。

- 首次安装和更新步骤见 `INSTALL.md`
- `scripts/setup_project.py` 可重复执行，并会保留用户自己修改过的命令
- 更新源码后再次执行相同的 setup 命令
- 只修改 JSON 配置时，在 Claude Code 中使用 `/ag-reload`
- Python 代码变化后重启 MCP 宿主

等工作流和 Provider 配置稳定后，再增加 Windows 和 macOS 安装包。当前没有 1.0 版本承诺。

## 配置和密钥

不要提交 `providers.json`、API Key、OAuth Token、本地数据库或 Claude 本地设置。仓库只提供示例文件，详见 `providers.example.json` 和 `config.example.json`。

## 测试

```powershell
python -m pytest -q
```

## 许可证

MIT，见 `LICENSE`。

## 相关文档

- `README.en.md` English guide
- `INSTALL.md` 安装与更新
- `QUICKSTART.md` 本地工作流详解
- `AGENT-ROUTER-MVP-PLAN.md` MVP 范围

