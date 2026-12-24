# Agent Router 方案草稿

## 1. 文档定位

Agent Router 是一个通用的本地任务调度层。

当前在 `claude-router` 目录中开发和验证，`vs-server` 只是历史起点和未来接入项目。方案稳定后，再接入多个项目和其他电脑。

第一阶段主要由 Claude Code 作为使用入口，后续保留 CLI、MCP、HTTP API 和其他 Agent 接入能力。

## 2. 目标

- 手动选择 Agent、供应商和模型
- 按计划、开发、测试、工程评审和业务评审分配任务
- 统一处理权限确认
- 统一显示状态、Token、耗时和摘要
- 支持暂停、停止、取消和恢复
- 供应商额度耗尽后暂停，由用户手动切换并继续
- 支持多个项目和多台电脑
- 不把 API Key、OAuth 信息或项目机密写入项目配置

## 3. 总体结构

```text
Claude Code / CLI / Web / 其他 Agent
                    |
              MCP / CLI / API
                    |
              Agent Router Core
       ┌────────────┼────────────┐
       │            │            │
  Task Manager  Permission   Checkpoint
  State Machine Event Store  Summary
       │
  Provider Adapter
   ├── 智谱
   ├── OpenCode
   └── Codex / ChatGPT
```

Router Core 只使用统一的任务、事件、权限和统计模型。Adapter 负责处理不同供应商或 Agent 的认证、请求、流式事件、工具调用、错误和能力差异。

## 4. 组成部分

### 4.1 Router Core

- 创建和排队任务
- 选择角色、供应商和模型
- 管理任务状态
- 处理暂停、停止、取消和恢复
- 创建检查点
- 生成运行摘要
- 记录事件和错误

### 4.2 Provider Adapter

每个后端独立实现统一接口，包括：

- 健康检查
- 模型列表
- 创建会话
- 发送消息
- 流式输出
- 工具调用
- 取消请求
- 恢复会话
- Token 使用量
- 错误转换
- 能力声明

能力不强行假设所有后端一致。每个 Adapter 需要声明是否支持流式输出、工具调用、暂停、取消、恢复、精确 usage 和文件控制。

### 4.3 MCP Server

MCP Server 是 Claude Code 的第一种接入方式，首批工具包括：

- `agent_list_providers`
- `agent_list_models`
- `agent_use_provider`
- `agent_start`
- `agent_status`
- `agent_events`
- `agent_result`
- `agent_pause`
- `agent_cancel`
- `agent_resume`

### 4.4 CLI

CLI 用于调试、备用操作和没有 MCP 的客户端。命令形式可以采用：

```text
agent providers
agent use zhipu-main
agent plan --project current
agent status run-001
agent pause run-001
agent cancel run-001
agent resume run-001
```

### 4.5 项目管理

项目管理负责注册项目、读取项目配置、保存项目运行记录和限制项目权限。`vs-server` 只作为一个注册项目，不作为全局固定结构。

### 4.6 机器管理

机器级配置保存供应商地址、API Key、ChatGPT 登录状态、本机工具、缓存和默认设置。敏感信息不进入项目目录。

## 5. 角色

### 计划专家

默认只读。读取需求、项目规则和代码，输出范围、方案、文件清单、风险和验收标准。

### 开发专家

在授权范围内修改代码、调用工具、编译和测试。默认禁止 Git commit、Git push 和数据库写入。

### 测试专家

执行编译、静态检查和测试，默认不修改业务代码。

### 工程评审专家

检查调用关系、异常、并发、事务、兼容性、编译和回归风险。

### 业务评审专家

对照需求、项目记忆和业务规则检查实现是否偏离。

角色、供应商、模型和权限模式可以分别配置。

## 6. 配置边界

### 机器级配置

- 供应商逻辑名称
- API Key 和 OAuth 状态
- 实际 base URL
- 可用模型
- 本机工具和能力
- 默认超时、并发和缓存

### 项目级配置

- 项目名称和根目录
- 角色配置
- 默认供应商和模型
- 允许使用的供应商
- 权限策略
- 项目规则和记忆
- 任务和运行记录位置

临时命令参数优先级最高，其次是任务配置、项目配置、机器配置和系统默认值。

## 6.1 Provider 配置档案

Provider 采用类似 CC-Switch 的配置档案。一个档案集中保存一个账号或登录连接的完整信息，Router 通过档案 ID 进行切换。

档案字段包括：

- 档案 ID
- 显示名称
- 供应商
- 协议类型
- API 地址
- 认证方式
- API Key 或凭据引用
- 模型列表
- 默认模型
- 是否启用
- 能力覆盖配置

示例结构如下：

```json
{
  "profiles": {
    "zhipu-main": {
      "vendor": "zhipu",
      "protocol": "openai-compatible",
      "base_url": "供应商地址",
      "auth_type": "api_key",
      "api_key_ref": "zhipu-main",
      "models": ["模型名称"],
      "default_model": "模型名称",
      "enabled": true
    },
    "zhipu-backup": {
      "vendor": "zhipu",
      "protocol": "openai-compatible",
      "base_url": "供应商地址",
      "auth_type": "api_key",
      "api_key_ref": "zhipu-backup",
      "models": ["模型名称"],
      "default_model": "模型名称",
      "enabled": true
    },
    "codex-chatgpt": {
      "vendor": "openai",
      "protocol": "codex-app-server",
      "auth_type": "chatgpt_login",
      "models": ["ChatGPT 可用模型"],
      "enabled": true
    }
  }
}
```

智谱和 OpenCode 这类 API 档案通常需要地址、协议和 API Key。Codex 档案使用 Codex App Server 和 ChatGPT 登录状态，通常不填写普通 API Key。项目配置只引用允许使用的档案 ID，角色可以分别绑定不同档案。

## 6.2 Tool Profile 和代码智能

工具也采用独立的配置档案。Provider Profile 表示模型服务或 Agent 账号，Tool Profile 表示代码理解、编译、测试和运行能力。

首批工具档案包括：

- `idea-mcp`
- `jetbrains-ide-cli`
- `shell`
- `maven`
- `git`
- `database`

Tool Profile 至少包含：

- 工具 ID
- 工具类型
- 启动方式或连接地址
- 支持的操作
- 工作目录限制
- 权限模式
- 是否允许联网

JetBrains 的 IDEA MCP 和未来的 IDE CLI 可以作为代码智能工具接入，为 Agent 提供符号解析、引用查找、诊断、重构、调试和性能分析能力。Router 通过 Tool Adapter 统一这些工具的调用和结果记录。

## 6.3 Agent Profile 和执行节点

Agent Profile 表示实际执行任务的 Agent，例如 Claude Code、Codex 和 OpenCode。执行节点表示 Agent 运行的位置，例如本机、开发服务器、CI 节点或远程电脑。

任务选择时同时考虑：

- Agent Profile
- Provider Profile
- Tool Profile
- Execution Node
- 项目权限

这使 Router 可以把模型服务、Agent、代码智能工具和运行机器分别替换，不把某一个 IDE 或供应商写死在核心逻辑中。

## 7. 权限模式

### plan

- 允许读取项目
- 允许分析代码
- 不允许修改文件
- 不允许执行写操作

### develop

- 允许受控修改代码
- 允许编译和测试
- 禁止 Git commit 和 push
- 数据库默认只读

### review

- 只读
- 允许查看 Diff 和运行检查
- 不允许修改业务代码

删除文件、数据库写入、DDL、Git 操作、上传文件、访问新外部地址、执行未知脚本和高费用模型需要额外确认。

## 8. 任务状态

每个任务拥有唯一 `run_id`，建议状态包括：

```text
queued
starting
running
reading_task
reading_code
calling_model
using_tool
waiting_approval
paused_waiting_user
provider_exhausted
cancelling
cancelled
completed
failed
stale
```

关键原则如下：

- 额度耗尽不是普通失败
- 用户停止后不能继续产生新操作
- 恢复不能盲目重复已经完成的修改
- 开发任务恢复必须以实际工作区 Diff 和检查点为准

## 9. 任务记录

第一版采用 SQLite 保存任务、消息索引、状态、事件、Token、耗时和检查点。可读的摘要和结果继续保存为 Markdown，原始事件可以导出为 JSONL。

建议的项目结构如下：

```text
project/
└── agent/
    ├── project.yaml
    ├── roles.yaml
    ├── permissions.yaml
    ├── memory.md
    └── runs/
        └── run-20261215-001/
            ├── request.json
            ├── status.json
            ├── events.jsonl
            ├── checkpoints/
            ├── result.md
            └── error.log
```

供应商实际地址、密钥和登录状态不放在这里。

## 10. 状态、Token、耗时和摘要

任务详情至少显示：

- 角色
- 供应商
- 模型
- 当前状态
- 当前阶段
- 运行时间
- 输入 Token
- 输出 Token
- 总 Token
- 最近事件
- 最近摘要
- 错误信息
- 已修改文件

不展示模型内部思维链，只保存可审计摘要，包括已完成步骤、当前阶段、工具、修改文件、发现的问题、下一步和验证结果。

供应商不提供准确 usage 时，必须显示不可用或估算，不能伪造精确值。

## 11. 手动切换和恢复

不默认跨供应商自动切换。

额度耗尽时：

1. 暂停当前任务。
2. 显示供应商、模型和限制错误。
3. 保存状态、事件和检查点。
4. 用户手动切换供应商或模型。
5. 用户恢复任务。
6. 新后端读取工作区、检查点和摘要。
7. 继续未完成部分。

如果后端不支持原会话恢复，则创建新会话，并传入检查点摘要。恢复前必须检查实际工作区变化。

## 12. MVP 范围

第一版先实现：

1. 通用本地 Router Core
2. 项目注册和配置读取
3. 机器级供应商配置读取
4. MCP Server
5. CLI 备用接口
6. 供应商列表和手动选择
7. 只读计划任务
8. 只读评审任务
9. 状态、事件、Token 和耗时记录
10. 摘要输出
11. 手动停止和取消
12. 额度耗尽后的暂停
13. 手动切换后的继续
14. 基础权限确认

当前原型已经完成 Router Core、Mock Provider、SQLite 持久化、任务重载、MCP stdio 接口、CLI、项目配置加载和基础权限模型。真实供应商接入仍待后续实现。

第一版暂不实现自动 fallback、复杂并行专家组、自动 Git、自动数据库写入、图形化 Web 面板和完全复制 Qoder UI。

## 13. 开发顺序

### 阶段一

确认目录结构、配置格式、任务模型、事件模型、权限模型和验收标准。

### 阶段二

实现 Router Core、状态机、事件记录和本地运行记录。

### 阶段三

实现 MCP 和 CLI，让 Claude Code 可以查询供应商、启动任务和查看状态。

### 阶段四

建立 Tool Profile 和 Tool Adapter 接口，先以 IDEA MCP 为只读代码智能工具，打通符号、引用和诊断结果记录。

### 阶段五

接入一个真实后端，打通只读计划、流式输出、摘要和 usage。

### 阶段六

实现权限确认、暂停、停止、检查点和恢复。

### 阶段七

接入其他后端，实现手动切换和能力差异处理。

### 阶段八

实现受控开发、IDEA MCP、编译和测试。

### 阶段九

实现多项目初始化、多电脑配置和远程扩展。

## 14. 多项目和多电脑

多项目是正式目标。每个项目拥有独立的规则、角色、权限和运行记录。

多电脑第一阶段采用每台机器独立运行的方式。换电脑时重新安装 Router、配置供应商、登录 ChatGPT、配置 IDEA MCP，并执行初始化和诊断。

后续再增加 Router Hub、远程设备注册、远程任务、机器能力发现和远程审计。

## 15. 风险

- OpenCode 是否支持完整工具调用和 usage，需要实际验证。
- 智谱不同接口的模型列表、工具调用和 usage 字段可能不同。
- Codex App Server 的事件、取消和恢复能力需要验证。
- Claude Code 是否实时显示 MCP progress 需要实测。
- 不同后端的暂停和恢复语义可能不一致。
- 工作区被外部修改时，不能只依赖模型上下文恢复。
- 同一个工作区不能让多个开发任务同时修改同一批文件。
- 项目敏感代码是否允许发送给不同供应商，需要项目级配置。

## 16. 第一阶段验收

- 可以在当前目录启动本地 Router。
- 可以注册和查看供应商。
- 可以手动选择供应商。
- Claude Code 可以通过 MCP 查询 Router。
- 可以启动只读计划任务。
- 可以查看状态、事件、耗时、Token 和摘要。
- 额度耗尽后任务会暂停，而不是自动切换。
- 手动切换后可以从检查点继续。
- 密钥不会出现在项目文件中。
- `vs-server` 只作为后续接入项目，不影响当前通用设计。

## 17. 待讨论问题

- 第一版优先接入智谱、OpenCode 还是 Codex。
- 运行记录先使用 JSON 文件还是直接使用 SQLite。
- Claude Code 的 MCP 接口是否作为唯一第一版入口。
- 是否第一版就接入 IDEA MCP。
- 开发任务的文件修改边界如何定义。
- 是否允许同一项目同时运行多个只读任务。
- 第一版是否需要简单的本地状态查看页面。

