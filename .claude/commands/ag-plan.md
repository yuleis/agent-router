使用 Agent Router 的 `plan` 角色执行用户的任务。

任务内容：
$ARGUMENTS

调用结束后，除非用户明确要求只回复指定内容或省略统计，在答复第一行用 agent_start 实际返回值显示 role、provider/model、run_id、status、输入/输出/总 Token、elapsed_ms（Router 耗时）。如果缺少统计，使用同一 run_id 调用 agent_result 补查，不重新执行任务。未知值标明未返回，不用宿主耗时替代。临时选择优先于项目默认值。

请先利用当前 Claude Code 会话中已经获得的上下文完成任务，包括项目规则、用户已确认的需求、已读文件和讨论结论。然后通过 `agent_start` MCP 工具执行任务。

将必要的阶段交接内容放入 `context`，至少包含 request、conversation_summary、confirmed_requirements、decisions、relevant_files 和 acceptance_criteria。不要传递完整聊天记录或系统提示词。不要要求用户填写 JSON、provider 或 model。Provider 和模型从当前项目的 `agent-router.json` 中读取。如果用户没有提供任务内容，请先询问任务目标。
