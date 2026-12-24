用户输入 $ARGUMENTS

工作流各阶段显示 usage.uncached_input_tokens（若有），缓存已包含在输入中。runtime_stats.command_output_chars 为已上报命令输出字符合计，largest_command_output_chars 为单次最大值，注明 commands_with_output_stats / commands 覆盖数。未上报不当作零，不将字符数换算成 Token 或费用。

如果 review_evidence.diff.line_counts 存在，按文件列出本轮差异附件的 +added / -removed 行数。仅统计已纳入附件的路径，历史缺失和跳过的文件不得补零。附件统计不代表服务商成功接收，也不能证明整个项目的改动范围。

若有 review_evidence.diff，单列已附差异、跳过路径及原因。当前源码覆盖完整与差异覆盖完整分开说明。incomplete_diff_evidence 代表需人工复核。没有 diff 字段时勿声称已核对前后版本。

先看 development_change 和 review_change 的 reason。api_profile_changed 表示同名 API 的地址或密钥变了，不能断定换了账号。api_profile_unverified 表示旧记录没有可核对的配置。提示核对本机配置，不展示密钥、原始地址或 confirmation_id。

严格按 review_change.applies_to 的实际值说明确认时机。before_development 或 waiting_approval 时，必须先核对变化并重新确认评审目标，才能开始开发。before_review 表示评审前需确认。只有 completed 且值为 future_rereview_only 才说明本次已经结束。

若有 review_change，previous 和 current 依次包含服务商、模型、类型。以“原服务商 / 模型 → 当前服务商 / 模型”展示，空模型显示本机默认，避免原样列出数组。当前候选为空时提示检查配置。可用 /ag-switch 恢复临时选择。review_pending 表示保留了开发结果，提醒用户核对评审目标后仅重试评审。查询时不推进。

completed 是已结束。只有顶层 waiting_approval 表示等待开发审批，不能从阶段名、历史 approved 或历史事件推断当前还需审批。

工作流若出现 provider_limit，明确显示失败阶段、服务商、模型、错误及尚未自动重试。HTTP 429 只说明额度或限流问题，不推测重置时间。若有 retry_after_seconds，按 observed_at 说明收到响应时建议等待多久。提示可选 1 等待恢复、2 切换该角色模型。仅查询，不执行切换或重试。评审失败时说明无需重复开发。

若返回 first_output_ms，展示 API 首个可见文本分片耗时。reasoning_effort 是 Router 请求的推理强度，无法据此保证服务端执行效果。runtime_stats 是 Codex CLI 完成的命令、MCP 调用和文件变更事件计数，不能当作模型调用次数或实际文件数。

event_age_ms 表示距最近一次事件的时间，长时间无新事件不能判定卡死或重试。verification.started 表示正在独立验证，即使开发执行器已完成。verification 单列测试状态、退出码与耗时，耗时已计入 execution_ms。若有 tests_run，列出运行数、失败、错误、跳过、预期失败及意外成功。incomplete 表示测试报告不完整，即使退出码为 0 也不能报通过。uncached_input_tokens 是已报告的非缓存输入。handoff 内各项是字符数，不折算成 Token 或费用。

若返回 cached_input_tokens，单列已知缓存输入，它已包含在输入中。若 missing_cache_usage 非零说明仅部分阶段报告。没有缓存信息时不得推断缓存为零或估算费用。

fix_round=0 表示首轮，大于零表示第几轮修复或复审。只有 retry=true 的记录才是同轮重试。

totals.missing_elapsed 大于零时仅展示已知耗时。running 表示数据库最近记录，不能证明执行器仍在线。elapsed_ms 为当前已过时间或已完成执行用时，estimated 为真时标明包含估算。

若输入或当前明确目标为 wf- 开头的工作流编号，优先调用 agent_workflow_progress，仅需要查看详细产物时调用 agent_workflow_status。按阶段列出执行器、状态、运行时长、最近事件和输出分片数，展示 totals 中累计执行毫秒和已知 Token，含重试与复审，不含宿主和人工等待。缺少用量时注明 missing_usage，不推测进度百分比。没有新事件不能推断卡住、重试或成功。只查询一次。

没有明确目标且无 run_id 时调用 agent_workflow_history，按关键词查找最近工作流。若有多条候选使用交互选择，无法交互则显示编号列表供选择。使用所选记录的 workflow_id 查询，禁止自动推进。以下仅适用于单次任务。

请通过 Agent Router 的 `agent_status` 工具查询任务状态。

如果用户提供了 run_id，就使用该 run_id。若没有提供，先询问 run_id。返回状态、角色、Provider、模型、Token 和耗时，不要显示任何 API Key。
