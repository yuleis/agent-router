帮助用户临时选择 Agent Router 的角色、Provider 和模型，不修改任何 JSON 配置。

用户输入 $ARGUMENTS

交互流程：
1. 调用 `agent_list_roles` 获取角色。使用 Claude Code 的交互式选项让用户选择角色，不要要求用户输入 JSON。
2. 调用 `agent_list_model_options`，传入所选角色。使用交互式选项显示模型列表，选项显示为 `provider / model`。
3. 用户选择后调用 `agent_select_model` 保存本次会话的临时选择。
4. 明确显示最终选择，并询问用户是否用该选择执行任务。

如果用户已经提供 `provider/model`，可以跳过选项展示，仍需调用 `agent_select_model`。不要显示 API Key。以后其他 Agent 可以复用这三个 MCP 接口，用自己的 UI 实现同样的两步选择流程。
