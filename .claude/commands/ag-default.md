用户输入 $ARGUMENTS

请调用 Agent Router 的 `agent_clear_model_selection` 工具，清除临时 Provider/模型选择，让任务恢复使用项目 `agent-router.json` 的角色配置。

如果用户指定了角色，只清除该角色。没有指定角色时清除所有角色。返回清除结果和后续使用项目配置的说明，不要显示 API Key。
