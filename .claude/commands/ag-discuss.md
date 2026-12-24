用户输入 $ARGUMENTS

若用户在给出最后一项决定时明确要求生成计划，可用一次 action=plan、confirmed=true，revision 参数传当前版本。note 仅写新业务决定，排除流程要求和版本号。核对 discussion_notes，避免重复记录。此确认仅限出计划。

在宿主会话讨论需求，支持 PRD、计划或口头描述。新需求用 agent_workflow_start，kind=discuss，request 写脱敏需求，若用户指定模拟则 simulate=true。已有明确草稿先用 agent_workflow_status，缺编号时用 agent_workflow_history 查候选，目标不明先问。用 agent_workflow_advance 的 action=note、note 和最新 revision 追加用户已确认的决定，保留原记录。一次只问一个关键问题，不猜答案。用户明确要求生成计划才用 action=plan、confirmed=true，计划后停下等开发确认。不要把整个聊天或密钥存入草稿。
