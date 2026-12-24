使用 Agent Router 的 `develop` 角色执行用户的开发任务。

任务内容：
$ARGUMENTS

调用结束后，除非用户明确要求只回复指定内容或省略统计，在答复第一行用 agent_start 实际返回值显示 role、provider/model、run_id、status、输入/输出/总 Token、elapsed_ms（Router 耗时）。如果缺少统计，使用同一 run_id 调用 agent_result 补查，不重新执行任务。未知值标明未返回，不用宿主耗时替代。临时选择优先于项目默认值。

请使用当前会话和计划阶段已经确认的上下文。通过 `agent_start` MCP 工具执行任务，并将计划、设计决定、相关文件和验收标准作为 `context` 传入。不要传递完整聊天记录或系统提示词。不要要求用户填写 JSON、provider 或 model。Provider 和模型从当前项目的 `agent-router.json` 中读取。涉及写文件或执行命令时，遵循当前角色的权限确认规则。如果用户没有提供任务内容，请先询问任务目标。

如果任务需要修改项目文件，先调用 `agent_check_permission`。只有用户明确确认后，才调用 `agent_write_file` 并传入 `confirmed=true`。没有确认时不得写文件。

如果任务需要执行 Shell 命令，先调用 `agent_check_permission` 检查 `shell.execute`。只有用户明确确认后，才调用 `agent_run_shell` 并传入 `confirmed=true`。没有确认时不得执行命令。
