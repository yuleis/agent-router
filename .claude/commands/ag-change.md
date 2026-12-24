用户输入 $ARGUMENTS

结合 discussion_notes、approval_notes 和原需求核对旧规则，用 previous_requirement 写变更前的脱敏摘要，保留旧值。request 写变更后完整目标，保留仍适用的条件。旧摘要仅供本地对照，无法确认时省略，不猜测。

用 agent_workflow_history 查找原任务，目标不明先让用户选择。用 agent_workflow_status 读取原编号及 revision。用 agent_workflow_change 新建关联草稿，request 写变更后目标、reason 写用户明确的原因（未知写未说明）、source 写口头或文档出处，context 只传仍有效的脱敏决定和必要资料摘要。展示新旧编号、变化和影响，提醒旧任务状态未变。不要自动规划、开发或取消旧任务。
