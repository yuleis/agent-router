# Agent Router 最新使用文档

适用版本：`v0.1.0-preview.11`

## 下载

打开 [GitHub Releases](https://github.com/yuleis/agent-router/releases)，下载对应系统的正式资产：

- Windows：`agent-router-windows-x64.zip`
- macOS：`agent-router-macos.zip`

不要下载 `Source code (zip)` 或 `Source code (tar.gz)`。

## 首次使用

当前版本是便携 ZIP，不需要安装 Python、Git 或源码。首次使用需要手动解压一次，建议放到固定目录，例如 Windows 的 `C:\Tools\agent-router` 或 macOS 的 `~/Applications/agent-router`。

解压后运行 `agent-router-config.exe` 或 macOS 的 `agent-router-config`。在 GUI 中选择项目目录，填写 Provider，然后点击“保存并接入项目”。GUI 会自动创建或更新 `agent-router.json`、`.mcp.json` 和 `.claude/commands/`。

## Provider 配置

### API 模型

需要填写 Provider ID、类型 `api_model`、协议 `openai-compatible`、API 地址、API Key、模型列表和默认模型。API Key 只保存在本机。

### Codex CLI

点击 GUI 的“添加本机 Codex”。它会配置 `codex-local`，类型为 `codex_cli`，协议为 `cli`。Codex 不需要 API Key，但当前电脑必须已经安装并登录 `codex` CLI。没有 Codex 的电脑不需要添加它。

当前已验证的是 Codex CLI。OpenCode CLI、反重力或其他 CLI 不会自动被当成 Codex，后续会分别接入。

### 其他 API 服务

只要服务提供 OpenAI 兼容接口，就可以新增 `api_model` Provider。GUI 下拉框允许直接输入其他值，手动编辑 `providers.json` 仍然支持。配置必须使用 Router 已实现的类型和协议，否则 `/ag-doctor` 或重载会提示错误。

## 配置文件位置

机器级账号配置：

```text
Windows  %USERPROFILE%\.agent-router\providers.json
macOS    ~/.agent-router/providers.json
```

项目级配置：`agent-router.json`、`.mcp.json` 和 `.claude/commands/ag-*.md`。

工作流数据库：Windows 的 `%USERPROFILE%\.agent-router\projects\`，macOS 的 `~/.agent-router/projects/`。

## 启动 Claude Code

配置完成后重启 Claude Code，进入目标项目，执行：

```text
/ag-doctor
/ag-models
```

## 常用命令

```text
/ag-doctor       诊断本机配置
/ag-models       查看角色模型
/ag-plan         计划
/ag-dev          开发
/ag-review       只读评审
/ag-flow         完整工作流
/ag-switch       临时切换模型
/ag-default      清除临时选择
/ag-reload       重载 JSON
/ag-status       查看状态
/ag-result       查看结果
/ag-pause        暂停
/ag-resume       恢复
/ag-cancel       取消
```

`/ag-switch` 只影响当前会话。修改 JSON 后使用 `/ag-reload`，修改程序后重启 Claude Code。

## 角色模型

plan、develop、review 可以使用不同 Provider 和模型。例如：

```text
plan    → zhipu-main / glm-5.3-flash
develop → codex-local / 本机默认模型
review  → zhipu-main / glm-5.4
```

没有 Codex 的电脑不要把角色配置成 `codex-local`。

## 升级

打开 `agent-router-config`，点击“检查并升级 Agent Router”。确认后程序会查询 GitHub Release，下载当前系统对应的 ZIP，并替换程序目录中的发布文件。

升级会保留 `~/.agent-router/providers.json`、`~/.agent-router/projects/`、项目 `agent-router.json` 和 `.mcp.json`。也可以手动下载新 ZIP，关闭 Claude Code 后覆盖原程序目录。若换了程序目录，重新运行 GUI 并点击“保存并接入项目”。升级是手动确认式，不会后台强制升级。

## 换电脑

新电脑需要重新下载对应系统的 Release 包，并重新填写自己的 Provider。旧电脑的 API Key 不会自动同步。不要把含密钥的 `providers.json` 上传到公开仓库。

## 当前边界

已支持 Windows/macOS 便携包、GUI Provider 配置、读取和修改已有 Provider、角色独立模型、Codex CLI、Claude Code MCP、计划开发评审工作流和手动升级。

尚未提供 MSI、DMG、PKG、后台自动升级、云端账号同步、OpenCode CLI 专用适配器和反重力等其他 CLI 专用适配器。

当前版本是 `0.1.x experimental preview`，稳定版前配置字段和命令可能调整。
