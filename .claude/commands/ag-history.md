用户输入 $ARGUMENTS

调用 agent_workflow_history，关键词作为 query，空输入查最近 10 条。按更新时间列出序号、编号、标题、类型、模拟标记、阶段、状态和父编号。旧记录无时间就标注未知。用户要求选择或查看详情时，用交互选项选择一条，无法交互则沿用刚展示的序号。按原列表对应的 workflow_id 调用 agent_workflow_status，不按重新排序后的序号取值。不要启动或修改任务。
