# Agent Router 发布包使用指南

本文面向只下载 GitHub Release 压缩包的使用方式，不需要下载源码，也不需要安装 Python。

## 1. 下载正确的包

打开项目的 [Releases](https://github.com/yuleis/agent-router/releases) 页面，选择最新版本的正式资产。

- Windows 电脑下载 `agent-router-windows-x64.zip`
- Apple Silicon 或 Intel Mac 下载 `agent-router-macos.zip`

不要下载页面底部的 `Source code (zip)` 或 `Source code (tar.gz)`。那是源代码，不是运行包。

## 2. 解压安装

这是便携式发布包，不需要安装向导，也不需要管理员权限。

Windows 建议解压到固定目录，例如 `C:\Tools\agent-router`。macOS 可以解压到 `~/Applications/agent-router` 或其他固定目录。

解压后应看到以下内容：

```text
agent-router.exe 或 agent-router
agent-router-mcp.exe 或 agent-router-mcp
claude-commands/
providers.example.json
config.example.json
README*.md
INSTALL.md
LICENSE
```

不要把账号密钥放进这个发布目录，也不要把真实的 `providers.json` 上传到 GitHub。

## 3. 创建机器级账号配置

账号配置属于当前电脑，不属于项目。

Windows 创建目录 `%USERPROFILE%\\.agent-router`，macOS 创建目录 `~/.agent-router`。把发布包中的 `providers.example.json` 复制为：

```text
Windows  %USERPROFILE%\\.agent-router\\providers.json
macOS    ~/.agent-router/providers.json
```

编辑这个文件，填入自己的 API Key，并按需要启用 Provider。Codex 使用本机 Codex CLI 的登录状态，不把 Codex 密钥写入这个 JSON。

示例结构：

```json
{
  "providers": [
    {
      "id": "zhipu-main",
      "kind": "api_model",
      "protocol": "openai-compatible",
      "base_url": "https://open.bigmodel.cn/api/paas/v4",
      "api_key": "填写你自己的 Key",
      "models": ["glm-5.4"],
      "default_model": "glm-5.4",
      "enabled": true
    }
  ]
}
```

## 4. 接入一个项目

在目标项目根目录创建 `agent-router.json`。可以从发布包中的 `config.example.json` 复制开始，然后把允许使用的 Provider 改成实际配置的 ID。

在项目根目录的 `.mcp.json` 中加入以下内容。已有其他 MCP 配置时，只合并 `agent-router` 这一项，不要覆盖整个文件。

### Windows 示例

```json
{
  "mcpServers": {
    "agent-router": {
      "command": "C:\\Tools\\agent-router\\agent-router-mcp.exe",
      "args": [],
      "env": {
        "AGENT_ROUTER_PROVIDERS": "C:\\Users\\你的用户名\\.agent-router\\providers.json",
        "AGENT_ROUTER_DB": "C:\\Users\\你的用户名\\.agent-router\\projects\\demo\\tasks.db",
        "AGENT_ROUTER_PROJECT_CONFIG": "D:\\projects\\demo\\agent-router.json"
      }
    }
  }
}
```

### macOS 示例

```json
{
  "mcpServers": {
    "agent-router": {
      "command": "/Users/你的用户名/Applications/agent-router/agent-router-mcp",
      "args": [],
      "env": {
        "AGENT_ROUTER_PROVIDERS": "/Users/你的用户名/.agent-router/providers.json",
        "AGENT_ROUTER_DB": "/Users/你的用户名/.agent-router/projects/demo/tasks.db",
        "AGENT_ROUTER_PROJECT_CONFIG": "/Users/你的用户名/projects/demo/agent-router.json"
      }
    }
  }
}
```

路径必须替换成当前电脑的真实路径。SQLite 数据库可以按项目分开保存，目录不存在时先创建它。

## 5. 安装 Claude Code 命令

把发布包中的 `claude-commands` 目录内所有 `ag-*.md` 文件复制到目标项目的 `.claude/commands/` 目录。没有这个目录就创建它。

然后重启 Claude Code，让它重新读取 MCP 和命令文件。

## 6. 第一次检查

在目标项目的 Claude Code 会话中依次执行：

```text
/ag-doctor
/ag-models
```

`/ag-doctor` 只做本机静态检查，不会验证额度、登录状态或远程模型权限。确认 Provider、项目配置和角色都正确后，再执行真实任务。

## 7. 常用操作

```text
/ag-plan 先分析这个需求并给出计划
/ag-dev 按已确认计划实施，不要修改未授权文件
/ag-review 只读评审当前改动
/ag-flow 走一次计划、开发、评审工作流
/ag-models 查看角色当前模型
/ag-switch 临时切换某个角色的 Provider 和模型
/ag-default review 清除 review 的临时选择
/ag-reload 重新读取 JSON 配置
/ag-status 查询任务或工作流状态
/ag-result 查看结果
/ag-pause <编号> 暂停
/ag-resume <编号> 恢复
/ag-cancel <编号> 取消
```

配置文件变化后使用 `/ag-reload`。发布包中的程序文件变化后，重启 Claude Code。

## 8. Provider 的使用要求

- API Provider 需要在 `providers.json` 中配置地址、协议、Key 和模型。
- Codex Provider 需要另外在本机安装并登录 Codex CLI，Router 调用本机 CLI，不保存 Codex 登录信息。
- OpenCode API Provider 需要填写自己的 OpenCode API Key，并按服务商要求填写地址和请求头配置。
- GUI 中可以点击“添加本机 Codex”配置 Codex。它使用本机已登录的 `codex` CLI，不填写 API Key。没有安装 Codex 的电脑可以完全跳过它。
- 其他兼容服务也可以新增 Provider。常见的 OpenAI 兼容服务只需填写 Provider ID、API 地址、Key、模型列表和默认模型。需要特殊协议或 CLI 的服务，后续再增加对应适配器。
- GUI 中的 Provider 类型和协议使用下拉框选择，当前只显示已经实现并验证过的 API 模型和本机 Codex CLI。后续新增适配器后再扩展选项。
- 下拉框允许直接输入其他值，便于高级用户编辑实验配置。直接修改 `providers.json` 也仍然支持，但必须使用 Router 已实现的类型和协议，否则 `/ag-doctor` 或配置重载会报告错误。
- mock Provider 只用于本地验证流程，不代表真实模型能力。

## 9. 更新

更新时不需要重新下载源码：

1. 打开 Releases 页面下载新版本 ZIP。
2. 关闭 Claude Code。
3. 解压到原来的 Router 目录，或解压到新目录。
4. 如果目录变了，修改项目 `.mcp.json` 中的 `command` 路径。
5. 保留原来的 `providers.json`、`agent-router.json` 和 SQLite 数据库。
6. 重新打开 Claude Code，执行 `/ag-doctor` 和 `/ag-reload`。

更新包不会自动覆盖你的账号配置，也不会迁移其他电脑上的数据库和聊天历史。

### 升级时会不会丢账号

不会。升级器只更新当前 Agent Router 程序目录中的可执行文件、命令模板和说明文档。以下内容位于用户目录或项目目录，升级时会保留：

```text
~/.agent-router/providers.json
~/.agent-router/projects/
项目目录/agent-router.json
项目目录/.mcp.json
项目目录/.claude/commands/
```

API Key 不会重新生成，也不会上传。升级前仍建议备份 `providers.json`。

## 10. 当前版本的边界

当前发布包是便携式 ZIP，不是 MSI、DMG 或 PKG 安装器。它已经不需要 Python 和源码，但项目接入仍需要把 MCP 配置和命令模板放进目标项目。后续接口稳定后，再增加真正的系统安装器和图形化账号配置工具。
