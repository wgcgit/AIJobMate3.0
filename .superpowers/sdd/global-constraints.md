# 全局硬约束 —— V3.1

> **这份清单是「不能改的规矩」的总账** ✓ ✓
> → 每条后面标着**谁守着它** ✓ ✓
> → **没有用例守着的**列在最后一节 ✓ ✓ —— **那是洞** ✓ ✗
>
> 规则来源：`V3.1 PRD：JD 与简历匹配度评分.md`、`docs/V3.1-六条修补方案.md`、`docs/V3.1-实施计划.md` §4
> 逐条覆盖映射见：`docs/superpowers/specs/2026-11-30-v3.1-测试基线与缺口.md` §2

---

## 一、判定与分数（PRD §三态判定、§权重）

| # | 约束 | 守着它的用例 |
|---|---|---|
| 1 | **E 系数 clamp 到 [0.85, 1.15]** —— 保证层级序恒成立，nice 不得反超 core | `test_scoring.py::TestWeightDecorrelation::test_e_is_clamped`、`test_e_boundary_values_are_reachable` |
| 2 | **逐层保序断言** —— 落库前断言，不成立则该项降级 + 记异常 | `test_scoring.py::TestWeightDecorrelation::test_assert_level_order_raises_on_violation`、`test_level_order_always_holds`；`test_prd_acceptance.py::TestPrdCase11LevelOrdering::test_level_beats_wording` |
| 3 | **must 地板用 `k = 1.5M/O`** —— 一次精确求解，不用固定系数 | `test_scoring.py::TestMustFloor::*`（7 条） |
| 4 | **用户系数后重新施加地板** —— 上调非 must 会压低 must 占比 | `test_scoring.py::TestUserCoefficients::test_floor_reapplied_after_user_adjustment`；`test_prd_acceptance.py::TestPrdCase7And8WeightAdjust::test_13_must_floor_reapplied_after_adjustment` |
| 5 | **α 恒为 0**（锚定集未达标）—— 先验只展示不参与计算 | `test_prd_acceptance.py::TestPrdCase14AlphaStaysZero::test_alpha_is_zero_by_default` |
| 6 | **权重按 jd_hash 全局共享** —— 不按用户隔离 | `test_prd_acceptance.py::TestPrdCase12WeightProfileReuse::*`、`TestPrdCase12WeightReuse::test_same_jd_gives_same_weights`、`TestPrdCase14AlphaStaysZero::test_weights_independent_of_sibling_jd_count`、`TestRequirementSetHashCoversWeightInputs::*` |
| 7 | **state ↔ score 一一对应** —— 满足↔{3,4,5}，部分满足↔{1,2}，未证明↔null，落库校验器强制 | `test_scoring.py::TestStateScoreValidator::*`；`test_pipeline.py::TestJudgements::test_state_score_correspondence_valid`；`test_judging.py::TestFiveAnchorTable::test_state_score_correspondence_is_valid` |
| 8 | **s=1 计入 J 但贡献 0** —— 未证明完全不进 J | `test_scoring.py::TestAggregate::test_score_one_contributes_zero_but_counts_in_denominator`、`test_unmentioned_gate_counts_in_denominator_not_numerator` |

## 二、护栏与文案（PRD §聚合与护栏、§文案规范）

| # | 约束 | 守着它的用例 |
|---|---|---|
| 9 | **门槛三态** —— 只有「不通过」触发不可投；「未提及」不触发 | `test_judging.py::TestGateThreeStates::*`（8）、`test_scoring.py::TestGateThreeStates::*`（4）、`test_prd_acceptance.py::TestPrdCase1GateThreeStates::*`（4）、`test_pipeline.py::TestAggregation::*`、`test_report_response.py::TestGateConclusion::*`（4） |
| 10 | **覆盖度 < 0.60 不出分** —— 只给矩阵 | `test_prd_acceptance.py::TestPrdCase3LowCoverage::test_no_score_when_coverage_too_low`；`test_report_response.py::TestCoverageInsufficient::*`；`test_scoring.py::TestAggregate::test_coverage_below_floor_gives_no_score` |
| 11 | **引用不在原文 → 降级或不渲染** —— 逐字校验 | `test_prd_acceptance.py::TestPrdCase6InvalidCitation::test_evidence_not_in_resume_is_dropped` |
| 12 | **无定位不展示** —— `source_span` 缺失的项不渲染 | ✅ `test_report_response.py::TestLocationlessItemsAreNotRendered::*`（4 条）—— **2026-11-30 补上** ✓ |
| 13 | **禁止「你不具备」** —— 未提及/未证明不得这样写 | `test_judging.py::TestCopy::test_unproven_copy_is_neutral` |
| 14 | **判定逐项独立，不合并** —— 降级时也不得合并调用 | ✅ **已补齐（「⚠️ 半条」标记已过期，2026-12-01 更正）** —— 「逐项独立」：`test_pipeline.py::TestPipelineRuns::test_judgement_per_requirement`（`:238`；⚠️ 旧台账把它挂在 `TestJudgements` 名下，**类名引错**）；「降级时也不得合并调用」：`test_pipeline.py::TestDegradationLadder::test_per_item_judging_is_never_merged`（`:867`） |

## 三、性能与成本（PRD §性能与成本）

| # | 约束 | 守着它的用例 |
|---|---|---|
| 15 | **调用上限 60，软告警 45** | ✅ `test_llm_meter.py::TestCallMeter::*`（机制）、`test_pipeline.py::TestCostGuardrails::test_over_budget_marks_degraded`；**`test_hard_constraints.py::TestPrdNumbersArePinned::*`（5 条）+ `TestMeterIsWiredToThoseNumbers`（1 条）** —— **2026-11-30 补上** ✓ |

## 四、流程与展示（PRD N7、N8、§分析结论）

| # | 约束 | 守着它的用例 |
|---|---|---|
| 16 | **反馈不触发重算** | `test_prd_acceptance.py::TestPrdCase9And10RerunAndFeedback::test_feedback_does_not_change_score` |
| 17 | **24h 内二次评分拦截** | `test_prd_acceptance.py::TestPrdCase9And10RerunAndFeedback::test_rerun_window_is_24h` |
| 18 | **两套分数不并列展示** | ⚠️ **规则空转** —— 代码里**没有 V2.0 的旧分数** ✓ → 不是缺口，是**该把规则标成失效** ✓ |

---

## 五、⚠️ 缺口（**没有人守着的规矩**）

### 5.1 硬约束 12：无定位不展示 —— ✅ **已补**（2026-11-30）

**原来的缺口** ✓ —— `source_span` 全链路**只被搬运**，**没有任何一层按它过滤** ✓ ✗
→ **改坏了不会红** ✓ ✗

**怎么补的** ✓ —— **护栏在服务端** ✓ ✓（`app/api/v1/analysis.py::build_report_response` ✓ ✓）：
- 要求项**没有 `source_span` 就不进 `judgement_items`** ✓ ✓
- ⚠️ **门槛项例外** ✓ ✓ —— 门槛结论由 `gate_items` 算出 ✓ ✓
  → 过滤门槛会**把「不可投」翻成「可投」** ✓ ✗ → **那比漏展示更糟** ✓ ✓
  → 所以**门槛必须展示** ✓ ✓ → 这条例外**写进了用例** ✓ ✓

**守着它的用例** ✓ ✓ —— `backend/tests/test_report_response.py::TestLocationlessItemsAreNotRendered`（4 条 ✓ ✓）
→ `coverage` **不受**这个过滤影响 ✓ ✓（少展示一项 ≠ 证据变多 ✓ ✓）

### 5.2 硬约束 14：降级时不得合并调用 —— ✅ **已补齐**（2026-12-01 更正）

⚠️ **旧台账把这条标成「半条」，那个标记已过期。**

现在的判定**已经是逐项独立调模型** ✓ → 「逐项独立」不再是构造上就成立，
而是**有牙齿的断言** ✓：

| 半条 | 守着的用例 | 位置 |
|---|---|---|
| 「逐项独立」 | `test_judgement_per_requirement` | `test_pipeline.py:238`（`TestPipelineRuns`）—— ⚠️ 旧台账写成 `TestJudgements`，**类名引错** |
| 「降级时也不得合并调用」 | `test_per_item_judging_is_never_merged` | `test_pipeline.py:867`（`TestDegradationLadder`） |

→ 两条半条**都补上了** ✓ → 本条**整体转为 ✅ 已补齐** ✓

### 5.3 硬约束 15：60 / 45 这两个数没被钉 —— ✅ **已补**（2026-11-30）

**原来的缺口** ✓ —— 机制有 ✓ ✓ → 但**没有一条断言写着「60 就是 60」「45 就是 45」** ✓ ✗
→ 有人把 `LLM_CALL_BUDGET` 改成 600 ✓ ✗ → **用例全绿** ✓ ✗ → **预算悄悄翻了十倍** ✓ ✗

**怎么补的** ✓ —— 新增 `backend/tests/test_hard_constraints.py` ✓ ✓：
- `TestPrdNumbersArePinned`（5 条 ✓）—— 直接读配置 ✓ ✓ → 每条红的时候**指着 PRD 那一行** ✓ ✓
- `TestMeterIsWiredToThoseNumbers`（1 条 ✓）—— 测**接线** ✓ ✓
  → 挡住「配置改了但代码里写死」 ✓ ✗ → 配置看着对、实际没用 ✓ ✗

⚠️ **这类测试天生是绿的** ✓ ✓ —— 它**锁数值**、不测行为 ✓ ✓ → 价值在**将来** ✓ ✓

### 5.4 硬约束 18：两套分数不并列 —— **规则空转** —— ✅ **已失效**（2026-12-01 标注）

代码里**根本没有 V2.0 的旧分数** ✓ ✓（`grep v2_score|legacy|旧口径` 全空 ✓ ✓）
→ 不是缺口 ✓ ✓ → 但**留着一条永远为真的约束** ✓ ✗
→ ✅ **已标注「已失效」**（终审建议，2026-12-01 落标）：
规则本身空转、永远为真，留着只会让人以为「还有两套分数要并列」——
V3.1 的现状是**只有一套分数** ✓✓，V3.2 再决定要不要加新的维度。

---

## 六、✅ 已修的 bug（**e2e 挖出来的**）

### 报告页的 URL id 不是同一个 id 空间 —— ✅ **已修**（2026-11-30）

| 来源 | 那个 id 是什么 |
|---|---|
| `POST /analysis` 返回的 `job_id` | **`jobs` 表的 id** ✓ ✓ |
| `GET /analysis/reports` 每条的 `job_id` | **`job_snapshots` 表的 id** ✓ ✓ |
| `GET /analysis/report/{id}` 按什么查 | **`job_snapshots.id`** ✓ ✓ |

→ 提交页拿 `jobs.id` 去查报告 → **404** ✓ ✗ → **主链路断在最后一步** ✓ ✗

**为什么之前没露馅** ✓ —— 两个表**各自从 1 开始递增** ✓ ✓ → 早期**恰好一样** ✓ ✓
→ 用户**手动建过 JD**（`jobs` 表多一行 ✓ ✗）→ 两边**错开** ✓ ✗

**怎么修的** ✓ —— 走的是**修法 A** ✓ ✓（**不动表结构** ✓ ✓）：
- `create_analysis` **提交时就建 `JobSnapshot`**，返回**它的 id** ✓ ✓
- `persist_analysis` 加 `job_snapshot_id` 参数，**复用**那条快照（不新建） ✓ ✓
- **五个调用点**（提交 / 查报告 / 查要求项 / 列报告 / 调权重）**全在同一个 id 空间** ✓ ✓
- `frontend/e2e/flow.spec.ts` 的 `test.fixme` **已去掉** ✓ ✓ → 主链路**真跑通了** ✓ ✓

**守着它的用例** ✓ ✓ —— `backend/tests/test_analysis_id_space.py`（4 条 ✓ ✓）
→ **SQLite 内存库** ✓ ✓ → 不依赖外部服务 ✓ ✓
→ 故意**先建一条多余的 Job** ✓ ✓ → 让两个 id 空间**从一开始就不一样** ✓ ✓
→ 不这么做的话**会假绿** ✓ ✗（两个表各自从 1 递增 ✓ ✗）

详见 `docs/superpowers/specs/2026-11-30-e2e-suite-design.md` §7 ✓ ✓
