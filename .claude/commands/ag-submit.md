请通过 Agent Router 的 `agent_submit` 工具在后台提交任务，使用用户指定的角色或项目默认角色。不要要求用户填写 JSON、provider 或 model。返回 run_id 和当前状态，不要等待任务完成。

任务内容：
$ARGUMENTS

如果用户明确要求测试暂停、恢复或取消，可以使用内置 `mock-slow` Provider，并传入模型 `mock-slow`，让任务分段运行。普通任务仍使用项目角色配置。
