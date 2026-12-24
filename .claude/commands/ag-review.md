使用 Agent Router 的 `review` 角色执行用户的评审任务。

任务内容：
$ARGUMENTS

调用结束后，除非用户明确要求只回复指定内容或省略统计，在答复第一行用 agent_start 实际返回值显示 role、provider/model、run_id、status、输入/输出/总 Token、elapsed_ms（Router 耗时）。如果缺少统计，使用同一 run_id 调用 agent_result 补查，不重新执行任务。未知值标明未返回，不用宿主耗时替代。临时选择优先于项目默认值。

请将需求、计划、实际修改文件、测试结果和评审重点整理成 `context`，再通过 `agent_start` MCP 工具执行任务。不要传递完整聊天记录或系统提示词。不要要求用户填写 JSON、provider 或 model。Provider 和模型从当前项目的 `agent-router.json` 中读取。优先进行只读分析并给出问题、风险和建议。如果用户没有提供任务内容，请先询问评审目标。
