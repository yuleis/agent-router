用户输入 $ARGUMENTS

工作流 wf- 编号使用 agent_workflow_progress 查询最新 revision，再调用 agent_workflow_advance，action=cancel。pending_control=cancel 表示已请求，等待执行器退出后再确认最终状态。取消不会回滚文件或保证远端停止计费。以下仅适用于单次任务。

请通过 Agent Router 的 `agent_cancel` 工具取消任务。

如果用户提供了 run_id，就使用该 run_id。若没有提供，先询问 run_id。返回取消后的任务状态，不要显示任何 API Key。
