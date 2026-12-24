用户输入 $ARGUMENTS

工作流 wf- 编号使用 agent_workflow_progress 查询最新 revision，再用 agent_workflow_advance，action=resume。若暂停请求尚未生效则撤回，不重跑当前阶段。若暂停在评审前将继续只读评审，若暂停在开发确认前仍需用户明确确认。以下仅适用于单次任务。

请通过 Agent Router 的 `agent_resume` 工具恢复用户指定的任务。需要 run_id 时，使用最近一次 `agent_submit` 返回的 run_id，或先询问用户。返回任务状态。
