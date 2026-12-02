# 公益普法讲座首屏编排接口与数据

以文本相关度、发布时间和报名紧迫度为基础，按讲师限制首屏重复并为新场次保留机会。

## 请求与回复

`POST /api/talks/frontpage` 传入 `query`、整数 Unix 秒 `at`、可选 `request_id`、`limit`、`revision`、`previous` 和 `options`。`neighborhood` 选择查询区，示例用 `river`。`options.attendance_need` 可加边界条件。`audience_track_filter` 只能选择发布配置登记的来源。完整可运行请求在 `sample_data/request.json`。

输出结果包含判定时刻、发布版、当前生效版、状态、候选脱落原因与结果凭据。每个 `opening_session` 都指向明确的行版本。业务测量字段可随记录携带 `expected_turnout`、`booking_lead_minutes`、`translation_capacity`、`seating_delay_minutes`。额外计算值 `available_supported_seats` 的单位是 `seats`，并注明规则版本和参与计算的观察批次。

搜索尽量使用发布版与请求时刻确定的输入。相同请求标识携带不同内容或跨当前版本重放时返回 409。分页游标随目录版本失效。问答引用以 Unicode 字符位置切取原文。

## 批量分场交接

`POST /api/talks/seat-assignments` 接收一批居民的报名交接，字段为 `request_id`、整数 Unix 秒 `at` 与 `residents`。每个居民给出 `resident_id`、可选 `preferred_session`、`available_sessions` 与 `excluded_topics`。批次上限 500 人，单人可到场场次上限 50。

名额以场次报名剩余容量（`seats - enrolled - held`）为限，超容行返回 `inconsistent-seat-count`，不做静默截断。未分到席位的居民进入按稳定标识排序的候补队列并带 `waitlist_position`。议题排除词与场次议题词统一做 NFKC 加小写归一，别名命中同样生效；命中且无其他可选时回执原因是 `excluded-topic`。可到场判定使用左闭右开的报名/生效时窗，其他脱落原因还包括 `unknown-session`、`session-not-open`、`outside-available-window`、`no-remaining-capacity`。

调剂由系统按 `preferred-first-most-constrained` 策略裁决：先满足首选并最大化保住首选的人数，竞争同一席位时可选项最少、剩余容量最小、标识最稳定的居民优先；随后再回填备选。首选停报、只剩一场备选的居民不会挤掉他人的首选，必要时进入候补。回执携带 `policy`、`rules_revision`、发布版 `release`/`live_release`、逐条 `assignments`、`seats_by_session`、`waitlist`、`rejected`、`counts` 与密封 `receipt`。同一 `request_id` 同内容同发布头重放返回原单；内容变化或发布头前进后重用标识返回 409。

## 发布与查询状态

持久化采用SQLite WAL 增量链和逐记录倒排变更。`base` 控制预期版本，`operation_id` 使写入可重试。`upsert` 写入完整行，`remove` 从目录中撤下，`ban` 是不可由回滚恢复的撤销。`settings` 是合并进版本配置的完整顶层字段集合。普通有效窗口统一使用左闭右开区间。`POST /api/rollbacks` 需要 `base`、`to` 与 `operation_id`，回滚生成新版本。

`GET /healthz` 返回就绪状态和版本。`GET /routes` 返回已启用接口。读取请求须用 `application/json`，变更通过环境变量配置的操作员凭据授权。成功为 200，校验错误包含 `error` 与 `message`，过期游标和状态冲突为 409。
