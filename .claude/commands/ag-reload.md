请调用 Agent Router 的 `agent_reload_config` 工具，重新加载当前项目的 `providers.json` 和 `agent-router.json`。

向用户报告重载是否成功，以及当前启用的 Provider 名称。不要显示或复述任何 API Key。
若 role_errors 非空，指出哪些角色不可用，提示用 /ag-models 查看，/ag-switch 重新选择或 /ag-default 清除临时选择。不要自动切换。
若 project_changed 为 true，提醒用户项目标识或根目录已改变，旧项目的临时选择已清除。
