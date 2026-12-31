# Changelog

## 1.0.37 (2026-12-31)

- **feat(compact)：效果调试开关 + 数值参数（默认值 = 当前行为，0/改值用于 A/B 对比）**
  - 开关（0 = 回退旧行为）：`SEED_CONTEXT_COMPACT_SAFE_UNITS`（安全压缩单元切分）、
    `SEED_CONTEXT_COMPACT_PIN_USER_TEXT`（用户原始指令 pin）、`SEED_CONTEXT_COMPACT_TIERED_BUDGET`（三级预算）
  - 数值参数：`SEED_CONTEXT_COMPACT_PIN_MAX_CHARS`(16000)、`SEED_CONTEXT_COMPACT_FORCE_RATIO`(0.85)、
    `SEED_CONTEXT_COMPACT_EMERGENCY_RATIO`(0.95)、`SEED_CONTEXT_COMPACT_ADAPTIVE_TRIGGER_FACTOR`(1.5)、
    `SEED_CONTEXT_COMPACT_ADAPTIVE_TOOL_RATIO`(0.75)
  - 压缩日志一行带全量决策字段：`tier / budget_tokens / cut_reason / pinned_user_chars / summary_chars / adaptive / switches`

## 1.0.36 (2026-12-31)

- **chore(lint)：ruff 基线 1635 → 0（无行为变更）**
  - `Optional[X]` → `X | None`（带 `from __future__ import annotations` 的文件）、未用导入清理、import 排序
  - `try/except/pass` → `contextlib.suppress`、嵌套 if 合并、未用变量清理、文件改 `with` 上下文
  - `llm_exec` 的 camelCase 公共构造参数（`baseURL`/`maxOutputTokens`/`topP`/`topK`）保留并加 `# noqa: N803`（调用方按关键字传参）

## 1.0.35 (2026-12-31)

- **fix(compact)：摘要写错消息 — 压缩锚点改用消息身份**
  - 投影消息的 `_source_idx` 被调用方 strip 后，`maybe_compact_context_messages` 退回投影下标，
    `persist_compact_summary` 又把它当持久化下标 → 摘要贴到别的消息上
  - 现在映射不到时 `boundary_source_idx` 留空；返回 `boundary_identity` / `boundary_fallback_identities`，
    写回时按身份回找（边界未落盘则锚定更早的已落盘消息，身份全不匹配则放弃写入）
- **fix(compact)：轮次用尽续跑 nudge 不再被当作「用户原始指令」pin 进摘要**
  - `_compact_pinned_user_text` 改用 `_is_auto_continue_nudge_message`（标记 + 前缀识别），
    补上前缀「上一段用完了」「【未完成事项】」「【策略切换触发】」
- **fix(compact)：task_runner / cron_sched 补齐 `on_compact` 回调** — mid-loop 压缩写回 `_compact_summary`；
  `cron_sched` 不再在工具循环前 strip 掉 `_source_idx`

## 1.0.34 (2026-12-31)

- **feat(compact)：安全压缩单元切分 — 单 user 轮内的长工具循环也能压缩**
  - 切点从「只看 role=user」改为「安全单元」（单个 user 消息 / 单个 assistant 消息 + 其 tool_calls 及其全部 tool 结果），
    `_split_compact_units` + `_compact_select_cut`
  - tool_call 与 tool 结果永远成组，切点不落 `role=tool`
  - 修复：单 user 轮长工具循环时 `user_idx` 只剩 1 个边界 → `old` 为空 → 压缩永不触发（只做 recent tail 截断）
- **feat(compact)：用户指令 pin** — 被切走的用户原始指令原文写入 compact block
  「`### 当前任务原始指令（原文保留）`」，不被摘要器抹掉（`_compact_pinned_user_text`）
- **feat(compact)：token 预算三级分层** — `_compact_tier_and_budget`：normal(<85%)/force(>=85%)/emergency(>=95%)，
  保留区预算默认 20000 / 8000 / 2000 tokens（`SEED_CONTEXT_COMPACT_{RECENT,FORCE,EMERGENCY}_TOKEN_BUDGET`）
- **fix(compact)：单 user 轮内压缩后投影中已无 user 消息时的 tail 合并** — `merge_llm_tail_into_full` 回退边界 1（跳过 system），
  由 `trim_already_persisted_tail` 按身份去重，避免把 system 消息重复落盘


## 1.0.33 (2026-12-31)

- **fix(proj_todos)：空 project_id 归到 `__unassigned__` 桶**
  - `_store_path` 统一归一（`_norm_pid`），未分类会话待办落 `projects-data/__unassigned__/todos/store.json`，
    不再有写到 `projects-data/todos/` 根目录的风险

## 1.0.32 (2026-12-31)

- **feat(project_state)：新增第二层「项目内 agent 工作状态」路径/读取助手**
  - `safe_agent_id` / `project_root` / `agent_state_path` / `read_agent_state` / `list_agent_states`
  - 路径 `<project_root>/.codeagent/<agent_id>/state.md`（project_root = registry path，空则 cwd）

## 1.0.31 (2026-12-31)

- **feat(project_state)：新增 `seed.core.project_state`** —— 项目级会话状态的路径与只读拼装助手
  - `state_root(agent_id, project_id)` / `shard_path` / `read_shard` / `list_shards` / `compose_state_text`
  - 布局与 `seed_tools.state_tools` 写入侧共享：`agents/<id>/projects-data/<pid>/state/{sessions,history,index.md}`
  - `compose_state_text` 拼「本会话分片 + 同项目其它会话摘要」，供 compact 后注入 system prompt 使用
  - 修正 `__version__` 与 pyproject 脱节（1.0.28 → 1.0.31）

## 1.0.30 (2026-12-31)

- **feat(proj_reg/llm_sess)：会话列表带上 `archived` 标记**
  - `list_project_sessions_meta` SELECT 增 `archived`（bool）
  - `list_stored_sessions_meta` 的快路径行新增 `archived` 字段
  - `SessionBus` Protocol：`list_sessions(..., include_archived=False)` + 新方法 `archive_session`

## 1.0.29 (2026-12-31)

- **feat(session_bus)：`SessionBus.call` Protocol 增加 `idempotency_key` / `result_contract`**
  - `idempotency_key`：同 key 同目标不重复执行（重放/续等既有调用）
  - `result_contract`：`default` = 结果契约（四字段 JSON），`none` = 纯文本

## 1.0.28 (2026-12-31)

- **feat(session_bus)：Protocol 增加 `create_project` / `create_session`**
  - 宿主注入的 session bus 可自主新建项目与空会话，补齐 `session_message`
    只能指向已有 `(project_id, session_id)` 的缺口
  - Protocol 可选实现：老宿主未实现时工具侧按异常兜底报错，不影响既有四个方法

## 1.0.27 (2026-12-31)

- **fix(mcp_client)：stdio 会话读超时后不再永久失步**
  - 根因：`_readline` 每次新建 daemon 线程读 stdout，超时后残留线程仍阻塞；
    且超时后会话不重置 —— 下一次响应对不上 id，后续调用全部超时
  - 修复：每个子进程一个常驻读线程 + 队列；读超时 → 杀掉子进程并清空会话，
    下次调用 `_start()` 自动重开（自愈）；`_request` 用 monotonic deadline 递减等待
  - 测试：`tests/test_mcp_client.py::test_stdio_timeout_recovers_on_next_call`

- **feat(llm_presets)：preset 多能力 —— `capabilities` 列表，解除 `use_type` 单值互斥**
  - `_cfg_capabilities(p)`：优先 `capabilities`，其次按 `supports_*` 回推，兜底 `use_type` → `chat`
  - 不再隐式补 `chat`：只勾了 `vision` / `image` 的 preset 保存后 capability 就只有它勾的那些
  - `save_presets` 写 `capabilities` 列表并按列表回写 `supports_*`；
    `_preset_to_cfg` 补 `supports_video_gen` 与 `capabilities`（老数据兼容）

- **feat(cron)：job 级 `log_experience` 开关 —— meta 任务不污染情景记忆**
  - `_cron_job_experience_disabled(jid)`：读 job 的 `log_experience`，缺省 = 开启（兼容老行为）
  - `save_cron_job` 持久化该字段；`cron_status_for_ui` 回显给前端
  - 两处经验日志入口（`_log_cron_experience_sync` / `run_cron_job_sync`）按 job 配置跳过
  - 测试：`tests/test_cron_log_experience.py` 7 passed

## 1.0.26 (2026-12-29)

- **fix(agent_tools)：无 tools.json / 只有 acquired.allow 的 agent 丢失 bash、file_write 等能力工具**
  - 根因：`_INNATE_DENY_NAMES` 在 1.0.25 里把 bash/file_write/file_edit 等「能力工具」和
    新增的「写/副作用工具」混在一张表里，`_default_innate_allowed()` 一律剔除；
    而 `acquired` 层又改成「只放显式 allow」→ 没有 tools.json 的新 agent、
    以及只有 `acquired.allow`（老 UI 保存形态）的 agent，bash 彻底消失
  - 修复：拆成 `_INNATE_DENY_NAMES`（能力工具，无配置时仍给 innate）与
    `_SIDE_EFFECT_DENY_NAMES`（写/副作用工具，始终默认拒绝）；
    `_default_innate_allowed(all_names, configured=...)` 按「该 agent 是否显式配了
    innate 层」决定是否套用能力工具 deny
  - 判定 `configured` 只看 `tools.json` 的 `innate.allow/deny` 是否非空——
    老 UI 只写 `acquired.allow`，不能算配置过
  - 测试：`test_no_tools_json_keeps_capability_tools` /
    `test_no_tools_json_side_effect_tools_denied` /
    `test_tools_json_without_innate_still_gets_bash`；两条老用例补上 innate 前置

## 1.0.25 (2026-12-29)

- **feat(session-bus)：会话间消息注入点 + `chat_ctx` / `session_call_chain` ContextVar**
  - `seed/core/agent_context.py`：`chat_ctx(agent_id, project_id, session_id)` 与
    `session_call_chain`（`set` 返回 reset token）
  - `seed/integrations/session_bus.py`：`SessionBus` 协议 + `register/get`（仿 cron_sched 单向注入），
    宿主可注册实现供 `session_tools` 调用
- **fix(compact)：中途压缩后遗留孤儿 `tool_projection` / 重复 tail**
  - `_clean_orphaned_tool_results/_tool_calls` 只校验紧邻 assistant 的连续 tool 块
  - `persist_compact_summary` + `build_api_projection_messages` 不把压缩边界锚在 tool 消息上（回退到归属 assistant，投影丢弃前导孤儿 tool）
  - `trim_already_persisted_tail` + `merge_llm_tail_into_full` 按消息身份去重重合并的 tail
- **feat(projection_audit)：快照保留策略与清理**
  - keep / max_days 保留策略、prune API、删除会话时清 `_audit`；去掉每会话保留份数上限，只按天数保留
- **fix(agent_tools)：工具分层判定**
  - acquired 层只放显式 allow，`innate.deny` 真正生效
  - 写/副作用工具（workspace_verify / refactor / db / cron_reload / dispatch / a2a / 生图…）默认 deny，不进 innate

### 测试

- 新增 `tests/test_session_bus.py`、`tests/test_orphan_tool_and_tail_merge.py`、
  `tests/test_projection_audit.py`（保留策略）、`tests/test_agent_tools_layers.py` 扩展；
  `tests/test_context_compact.py` fixture 改为更贴近真实 assistant tool_calls

## 1.0.24 (2026-11-25)

- **fix(responses): reasoning item 缺失时降级重试**
  - OpenAI 在「reasoning item 紧邻 function_call 但被丢弃」时会以 400 拒绝请求
    （"provided without its required following item"）
  - `_post_chat` 新增 `retry_transform` 钩子 `(status, body, params) -> params | None`：
    协议专属的降级路径，不影响既有的参数兼容重试
  - `llm_responses.strip_reasoning_items()` 剥离 `input[]` 中的 reasoning item，
    剥离后重试一次（模型改为重新推理，是有效但略低效的结果）
  - `llm_responses.is_missing_reasoning_item_error()` 精确识别该类 400，
    鉴权/限流等其他错误不触发重试
  - 非流式与流式两条路径均已接入

### 测试

- `tests/test_llm_responses_protocol.py` 新增 5 项（剥离、错误识别、钩子行为）
- `tests/test_llm_responses_e2e.py` 新增 1 项端到端：mock 服务端首次以 400 拒绝
  带 reasoning 的请求 → 客户端自动剥离并重试 → 成功返回（断言两次请求的 input 差异）

## 1.0.23 (2026-11-25)

- style: `llm_responses.py` 清理未使用变量、改用 `contextlib.suppress`；
  测试文件 import 排序修正（ruff F841 / SIM105 / I001）

## 1.0.22 (2026-11-25)

- **feat(responses): 新增 OpenAI Responses API 协议支持**（`POST {base_url}/responses`）
  - 新增 `seed/core/llm_responses.py` 协议适配器：
    - `build_responses_input()` / `to_responses_request()`：Chat Completions 形状 → Responses
      item 化请求体（`system`→`instructions`、`tool`→`function_call_output`、
      assistant `tool_calls`→`function_call`、`reasoning_content`→`reasoning` item）
    - `parse_responses_response()`：Responses `output[]` → Chat Completions 形状
      （`message`→content、`reasoning`→reasoning_content、`function_call`→tool_calls、
      usage `input_tokens`→`prompt_tokens`）
    - `iter_responses_stream()`：Responses SSE 事件流 → 既有 delta 事件形状
      （`response.output_text.delta`→delta、`response.reasoning_summary_text.delta`→reasoning_delta、
      `response.function_call_arguments.delta`→tool_calls、`response.completed`→done+usage）
  - `llm_exec.py` 接线：
    - `_get_completion_url()` → `{base}/responses`
    - `generate()` 新增 Responses 分支；`max_tokens`/`max_completion_tokens` 重命名逻辑对该协议跳过
      （Responses 用第三个键名 `max_output_tokens`）
    - 新增 `_stream_openai_responses()` 独立流式路径
  - 无状态全量回放：每轮重发完整历史作为 `input[]`，不使用 `previous_response_id`
  - `store: false`：服务端默认留存响应内容，本项目显式关闭
  - 协议矩阵与映射表文档：`docs/LLM_PROTOCOLS.md`

### 测试

- 新增 `tests/test_llm_responses_protocol.py`（28 项）：请求/响应/流式转换 + 与官方 OpenAI SDK
  契约一致性（`reasoning.effort` 合法值、请求键白名单）
- 新增 `tests/test_llm_responses_e2e.py`（5 项）：起本地 mock Responses 端点，跑通真实
  executor 的请求路径、请求体形状、流式解析、tool call 往返、tools 扁平化

## 1.0.21 (2026-11-25)

- fix(session_cache): `_memkey` 加入 `project_id`，修复跨项目会话串台 —
  根因：`_memkey(agent_id, session_id)` 只拼 `agent::session`，缺少项目维度。`session_id` 只在项目内唯一，
  两个项目都用 `web-chat` 时会命中同一份内存 Session 对象，项目 B 的消息直接追加进项目 A 的上下文且 `project_id` 被覆盖。
  磁盘持久化本身按项目目录隔离，只有内存缓存这层会串（现象：刷新后好像又对了）。
  - `_memkey(agent_id, session_id, project_id="")` → `agent::project::session`，`project_id` 为空时退化为旧格式保证兼容
  - `cron_sched` 两处调用点补 `project_id`
  - 新增 `tests/test_session_cache_memkey.py`（6 项，含"禁止无 project_id 的 _memkey 调用"守卫）

## 1.0.20 (2026-10-18)

- fix(llm_exec): 请求参数跨供应商兼容 —
  - `generate` / `generate_stream` 统一走新增的 `_post_chat()`：`400/422` 参数错误自动修正并重试一次（鉴权/限流/5xx 不重试）。
  - OpenAI 推理模型（`o1`/`o3`/`o4`/`gpt-5+`）自动发送 `max_completion_tokens`；DeepSeek NInfer 自动剥离非中性 `repetition_penalty`。
  - `max_tokens` clamp / Anthropic 分支改用 `get_max_tokens()` / `set_max_tokens()`，兼容两种字段名。

- fix(minimax): 思考模式/思考强度控制全部失效 — 三个独立缺陷：
  1. **关闭思考无效**：旧实现只传 `reasoning_split`，从不传 `thinking`，服务端因此始终思考（M3 实测：`enable_thinking=False` 仍返回 `<think>` 内联 CoT）。改为按模型能力传 `thinking={"type":"adaptive"|"disabled"}`。
  2. **思考内容污染正文**：`reasoning_split` 未显式传值时服务端默认把 thinking 内联进 `content`（`<think>…</think>` 被当成正文）。改为显式传 `reasoning_split=True/False`，思考走 `reasoning_content`。
  3. **`reasoning_effort` 被丢弃**：MiniMax 要求顶层参数且取值域为 `low|medium|high|xhigh|max`（不支持 `none`），旧代码只对 DeepSeek 生效。新增 `normalize_minimax_reasoning_effort()` 做档位归一。
- fix(minimax): 模型能力差异处理 — `MiniMax-M3.1-Flash-Preview` 强制 thinking（`disabled`→400）且强制 `reasoning_split=true`（`false`→400），现自动降级为 `adaptive`；M2.x 无法关闭 thinking，不再传无效的 `disabled`；`MiniMax-Text-01`/`VL-01` 无 thinking 能力，不传任何思考字段（此前会误传导致 400）
- fix(minimax): `_extract_reasoning_details_text` 解析实际 schema — 真实返回是 `[{"type":"reasoning.text","text":...}]`（list of blocks），旧实现只认 `{"summary":[...]}` 形态，导致 `reasoning_details` 一直解析为空
- feat(minimax): 新增 `MiniMax-M3.1-Flash-Preview`（强制 thinking + 思考深度档位）；默认聊天模型 `MiniMax-M2.7` → `MiniMax-M3`
- fix(minimax): 上下文窗口表补 `MiniMax-M3.1-Flash-Preview`（1M）
- feat(webui): 推理强度下拉从 `高/最高` 扩展为 `低/中/高/极高/最高`（MiniMax 全档位；DeepSeek 后端自动归一为 `high|max`）
- test: 新增 17 个用例覆盖 MiniMax 思考模式 wire payload（`tests/test_llm_exec_regressions.py` + `tests/test_model_providers.py`）

## 1.0.19 (2026-08-27)

- fix(core): `ToolExecutor` 调度参数 `tool_name` → `tool` — 消除与工具入参同名冲突（如 `mcp_call` 的工具参数也叫 `tool_name`，`execute_async("mcp_call", tool_name=..., ...)` 抛 `TypeError: got multiple values`，请求到不了 MCP server）。修复 mcp_call 调用必崩问题

## 1.0.18 (2026-08-27)

- feat(cron): host-injected job handler — 新增 `register_cron_job_handler()`，cron 任务触发改走宿主 chat 管道（宿主可注入自定义执行函数，不再固定内部实现）
- fix(cron): 循环前压缩与 WebUI 对齐 — 传入持久化 context_usage 让 `maybe_compact` 在 `n_before` 记录前触发（旧行为无 token 数据永不触发，首轮全量裸奔 1MB 请求体）；执行后回写 context_usage 供下次触发
- fix(core): `merge_llm_tail_into_full` 兼容 mid-loop compact — `api_messages` 被原地重建后 `n_before` 索引失效导致 LLM 输出（assistant/tool）全部丢失、session 只剩 user 消息；退化为以最后一条 user 消息之后为合并边界
- fix(turn_loop): 补缺失的 `LLMError`/`ToolExecutionError` import，修复异常路径 NameError
- refactor(core): 归一化 `agent_runtime`/`llm_exec` 重复 import，净减 105 行
- docs(readme): 定位调整为「通用 Agent 核心」+ 修正包名/安装方式/文档引用 + 营销定位重写

## 1.0.17 (2026-08-18)

- fix(cron): 调度器启动失败不再静默 — 新增模块级 `cron_startup_error`，`start_cron_scheduler()` 失败（APScheduler 缺失 / `sched.start()` 异常）时记录，`cron_status_for_ui()` 返回 `startup_error` 字段，Web UI 可直接看到调度器未运行/失败原因（此前失败只进日志，cron 无声停摆）
- fix(cron): `save_cron_job` 保留 `max_continuations` 字段（此前 UI 保存任务会丢失该配置）
- fix(cron): `cron_status_for_ui()` 回显 `max_tool_rounds` / `max_continuations`（此前 UI 编辑已有任务时轮数/续接段数静默回退默认值，如 30→12）
- chore: 同步三处版本号（pyproject / seed/__init__ / seed/core/__init__）统一为 1.0.17

## 1.0.16 (2026-08-06)

- fix(cron): `reload_cron_scheduler()` 线程安全化 — 优先在当前线程 running loop 执行；否则通过 `run_coroutine_threadsafe` 调度到 `register_main_loop()` 注册的进程主循环；两者都不可用时安全失败，**不再先 shutdown 后失败**（此前 agent 工具在无 loop 的 worker 线程调用会把运行中的调度器打成停摆）
- fix(cron): `CronTrigger.from_crontab` 的 day-of-week 数字语义修正 — APScheduler 按 Python weekday 约定解析（0=Monday），与标准 crontab（0/7=Sunday）不一致，导致 `0 9 * * 0` 在周一而非周日触发。新增 `_convert_crontab_dow` 将第 5 字段从标准 crontab 语义转换为 APScheduler 语义（数字映射 + 范围/列表/步进展开 + 文本名保留）
- fix(cron): `save_cron_job` 保留 `max_tool_rounds` 字段（此前 UI 保存任务会丢失该配置）
- test: 新增 tests/test_cron_dow_semantics.py（14 用例）+ tests/test_cron_reload_threadsafe.py（5 用例）

## 1.0.15 (2026-08-06)

- fix(core): `$WORKSPACE` 变量改为基于进程 cwd 解析（而非 agent root），与运行时工作目录保持一致

## 1.0.14 (2026-08-03)

- fix(mcp): Streamable HTTP 会话自动重连 — 服务器重启/会话失效（连接失败、404 无 MCP-Session-Id、SSE 流中断）后自动重新 initialize 并重试一次
- test: 新增 MCP Streamable HTTP 重连测试 4 例

## 1.0.13 (2026-07-24)

- fix: `delete_stored_session` 错误查询 projects 表不存在的 sessions 列→改为查询 session_meta 表
- feat: 新增 `SEED_LLM_NO_TOPP` 环境变量，支持按 provider 关闭 top_p 参数透传
- fix: `generate` / `generate_stream` 中 top_p 改为按 env var 条件发送
- docs: 新增 ARCHITECTURE.md / CHANGELOG.md / CONTRIBUTING.md 项目文档
- chore: 添加项目级 skill（pypi-release, git）到 .codeagent/

## 1.0.12 (2026-07-??)

- fix: Windows 下子进程输出 GBK 编码解码崩溃问题
- fix: merge_llm_tail_into_full 补充消息 ts 时间戳字段
- fix(cron): 传递 max_tool_rounds 配置到 LLM 循环
- refactor: registry 存储从 JSON 迁移到 SQLite（WAL 模式）

## 1.0.11 (2026-07-??)

- fix(mcp): Streamable HTTP spec compliance — Accept header, sessionId from HTTP header, version negotiation, DELETE on close
- feat: MCP Streamable HTTP 新增 Skills 支持 — MCPSkillInfo + list_skills/call_skill
- feat: 添加 MCPStreamableHttpSession 实现 Streamable HTTP 传输

## 1.0.10 (2026-07-??)

- feat: 本地 LLM 代理透传 + CHAT_USER_ROUNDS 硬上限
- feat(context): 上下文使用量只取 API prompt_tokens，不再本地估算
- clean: 移除 agent_runtime.py 中已废弃的 75 行死代码
- fix: 空 SEED_LLM_CONTEXT_SIZE 导致 int('') ValueError

## 1.0.9 (2026-06-??)

- fix(env): 注册 seed-tools SEED_* tuples 到 env_access
- fix: provider/ 前缀模型名无法匹配已知 context window
- fix: tool_calls JSON token counting 在 content 非空时被跳过
- feat: 分块渐进压缩 — run_llm_tool_loop 拆成多段，每段后压缩

## 1.0.8 (2026-06-??)

- refactor: rename config/seed.env → config/env
- refactor: seed.models.default.txt → seed.default_model
- refactor: token_counter 导入改为 seed-model-providers

## 1.0.7 (2026-06-??)

- feat: team capability Phase 1 — AgentRegistry, call_agent/dispatch/parallel 工具
- feat: prompt_enrichment: 路径表注入 $AGENT_HOME/$WORKSPACE 等变量
- feat: skill 发现与注入 — 按 user intent 动态加载 skills
- refactor: 构建 pipeline 工作流 — fix-and-commit / new-feature / audit-project

## 1.0.6 (2026-06-??)

- refactor: 移除 plan-driven TopK scheduling，改用 keep compact + audit + full tools
- fix: MCP SSE/Streamable HTTP 双协议兼容
- feat: 会话压缩逻辑重构，ContextVar 线程安全修复

## 1.0.5 (2026-05-??)

- feat: 浏览器集成层（browser_ensure_running/connect/navigate/screenshot）
- feat: 定时任务集成层（cron_sched）
- feat: Webhook 集成层（webhook_auth, webhook_dedup）
- feat: 指令发布与版本管理（instruction_release）

## 1.0.4 (2026-05-??)

- feat: 初始公开发布 — 核心 LLM 执行循环、工具运行时、会话管理、记忆系统
- feat: CLI 入口（seed info / seed check）
- feat: 环境配置层（env_access, config_plane）
- feat: SQLite 持久化（会话/记忆/项目注册表）
- docs: README, PACKAGE_LAYOUT, INTEGRATION, ENV_REFERENCE
