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
| 12 | **无定位不展示** —— `source_span` 缺失的项不渲染 | ⚠️ **没人守** —— 见下 §五 |
| 13 | **禁止「你不具备」** —— 未提及/未证明不得这样写 | `test_judging.py::TestCopy::test_unproven_copy_is_neutral` |
| 14 | **判定逐项独立，不合并** —— 降级时也不得合并调用 | ⚠️ **半条** —— `test_pipeline.py::TestJudgements::test_judgement_per_requirement`；「降级时」那半条见 §五 |

## 三、性能与成本（PRD §性能与成本）

| # | 约束 | 守着它的用例 |
|---|---|---|
| 15 | **调用上限 60，软告警 45** | ⚠️ **半条** —— `test_llm_meter.py::TestCallMeter::*`（机制）、`test_pipeline.py::TestCostGuardrails::test_over_budget_marks_degraded`；**60 / 45 这两个数没被钉** —— 见 §五 |

## 四、流程与展示（PRD N7、N8、§分析结论）

| # | 约束 | 守着它的用例 |
|---|---|---|
| 16 | **反馈不触发重算** | `test_prd_acceptance.py::TestPrdCase9And10RerunAndFeedback::test_feedback_does_not_change_score` |
| 17 | **24h 内二次评分拦截** | `test_prd_acceptance.py::TestPrdCase9And10RerunAndFeedback::test_rerun_window_is_24h` |
| 18 | **两套分数不并列展示** | ⚠️ **规则空转** —— 代码里**没有 V2.0 的旧分数** ✓ → 不是缺口，是**该把规则标成失效** ✓ |

---

## 五、⚠️ 缺口（**没有人守着的规矩**）

### 5.1 硬约束 12：无定位不展示 —— **真缺口**

`source_span` 全链路**只被搬运**，**没有任何一层按它过滤**：
- `app/services/structuring.py:320/386` —— 结构化时填上
- `app/services/persistence.py:189`、`app/api/v1/analysis.py:483` —— 原样传给前端
- `frontend/src/views/analysis/Report.vue:150` —— **无条件渲染** `ev.raw_quote`

→ **改坏了不会红** ✓ ✗

**建议** —— 报告装配时过滤掉 `source_span` 为空的项（后端一处）✓ ✓
→ 护栏在服务端 ✓ → **所有消费者**都受益 ✓ ✓

### 5.2 硬约束 14：降级时不得合并调用 —— **半条**

现在的判定是**纯本地计算** ✓ → 「逐项独立」是构造上就成立的 ✓
→ 但「**降级时**也不得合并调用」**现在没有对象** ✓ ✗
→ **逐项判定独立调模型那条线落地之后** ✓ → 这条规则才真正有牙齿 ✓
→ 那时候必须补：**降级路径下每条要求仍是一次独立调用** ✓ ✓

### 5.3 硬约束 15：60 / 45 这两个数没被钉

机制有 ✓ ✓ → 但**没有一条断言写着「60 就是 60」「45 就是 45」** ✓ ✗
→ 有人把 `LLM_CALL_BUDGET` 改成 600 ✓ ✗ → **用例全绿** ✓ ✗ → **预算悄悄翻了十倍** ✓ ✗

**建议** —— 补一条直接读配置的断言 ✓ ✓：
```python
def test_budget_constants_are_the_prd_ones():
    assert settings.LLM_CALL_BUDGET == 60
    assert settings.LLM_CALL_WARN == 45
```

### 5.4 硬约束 18：两套分数不并列 —— **规则空转**

代码里**根本没有 V2.0 的旧分数** ✓ ✓（`grep v2_score|legacy|旧口径` 全空 ✓ ✓）
→ 不是缺口 ✓ ✓ → 但**留着一条永远为真的约束** ✓ ✗
→ 建议**标成「已失效」** ✓ ✓，或者在 V3.2 里删掉 ✓ ✓。

---

## 六、⚠️ 已知 bug（**e2e 挖出来的**）

### 报告页的 URL id 不是同一个 id 空间

| 来源 | 那个 id 是什么 |
|---|---|
| `POST /analysis` 返回的 `job_id` | **`jobs` 表的 id** ✓ ✓ |
| `GET /analysis/reports` 每条的 `job_id` | **`job_snapshots` 表的 id** ✓ ✓ |
| `GET /analysis/report/{id}` 按什么查 | **`job_snapshots.id`** ✓ ✓ |

→ 提交页拿 `jobs.id` 去查报告 → **404** ✓ ✗ → **主链路断在最后一步** ✓ ✗

**为什么之前没露馅** ✓ —— 两个表**各自从 1 开始递增** ✓ ✓ → 早期**恰好一样** ✓ ✓
→ 用户**手动建过 JD**（`jobs` 表多一行 ✓ ✗）→ 两边**错开** ✓ ✗

**当前处置** ✓ —— `frontend/e2e/flow.spec.ts` 那一条**标着 `test.fixme`** ✓ ✓
→ CI 不因此变红 ✓ ✓，但 **bug 写在代码里** ✓ ✓

**建议修法** ✓ ——
- **A（推荐）**：`create_analysis` 提交时就建 `JobSnapshot` 并返回它的 id；`persist_analysis` 复用
  → **不动表结构** ✓ ✓ → 四个调用点用**同一个 id 空间** ✓ ✓
- **B**：`job_snapshots` 加可空 `job_id` 外键，`persist_analysis` 写入，`get_report` 按它查
  → 改 schema + 迁移 ✓ ✗

详见 `docs/superpowers/specs/2026-11-30-e2e-suite-design.md` §7 ✓ ✓
