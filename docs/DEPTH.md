# 公益普法讲座首屏编排业务模块和回归

- 领域为 AI/ML - 搜索与推荐。
- 社区课程排班员由公益讲座开放场次生成按讲师分散且保留新场次的首屏席位。
- 状态路径为 报名日历 → 可用场次 → 更新衰减 → 讲师配额及新人保留 → 首屏。

## 功能模块

| 模块 | 工作内容 | 入口 | 核心文件 | 测试 |
| --- | --- | --- | --- | --- |
| M1 讲座变更簿 | 讲座变更簿 | `/api/talks/frontpage` | `src/civic_talks/talk_revisions/contracts.py` `src/civic_talks/talk_revisions/index_storage.py` `src/civic_talks/talk_revisions/service.py` | `tests/test_talk_revisions.py` |
| M2 议题偏好 | 议题偏好 | `/api/talks/frontpage` | `src/civic_talks/topic_filters/contracts.py` `src/civic_talks/topic_filters/formulation.py` `src/civic_talks/topic_filters/service.py` | `tests/test_topic_filters.py` |
| M3 讲座通告召回 | 讲座通告召回 | `/api/talks/frontpage` | `src/civic_talks/bulletin_terms/contracts.py` `src/civic_talks/bulletin_terms/matching.py` `src/civic_talks/bulletin_terms/service.py` | `tests/test_bulletin_terms.py` |
| M4 报名时窗 | 报名时窗 | `/api/talks/frontpage` | `src/civic_talks/seat_windows/contracts.py` `src/civic_talks/seat_windows/conditions.py` `src/civic_talks/seat_windows/service.py` | `tests/test_seat_windows.py` |
| M5 新场次时效 | 新场次时效 | `/api/talks/frontpage` | `src/civic_talks/lecture_recency/contracts.py` `src/civic_talks/lecture_recency/observations.py` `src/civic_talks/lecture_recency/service.py` | `tests/test_lecture_recency.py` |
| M6 讲师打散 | 讲师打散 | `/api/talks/frontpage` | `src/civic_talks/speaker_rotation/contracts.py` `src/civic_talks/speaker_rotation/selection.py` `src/civic_talks/speaker_rotation/service.py` | `tests/test_speaker_rotation.py` |
| M7 首屏席位回执 | 首屏席位回执 | `/api/talks/frontpage` | `src/civic_talks/opening_slate/contracts.py` `src/civic_talks/opening_slate/receipt.py` `src/civic_talks/opening_slate/service.py` | `tests/test_opening_slate.py` |
| M8 批量分场交接 | 居民分场、候补与回执 | `/api/talks/seat-assignments` | `src/civic_talks/seat_assignments/contracts.py` `src/civic_talks/seat_assignments/eligibility.py` `src/civic_talks/seat_assignments/allocation.py` `src/civic_talks/seat_assignments/service.py` | `tests/test_seat_assignments.py` `tests/test_seat_assignment_workflow.py` |

## 边界条件与证据

| 类型 | 触发 | 影响 | 处理 | 处理位置 | 测试 |
| --- | --- | --- | --- | --- | --- |
| TRAP-54 | 发布版本与倒排错配 | 变更后历史版误用新倒排 | 按历史版本读取索引并验证回滚 | `src/civic_talks/talk_revisions/index_storage.py` | `tests/test_talk_revisions.py::TestReleaseLedger::test_release_restores_previous_postings` |
| TRAP-45 | Unicode 展开偏移 | 用归一化字符位置切原文 | 保留原始字符区间 | `src/civic_talks/topic_filters/formulation.py` | `tests/test_topic_filters.py::TestQueryIntake::test_offsets_point_back_to_original_input` |
| TRAP-53 | 批次内输入顺序变化 | 同一个检索被同批其他记录影响 | 按独立查询评分并确定性打破并列 | `src/civic_talks/bulletin_terms/matching.py` | `tests/test_bulletin_terms.py::TestRetrieval::test_permuting_visible_records_keeps_same_order` |
| TRAP-44 | 异常行污染候选 | 无效时钟越过资格筛选 | 逐条掩码和记录原因 | `src/civic_talks/seat_windows/conditions.py` | `tests/test_seat_windows.py::TestEligibility::test_malformed_dates_are_masked_independently` |
| TRAP-42 | 观察数据发生在请求以后 | 未来记录抬高线上值 | 观测和接收时间同时对齐 | `src/civic_talks/lecture_recency/observations.py` | `tests/test_lecture_recency.py::TestOperationalSignals::test_invalid_source_clock_is_excluded` |
| TRAP-32 | 无效排序数值 | NaN 破坏顺序和 JSON | 在排序前拦截非有限值 | `src/civic_talks/speaker_rotation/selection.py` | `tests/test_speaker_rotation.py::TestLiveSelection::test_irrelevant_numeric_outlier_does_not_propagate` |
| TRAP-19 | 异常发布中的业务前置条件 | 按正常流程继续下发项目 | 输出领域兜底或对应经核验的备用估算 | `src/civic_talks/opening_slate/receipt.py` | `tests/test_opening_slate.py::TestIssuedResult::test_malformed_input_yields_an_auditable_fallback` |
| TRAP-55 | 别名命中议题排除 | 居民排除的议题换了别名仍被分入 | 议题词与排除词统一 NFKC+casefold 归一后再求交 | `src/civic_talks/seat_assignments/eligibility.py` | `tests/test_seat_assignments.py::TestTopicExclusions::test_excluded_topic_blocks_even_under_alias` |
| TRAP-56 | 匀位与保首选冲突 | 备选居民挤掉他人首选 | 首选优先、最受限者优先的确定性调剂策略 | `src/civic_talks/seat_assignments/allocation.py` | `tests/test_seat_assignments.py::TestTradeoffPolicy::test_backup_only_resident_does_not_displace_first_choices` |
| TRAP-57 | 分场单重放不一致 | 目录更正或行序变化改变原单 | 决策按 request_id 冻结到发布头，重放返回原回执 | `src/civic_talks/talk_revisions/service.py` | `tests/test_seat_assignment_workflow.py::TestAssignmentDesk::test_retry_same_batch_after_catalog_correction_keeps_original_sheet` |
