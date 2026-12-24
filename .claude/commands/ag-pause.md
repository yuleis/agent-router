用户输入 $ARGUMENTS

工作流 wf- 编号先用 agent_workflow_progress 查询最新 revision，再用 agent_workflow_advance，action=pause。pending_control=pause 表示本阶段继续执行，到下一等待点或评审前再暂停。最后一个阶段可能直接结束。以下仅适用于单次任务。

请通过 Agent Router 的 `agent_pause` 工具暂停用户指定的任务。需要 run_id 时，使用最近一次 `agent_submit` 返回的 run_id，或先询问用户。返回任务状态。
