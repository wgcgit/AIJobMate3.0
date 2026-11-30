# V3.1 测试基线与缺口清单

日期：2026-11-30
状态：基线快照（**生成于 {{GENERATED_AT}}**）
规范来源：`docs/V3.1-实施计划.md` §4（必须遵守的规则）、`V3.1 PRD` §验收
代码位置：`AIJobMate3.0/backend/tests/`、`AIJobMate3.0/frontend/tests/`、`AIJobMate3.0/frontend/e2e/`

---

## 0. 这份文档是干什么的

三块：

1. **全量用例清单**（第 4 节）—— **生成，不手抄** ✓
2. **硬约束 → 用例 的覆盖映射**（第 2 节）—— **哪条规则由哪个用例守着**
3. **缺口清单**（第 3 节）—— **哪条规则没有人守** ⚠️

> **第 3 节是给 V3.2 / V3.3 用的** ✓ ✓
> → **基线上的洞得先写下来** ✓ ✓ → 否则下一批开发**踩进同一个坑** ✓ ✗。

### 0.1 怎么重新生成

```bash
cd AIJobMate3.0
python tools/gen_inventory.py       # 只出清单
python tools/assemble_baseline.py   # 装配整份文档
```

⚠️ **第 4 节的表格是生成的** ✓ ✓ —— **手抄三百多行必然抄漏** ✓ ✗
→ 抄漏的那几条**就当它不存在** ✓ ✗ → **清单骗人** ✓ ✗

⚠️ **第 2、3 节是人写的** ✓ ✓ —— 那是**判断** ✓ ✗ → 生成器生成不了 ✓ ✗

---

## 1. 基线数字

| | 条数 | 碰不碰数据库 | 能不能进 CI |
|---|---|---|---|
| 后端 pytest | **{{BE_COUNT}}** | ❌ 不碰（假 LLM + 假词表索引） | ✅ 能 |
| 前端 vitest | **{{FE_COUNT}}** | ❌ 不碰 | ✅ 能 |
| **合计** | **{{TOTAL_COUNT}}** | | |
| e2e 快档（Playwright） | 10（8 通过 / 2 fixme） | ✅ **要**（真后端 + 真 MySQL） | ✅ 能（自起桩模型） |
| e2e @live | 2 | ✅ 要 | ❌ **不进**（要真 key） |

⚠️ **数字会动** ✓ ✓ —— `judging` / `anchors` 那条线正在加测试 ✓ ✓
→ **这份文档是快照** ✓ ✓ → 想看最新的**重新跑生成脚本** ✓ ✓。

---

## 2. 硬约束 → 用例 的覆盖映射

18 条硬约束（`docs/V3.1-实施计划.md` §4）逐条落到**实际存在的断言**上。

**图例** ✓ ✓：
- ✅ **有断言守着** ✓ —— 改代码会红 ✓ ✓
- ⚠️ **部分覆盖** ✓ —— 机制有 ✓ ✗ → 具体的数/边界**没钉** ✓ ✗
- ❌ **没人守** ✓ —— 改坏了**不会红** ✓ ✗

| # | 硬约束 | 状态 | 守着它的用例 |
|---|---|---|---|
| 1 | E 系数 clamp 到 [0.85, 1.15] | ✅ | `test_scoring.py::TestWeightDecorrelation::test_e_is_clamped`、`test_e_boundary_values_are_reachable` |
| 2 | 逐层保序断言（落库前） | ✅ | `test_scoring.py::TestWeightDecorrelation::test_assert_level_order_raises_on_violation`、`test_level_order_always_holds`；`test_prd_acceptance.py::TestPrdCase11LevelOrdering::test_level_beats_wording` |
| 3 | must 地板用 `k = 1.5M/O`（一次精确求解） | ✅ | `test_scoring.py::TestMustFloor::test_coefficient_solves_equation_exactly`、`test_old_fixed_coefficient_0_75_would_fail`、`test_apply_floor_raises_must_ratio_to_exactly_floor`、`test_floor_preserves_must_items`、`test_floor_anomaly_flag_when_k_below_quarter`、`test_floor_not_triggered_when_already_above`、`test_floor_noop_on_boundary_conditions` |
| 4 | 用户系数后**重新施加**地板 | ✅ | `test_scoring.py::TestUserCoefficients::test_floor_reapplied_after_user_adjustment`；`test_prd_acceptance.py::TestPrdCase7And8WeightAdjust::test_13_must_floor_reapplied_after_adjustment` |
| 5 | α 恒为 0（锚定集未达标） | ✅ | `test_prd_acceptance.py::TestPrdCase14AlphaStaysZero::test_alpha_is_zero_by_default` |
| 6 | 权重按 jd_hash **全局共享**（不按用户隔离） | ✅ | `test_prd_acceptance.py::TestPrdCase12WeightProfileReuse::test_same_requirement_set_reuses_stored_weights`、`test_changed_requirement_set_recomputes`；`test_prd_acceptance.py::TestPrdCase12WeightReuse::test_same_jd_gives_same_weights`；`TestPrdCase14AlphaStaysZero::test_weights_independent_of_sibling_jd_count`；`test_prd_acceptance.py::TestRequirementSetHashCoversWeightInputs::*`（4 条） |
| 7 | state ↔ score 一一对应（落库校验器强制） | ✅ | `test_scoring.py::TestStateScoreValidator::*`（3 条）；`test_pipeline.py::TestJudgements::test_state_score_correspondence_valid`；`test_judging.py::TestFiveAnchorTable::test_state_score_correspondence_is_valid` |
| 8 | s=1 计入 J 但贡献 0 | ✅ | `test_scoring.py::TestAggregate::test_score_one_contributes_zero_but_counts_in_denominator`、`test_unmentioned_gate_counts_in_denominator_not_numerator` |
| 9 | 门槛三态（只有「不通过」触发不可投） | ✅ | `test_judging.py::TestGateThreeStates::*`（8 条）；`test_scoring.py::TestGateThreeStates::*`（4 条）；`test_prd_acceptance.py::TestPrdCase1GateThreeStates::*`（4 条）；`test_pipeline.py::TestAggregation::test_gate_conclusion_is_one_of_three`、`test_only_failed_gate_blocks`；`test_report_response.py::TestGateConclusion::*`（4 条） |
| 10 | 覆盖度 < 0.60 不出分（只给矩阵） | ✅ | `test_prd_acceptance.py::TestPrdCase3LowCoverage::test_no_score_when_coverage_too_low`；`test_report_response.py::TestCoverageInsufficient::*`（2 条）；`test_scoring.py::TestAggregate::test_coverage_below_floor_gives_no_score`；`test_pipeline.py::TestAggregation::test_score_present_when_coverage_sufficient` |
| 11 | 引用不在原文 → 降级或不渲染 | ✅ | `test_prd_acceptance.py::TestPrdCase6InvalidCitation::test_evidence_not_in_resume_is_dropped` |
| 12 | **无定位不展示**（`source_span` 缺失的项不渲染） | ✅ | `test_report_response.py::TestLocationlessItemsAreNotRendered::*`（4 条）—— **本批补上** ✓ |
| 13 | 禁止「你不具备」 | ✅ | `test_judging.py::TestCopy::test_unproven_copy_is_neutral`（断言禁用词**一个都不出现** ✓） |
| 14 | 判定逐项独立，不合并 | ⚠️ | `test_pipeline.py::TestJudgements::test_judgement_per_requirement`（每条要求一个判定 ✓）→ 但「降级时**也不得**合并调用」**没钉** —— 见 §3.2 |
| 15 | 调用上限 60，软告警 45 | ✅ | `test_llm_meter.py::TestCallMeter::*`（5 条，**机制** ✓）；`test_pipeline.py::TestCostGuardrails::test_over_budget_marks_degraded`；**`test_hard_constraints.py::TestPrdNumbersArePinned::*`（5 条）+ `TestMeterIsWiredToThoseNumbers`（1 条）** —— **本批补上** ✓ |
| 16 | 反馈不触发重算 | ✅ | `test_prd_acceptance.py::TestPrdCase9And10RerunAndFeedback::test_feedback_does_not_change_score` |
| 17 | 24h 内二次评分拦截 | ✅ | `test_prd_acceptance.py::TestPrdCase9And10RerunAndFeedback::test_rerun_window_is_24h` |
| 18 | 两套分数不并列展示 | ⚠️ | **没有实现对象** —— 代码里**根本没有 V2.0 的旧分数** ✓ → 规则**空转** ✓ → 不是缺口，是**「这条规则已经不需要了」** ✓ |

### 2.1 PRD §验收 14 条用例的展开

`docs/V3.1-测试用例.md` 已经把 PRD §验收 14 条展开成 **29 条断言** ✓ ✓
（`backend/tests/test_prd_acceptance.py`）—— 那份是**逐条可追责**的表 ✓ ✓
→ 本文档**不重复**它 ✓ ✓ → 本文档补的是**它没覆盖的那一层** ✓ ✓：
**全量清单 + 硬约束映射 + 缺口** ✓ ✓。

---

## 3. 缺口清单 ⚠️

**原本三条** —— 两条真缺口、一条规则空转 ✓ ✓
→ **本批（2026-11-30 晚）补掉了两条真缺口** ✓ ✓ → **现在只剩一条半** ✓ ✓

| 缺口 | 状态 |
|---|---|
| §3.1 硬约束 12：无定位不展示 | ✅ **已补** —— 2026-11-30 |
| §3.2 硬约束 14：降级时不得合并调用 | ⚠️ **半条** —— 等「逐项判定独立调模型」那条线落地 |
| §3.3 硬约束 15：60 / 45 没被钉 | ✅ **已补** —— 2026-11-30 |
| §3.4 硬约束 18：两套分数不并列 | ⚠️ **规则空转** —— 不是缺口 |

### 3.1 硬约束 12：无定位不展示 —— ✅ **已补**（2026-11-30）

**规则** ✓ —— 「`source_span` 缺失的项不渲染」（PRD N2）✓

**原来的现状** ✓ —— `source_span` 全链路**只被搬运** ✓ ✓：
- `app/services/structuring.py:320/386` —— 结构化时**填上** ✓
- `app/services/persistence.py:189`、`app/api/v1/analysis.py:483` —— **原样传给前端** ✓ ✓
- `frontend/src/views/analysis/Report.vue:150` —— **无条件渲染** `ev.raw_quote` ✓ ✗

→ **没有任何一层按 `source_span` 过滤** ✓ ✗
→ 也**没有任何用例**断言「缺定位的不渲染」 ✓ ✗
→ **改坏了不会红** ✓ ✗

**怎么补的** ✓ —— 走的是**建议 A** ✓ ✓（**护栏在服务端** ✓ ✓ → 所有消费者都受益 ✓ ✓）：

- `app/api/v1/analysis.py::build_report_response` —— **要求项没有 `source_span` 就不进 `judgement_items`** ✓ ✓
- ⚠️ **门槛项例外** ✓ ✓ —— 门槛结论由 `gate_items` 算出 ✓ ✓
  → **过滤门槛会把「不可投」翻成「可投」** ✓ ✗ → **那比漏展示更糟** ✓ ✓
  → 而且**连门槛也不展示** → 用户看到「不可投」却**看不到是哪一条** ✓ ✗
  → 所以**门槛必须展示** ✓ ✓ → 这条**写进了用例** ✓ ✓

**守着它的用例** ✓ ✓ —— `backend/tests/test_report_response.py::TestLocationlessItemsAreNotRendered`（4 条 ✓）：
- `test_requirement_without_source_span_is_not_rendered` ✓
- `test_requirement_with_source_span_is_rendered` ✓
- `test_locationless_requirement_does_not_become_highlight` ✓
- `test_gate_item_is_still_shown_even_without_source_span` ✓ ← **守住那个例外** ✓ ✓

**注意** ✓ —— `coverage` **不受**这个过滤影响 ✓ ✓（覆盖度算的是**分母** ✓ ✓
→ 少展示一项**不等于**证据变多 ✓ ✓ → **分数不会被这个护栏抬高** ✓ ✓）。

### 3.2 硬约束 14：降级时不得合并调用 —— **半条** ⚠️

**规则** ✓ —— 「判定逐项独立，不合并。**降级时也不得合并调用**」（PRD §性能与成本）✓

**现状** ✓ —— V3.1 现在的判定是**纯本地计算** ✓ ✓（不调模型 ✓ ✓）
→ 「逐项独立」是**构造上就成立**的 ✓ ✓ → `test_judgement_per_requirement` 守着 ✓ ✓
→ 但「**降级时**不得合并调用」**现在没有对象** ✓ ✗（降级的是结构化与证据抽取 ✓ ✓ → 那是**按文档**调 ✓ ✗）

→ **逐项判定独立调模型那条线落地之后** ✓ ✓ → 这条规则**才真正有牙齿** ✓ ✓
→ 那时候**必须**补一条断言：**降级路径下每条要求仍是一次独立调用** ✓ ✓
→ 否则**合并成一次**（省 90% 的钱 ✓ ✓）→ **没人拦** ✓ ✗。

### 3.3 硬约束 15：60 / 45 这两个数没被钉 —— ✅ **已补**（2026-11-30）

**规则** ✓ —— 「调用上限 **60**，软告警 **45**」（PRD §性能与成本）✓
→ 配置里是 `LLM_CALL_BUDGET=60`、`LLM_CALL_WARN=45` ✓ ✓（`app/core/config.py`）✓

**原来的现状** ✓ —— `test_llm_meter.py` 测的是**计量器机制** ✓ ✓（数得对、脏数据不崩 ✓ ✓）
→ `test_over_budget_marks_degraded` 测的是**超预算会降级** ✓ ✓
→ 但**没有一条断言写着「60 就是 60」「45 就是 45」** ✓ ✗
→ 有人把 `LLM_CALL_BUDGET` 改成 600 ✓ ✗ → **用例全绿** ✓ ✗ → **预算悄悄翻了十倍** ✓ ✗

**怎么补的** ✓ —— 新增 `backend/tests/test_hard_constraints.py` ✓ ✓：
- `TestPrdNumbersArePinned`（5 条 ✓）—— **直接读配置** ✓ ✓
  → `LLM_CALL_BUDGET == 60` ✓ / `LLM_CALL_WARN == 45` ✓ / `COVERAGE_FLOOR == 0.60` ✓
  → `MUST_WEIGHT_FLOOR == 0.40` ✓ / `REQUIRED_SIGNALS_HIT == 2` ✓
  → 每条红的时候**指着 PRD 那一行** ✓ ✓ → 改的人**看得见规格** ✓ ✓
- `TestMeterIsWiredToThoseNumbers`（1 条 ✓）—— **测接线** ✓ ✓
  → 断言 `LLMClient().meter.budget == settings.LLM_CALL_BUDGET` ✓ ✓
  → 挡住「配置改了但**代码里写死**」 ✓ ✗ → **配置看着对、实际没用** ✓ ✗

⚠️ **这类测试天生是绿的** ✓ ✓ —— 它**不测行为**、只**锁数值** ✓ ✓
→ 所以它**不是** TDD 意义上的先红后绿 ✓ ✗
→ 它的价值在**将来**：改了数值 → **当场红** ✓ ✓。

### 3.4 硬约束 18：两套分数不并列 —— **规则空转** ⚠️

代码里**根本没有 V2.0 的旧分数** ✓ ✓（`grep v2_score|legacy|旧口径` 全空 ✓ ✓）
→ 规则**空转** ✓ ✓ → **不是缺口** ✓ ✓
→ 但**留着一条永远为真的约束** ✓ ✗ → 让人以为**有东西要守** ✓ ✗
→ 建议：**把它标成「已失效」** ✓ ✓，或者在 V3.2 里**删掉** ✓ ✓。

---

## 4. 全量用例清单（**生成** ✓）

⚠️ **下面这张表是生成的** ✓ ✓ —— **不要手改** ✓ ✓
→ 改了下次跑 `python tools/assemble_baseline.py` ✓ ✓。

{{INVENTORY}}

---

## 5. e2e 覆盖了什么（单测覆盖不到的那一层）

| 场景 | 用例 | 单测为什么测不到 |
|---|---|---|
| 未登录访问受保护页 → 跳登录 | `pages.spec.ts` | 没有路由守卫的环境 ✓ |
| 8 个页面能打开、文案在、**控制台零报错** | `pages.spec.ts` | jsdom 里没有真渲染 ✓ |
| 词表治理页要 admin（**URL 得还在原地**） | `pages.spec.ts` | 单测没有角色 ✓ |
| 报告页四块结构都在 | `pages.spec.ts` | — |
| **提交 → 进度 → 报告**（主链路） | `flow.spec.ts` ✅ **已修** | 路由和接口分别都对 ✓ → **只有串起来才炸** ✓ |
| 门槛「未提及」不许写成「不可投」 | `flow.spec.ts` | — |
| 真模型跑完整评分 | `live.spec.ts`（`@live`） | 假 LLM **一次都测不出来** ✓ |
| **结构化没有静默降级** | `live.spec.ts`（`@live`） | 同上 ✓ |
| **候选词「通过」→ 合并进标准标签的同义词** | `vocab.spec.ts` ✅ | 「合并」是**改标准词表**的活 ✓ ✗ → **单测碰不到浏览器那一层** ✓ ✗ |
| **候选词「驳回」→ 状态变了但**词条还在**（可追溯）** | `vocab.spec.ts` ✅ | 「驳回不删」是**产品决定** ✓ ✓ → 得在**真页面**上看 ✓ ✓ |

⚠️ **e2e 一开始抓不到那个 bug** ✓ ✗ —— **干净库上两个表 id 恰好一样** ✓ ✗
→ `backend/exp/seed_e2e.py::ensure_id_drift` **故意让两个 id 空间错开** ✓ ✓
→ 否则 **CI 一直在跑一个测不出它的 e2e** ✓ ✗（而且**看起来是绿的** ✓ ✗）

✅ **主链路那条不再是 `fixme`** ✓ ✓ —— 2026-11-30 修掉了那个**真 bug** ✓ ✓
（提交返回的 `job_id` 与报告页查的 `job_snapshot_id` **不是同一个 id 空间** ✓ ✗
→ **提交时就建 JD 快照、返回快照 id、`persist_analysis` 复用它** ✓ ✓ → **不动表结构** ✓ ✓）
→ 详见 `docs/superpowers/specs/2026-11-30-e2e-suite-design.md` §7 ✓ ✓
→ 回归测试在 `backend/tests/test_analysis_id_space.py`（4 条 ✓ ✓，SQLite 内存库 ✓ ✓）。

✅ **词表治理的写操作已覆盖** ✓ ✓ —— 2026-11-30（`vocab.spec.ts` ✓ ✓，2 条 ✓ ✓）
→ 「通过」**真的把同义词加进了标准标签** ✓ ✓（不是只看候选消失 ✓ ✗）
→ 「驳回」**状态变了但词条还在** ✓ ✓（守着「驳回是标记不是删除」那条产品决定 ✓ ✓）

⚠️ **写操作要隔离** ✓ ✓ —— 「通过」改的是**标准词表** ✓ ✗ → **不可回滚** ✓ ✗
→ 所以 e2e **有自己的库** `AIJM_V31_E2E` ✓ ✓
→ `backend/exp/prepare_e2e_db.py` **每次删库重建** ✓ ✓（约 6 秒 ✓ ✓）
→ **开发库一个字都不动** ✓ ✓（实测验证过 ✓ ✓）
→ **CI 本来就是全新库** ✓ ✓ → CI 里**直接就能跑** ✓ ✓。

⚠️ **写这一层的时候撞见一个真 UI bug** ✓ ✓ —— `Tags.vue` 的**搜索框从来没渲染过** ✓ ✗
→ naive-ui 的 `#header-extra` **只在有 `#header` 时**才渲染 ✓ ✓
→ 而那个卡片**只写了 `#header-extra`** ✓ ✗ → **岗位族筛选、搜索标签名、查询按钮全是死的** ✓ ✗
→ **从上线起就是这样** ✓ ✗（`bd01a12` 那个提交起 ✓ ✓）→ 已修 ✓ ✓。
