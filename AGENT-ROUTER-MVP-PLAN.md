# Agent Router MVP 开发计划

## 目标

在 Claude Code 中验证一条真实的多阶段开发流程。Claude Code 继续负责宿主会话和项目上下文，Agent Router 负责任务编排、阶段交接和执行器选择。

## MVP 范围

### 1. 工作流核心

- 创建任务并保存任务类型、角色、阶段和项目根目录
- 支持 `plan`、`develop`、`review` 三个角色
- 支持完整功能流程的阶段交接
- 支持缺陷修复的短流程
- 保存计划、开发说明、测试结果和评审结果
- 支持状态、事件、Token、耗时、暂停、恢复和取消

### 2. 上下文交接

- 引入统一的 `ContextPackage`
- 默认使用经过整理的交接内容，不自动转发全部聊天记录
- 允许保存来源 Agent、来源会话、需求、决定、相关文件、计划、验收条件和评审重点
- 为同一 Agent 预留 `resume` 会话标识

### 3. 执行器

- 保留 Mock 执行器用于本地测试
- 保留 OpenAI-compatible API 执行器，用于智谱等模型
- 新增 Codex CLI 执行器，复用本机 Codex 登录、项目目录和 `AGENTS.md`
- 角色和执行器解耦，Codex 可以用于计划、开发或评审
- Provider 配置通过 `kind` 和 `protocol` 区分 API 模型与 Agent Runtime

### 4. Claude Code 接入

- 保留现有 `/ag-plan`、`/ag-dev`、`/ag-review` 命令
- 增加统一上下文交接格式和工作流说明
- 现阶段使用项目命令验证体验，后续再打包成正式插件
- MCP 作为可选接入协议，不作为工作流核心

## 目录职责

```text
src/agent_router/
├── router.py       工作流和任务生命周期
├── models.py       Task、ContextPackage 等稳定数据模型
├── adapters.py     API、Mock、Codex CLI 执行器
├── config.py       机器级执行器和项目级角色配置
├── storage.py      SQLite 任务、事件和上下文持久化
└── mcp_server.py   可选 MCP 接入层
```

## 实施顺序

1. ContextPackage 和任务上下文持久化
2. Executor 抽象和 Codex CLI 适配器
3. 配置加载支持 API 与 CLI 两类执行器
4. Router 将角色选择、上下文和会话传给执行器
5. 增加本地测试和 Codex CLI dry-run 测试
6. 更新 Claude Code 命令和测试文档
7. 用 Mock 完成完整流程，再用智谱和 Codex 做真实验证

## 暂不做

- 多电脑远程调度
- 云端任务中心
- 自动故障转移
- 默认完整聊天记录同步
- 独立 IDE 图形界面
- Codex app-server 的完整协议适配

## 验收标准

- 同一个项目可以为三个角色分别配置 API 或 Codex CLI
- Codex 可配置为任意角色
- 计划结果可以作为开发阶段的 ContextPackage
- 开发结果和测试结果可以作为评审阶段的 ContextPackage
- API Provider 与 Codex CLI 的认证方式和能力限制清晰可见
- 现有 22 个测试继续通过，并新增上下文和 Codex Adapter 测试
