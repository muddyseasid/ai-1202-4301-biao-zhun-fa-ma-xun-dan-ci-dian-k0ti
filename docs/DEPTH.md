# 标准砝码询单词典业务模块与运行约束

领域 AI/ML · 搜索与推荐

## 功能模块

| 序号 | 模块 | 职责 | 实现 | 测试 |
|---|---|---|---|---|
| M1 | 来源登记 | 按来源编号和修订号记录提交，隔离格式异常及同版冲突。 | `src/massmatch/certificate_feed/service.py`、`src/massmatch/certificate_feed/manifest.py` | `tests/test_intake.py` |
| M2 | 在线发布 | 事务提交当前索引、词典与授权指纹。撤回与收紧授权跨回滚保留。 | `src/massmatch/mass_editions/service.py`、`src/massmatch/mass_editions/reconcile.py` | `tests/test_edition.py` |
| M3 | 查询理解 | 按生效窗口解读词典，以原文字符区间提供改写证据。 | `src/massmatch/weight_lexicon/service.py`、`src/massmatch/weight_lexicon/rewrite.py` | `tests/test_query.py` |
| M4 | 多路检索 | 先检验可见范围，再融合文本倒排与第二条检索路径；文本无证据时按量值与等级补召回。 | `src/massmatch/bench_lookup/service.py`、`src/massmatch/bench_lookup/postings.py` | `tests/test_recall.py` |
| M5 | 业务裁决 | 把候选裁决为可接受或排除，记录业务依据和必要的数值；核验预算用尽即截断未核验候选。 | `src/massmatch/tolerance_gate/service.py`、`src/massmatch/tolerance_gate/gate_rules.py` | `tests/test_policy.py` |
| M6 | 线上事件 | 把停用、授权、观测和预约事件绑定在对象修订与生效时刻上。 | `src/massmatch/certificate_events/service.py`、`src/massmatch/certificate_events/fold.py` | `tests/test_events.py` |
| M7 | 响应记录 | 记载查询序号与裁决，产生可对账的结果及操作证据。 | `src/massmatch/replacement_slip/service.py`、`src/massmatch/replacement_slip/present.py` | `tests/test_receipt.py` |

## 运行约束与回归验证

| 编号 | 边界情形 | 处理 | 实现 | 测试 |
|---|---|---|---|---|
| TRAP-14 | 来源键和修订号一致但内容冲突 | 这组记录隔离并保留行号 | `src/massmatch/certificate_feed/manifest.py` | `tests/test_intake.py::TestIntake::test_conflicting_source_revision` |
| TRAP-23 | 服务到期时刻重复计算 | 按半开区间剔除已过期记录 | `src/massmatch/bench_lookup/contracts.py` | `tests/test_recall.py::TestRecall::test_expiry_is_half_open` |
| TRAP-26 | 两次发布争用在线版号 | 比较当前版号后拒绝过期提交 | `src/massmatch/mass_editions/service.py` | `tests/test_edition.py::TestEdition::test_stale_release_rejected` |
| TRAP-35 | 当前用户整批候选均被屏蔽 | 安全返回空结果和有效计数 | `src/massmatch/bench_lookup/service.py` | `tests/test_recall.py::TestRecall::test_all_masked_returns_empty` |
| TRAP-42 | 较新的观测值提前进入历史请求 | 仍以请求时间过滤特征事件 | `src/massmatch/certificate_events/fold.py` | `tests/test_events.py::TestLiveSignals::test_future_reading_cannot_reach_earlier_lookup` |
| TRAP-43 | 没有正向检索证据 | 返回证据不足，覆盖率为零 | `src/massmatch/replacement_slip/present.py` | `tests/test_receipt.py::TestReceipt::test_empty_result_has_zero_coverage_and_a_named_outcome` |
| TRAP-45 | 兼容字符改变归一化长度 | 改写位置可回到原文字符区间 | `src/massmatch/weight_lexicon/contracts.py` | `tests/test_query.py::TestQuery::test_original_offsets_survive_unicode_expansion` |
| TRAP-50 | 两条召回路径分数级差过大 | 采用秩融合，缩放后排序一致 | `src/massmatch/bench_lookup/postings.py` | `tests/test_recall.py::TestRecall::test_rank_fusion_is_invariant_under_channel_scaling` |
| TRAP-53 | 同批次其余请求有不同长度 | 按请求独立构造和裁决候选 | `src/massmatch/replacement_slip/service.py` | `tests/test_receipt.py::TestReceipt::test_mixed_batch_matches_single_request` |
| TRAP-54 | 词典更新时旧检索条目被复用 | 联动更新各阶段版本与输入指纹 | `src/massmatch/mass_editions/service.py` | `tests/test_receipt.py::TestReceipt::test_revision_invalidates_every_stage_and_returns_from_new_process` |
| TRAP-55 | 热门词把超差件顶到召回前列，深查又拖慢询单 | 各通道共用本单核验预算，用尽即截断，已核验砝码照常交付 | `src/massmatch/tolerance_gate/service.py` | `tests/test_policy.py::TestDecision::test_shared_budget_truncates_unchecked_candidates` |
| TRAP-56 | 文本候选凑不齐或全被拒 | 量值与等级匹配的可见件经 domain 路径补召回，仍过业务裁决 | `src/massmatch/bench_lookup/postings.py` | `tests/test_recall.py::TestRecall::test_domain_backfill_recovers_visible_mass_match_without_text_hit` |
| TRAP-57 | 目录改版或砝码停用后补召回沿用旧判定 | 补召回绑定版号与可见范围，随发布和实时事件重新裁决 | `src/massmatch/bench_lookup/service.py` | `tests/test_recall.py::TestRecall::test_backfill_follows_the_published_catalog_revision` |

变动的完整示例在 `sample_data/certificate-feed.json`。依次执行登记、发布、正常查询、线上事件、退化查询、增量发布及回滚，由 `demo` 在独立台账重放。
