用户输入 $ARGUMENTS

若为工作流 wf- 编号，调用 agent_workflow_status，展示最终产物、评审结果、测试与已知总用量。不要重复启动任务。以下仅适用于单次任务。

请通过 Agent Router 的 `agent_result` 工具查询任务最终结果。

如果用户提供了 run_id，就使用该 run_id。若没有提供，先询问 run_id。返回状态、角色、Provider、模型、结果、摘要、错误、Token 和耗时，不要显示任何 API Key。
