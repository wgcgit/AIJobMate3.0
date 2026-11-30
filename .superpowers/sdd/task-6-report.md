# Task 6 报告 —— `judge_requirement_with_model` 与单条失败兜底

> 仓库：`D:\Software\ClaudeCodeProject\AIJobMate3.0`
> 日期：2026-12-01
> 任务书：`.superpowers/sdd/task-6-brief.md`

---

## 一、实现了什么

### 1. `backend/app/services/model_judging.py`

新增公开入口 `judge_requirement_with_model(...)`，签名与任务书一致：

```python
def judge_requirement_with_model(
    requirement: StructuredRequirement,
    candidates: CandidateSet,
    evidences: Sequence[EvidenceBlock],
    llm: LLMClient,
    required_signals_hit: int = 2,
    anchor_order: Optional[Sequence[str]] = None,
) -> JudgementOutcome: ...
```

流程：**模型裁决 → 结构与引用校验 → 锚定表落档 → 对账**。

- **失败就抛异常**，本层不做任何静默降级。模型调用失败（`RuntimeError` /
  `LLMTimeout` / `LLMBudgetExceeded`）与输出不可用（`parse_judge_response`
  抛 `ValueError`）一律原样抛出，由调用方（Task 7 的 `judge_many_with_model`）
  显式兜底成纯计算。
- **模型不决定状态与分数。** 状态与分数一律由
  `anchors.apply_anchor_table(facts, required_signals_hit)` 算出；
  模型的 `verdict` / `score` 只作为对照，差异由 `reconcile` 记进
  `search_trace`（`agreed` / `canonical_state` / `canonical_score` /
  `judging_note`）。
- **候选集一条都不算数 → 简历未证明**（`score=None`）。这是合法结果，不是失败。
- **`cited_ev` 只取被采纳的证据**（`accepted` 里的 `ev_code`），封顶 5 条。
- **`reason`** = 模型推理 + 锚定表摘要（`compose_reason`），
  未证明态用 PRD 固定文案并补一句「检索到 N 条但都不算数」。
- **门槛三态不受模型影响**，且扫**全部**证据（`evidences`）而不是候选集 ——
  「自考本科（非全日制）」那段话本身就是「不通过」的证据，
  它很可能压根没进候选集。

import 段补齐：`anchors`（`apply_anchor_table` / `compute_anchors` /
`select_best`）、`evidence.EvidenceBlock`、`judging`（`CandidateSet` /
`JudgementOutcome` / `build_missing` / `compose_reason` / `judge_gate` /
`match_evidence`）、`llm.LLMClient`。

模块 docstring 补了一句：判定入口是 `judge_requirement_with_model`，
四步都在这一层，但**分数始终由锚定表算**。

### 2. 「单条失败兜底」在哪

任务书标题里的「单条失败兜底」**不在本单实现** —— 它是 Task 7 的
`judge_many_with_model`（任务书 Task 7 一节写得很清楚：「单条失败不拖垮整次
评分 —— 失败的条目退回纯计算，失败说明单独返回」）。本单只保证
**失败确实抛出去了**，不替 Task 7 做兜底。

---

## 二、测试结果

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
449 passed, 6 warnings in 6.61s
```

分文件：

| 文件 | 条数 | 说明 |
|---|---|---|
| `tests/test_model_judging.py` | **89 passed** | 原 80 + 本单新增 9 |
| `tests/test_judging.py` | **58 passed** | 原 57 + 本单新增 1 |
| `tests/`（全量） | **449 passed** | 无失败、无 skip |

> 任务书里的「34 条」「416 条」是参考值 —— 本仓库另有会话在同时改动，
> 以当场跑出来的为准。

---

## 三、TDD 证据

### RED（先有测试，后有实现）

把 `backend/app/services/model_judging.py` 暂存起来（`git stash push`），
只留测试：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py tests/test_judging.py -q
=================================== ERRORS ====================================
________________ ERROR collecting tests/test_model_judging.py ________________
ImportError while importing test module 'D:\Software\ClaudeCodeProject\AIJobMate3.0\backend\tests\test_model_judging.py'.
Traceback:
tests\test_model_judging.py:29: in <module>
    from app.services.model_judging import (  # noqa: E402
E   ImportError: cannot import name 'judge_requirement_with_model' from 'app.services.model_judging'
=========================== short test summary info ===========================
ERROR tests/test_model_judging.py
1 warning, 1 error in 2.80s
```

**为什么该失败**：`judge_requirement_with_model` 还不存在，模块 import 阶段就断了。

### GREEN

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py tests/test_judging.py -q
147 passed, 1 warning in 1.63s
```

全量：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
449 passed, 6 warnings in 6.49s
```

---

## 四、每条新测试钉住什么

### `backend/tests/test_model_judging.py`（9 条，新增类 `TestJudgeRequirementWithModel`）

| 用例 | 钉住什么 |
|---|---|
| `test_anchor_table_decides_score` | 模型说 4 分、锚定表算 5 分 → **采信 5**。分数不由模型决定 |
| `test_state_also_comes_from_the_anchor_table` | **状态**也不由模型决定（模型说「简历未证明」，锚定表说「满足 5 分」→ 采信锚定表） |
| `test_reason_contains_model_reasoning` | 报告里给用户看的那段理由**含模型的推理**（不是只有模板摘要） |
| `test_all_rejected_is_unproven` | 模型全否 → 简历未证明 / 无分，且文案写明「检索到 1 条相关经历但都不算数」。**这是合法结果，不是失败** |
| `test_llm_error_propagates` | 模型调用失败 → **抛出去**，不静默降级 |
| `test_bad_json_propagates` | 输出坏 JSON → 抛 `ValueError`，不猜默认值 |
| `test_cited_ev_is_accepted_only` | `cited_ev` **只列被采纳的**证据，模型否掉的不算引用 |
| `test_search_trace_records_model_decision` | 轨迹里能看见：模型的状态/分数、锚定表的状态/分数、是否一致、采信了哪条、否决了哪条 |
| `test_gate_judged_from_all_evidences` | 门槛扫**全部**证据，不是候选集（否则「自考本科」会被判成「未提及」） |

### `backend/tests/test_judging.py`（1 条，额外要求）

| 用例 | 钉住什么 |
|---|---|
| `TestCandidateSet::test_capability_substring_leaves_the_candidate_set_entirely` | **候选集收缩**：`capability="Go"` + 原文「使用 Golang 重构网关」→ `build_candidates` 的 `strict` 与 `similar` **都为空**，这条证据整条不进候选集（用户展开检索轨迹会少一条 —— 用户可见变更，必须有回归防护） |

---

## 五、变异检查证据

每个变异都是**改坏被它盯的那一处**，跑对应用例，确认**红**，再改回确认**绿**。

| # | 变异 | 变红的结果 |
|---|---|---|
| A | `state, score = apply_anchor_table(...)` → `model.verdict, model.score` | **3 red**：`test_anchor_table_decides_score`、`test_state_also_comes_from_the_anchor_table`、`test_search_trace_records_model_decision`（`assert 3 == 5`） |
| B | 删掉「accepted 为空 → 简历未证明」分支，让空证据也落进锚定表 | **1 red**：`test_all_rejected_is_unproven`（`assert '部分满足' == '简历未证明'`） |
| C | 给 `chat_json` + `parse_judge_response` 包一层 `try/except` 静默降级 | **2 red**：`test_llm_error_propagates`（`DID NOT RAISE RuntimeError`）、`test_bad_json_propagates`（`DID NOT RAISE ValueError`） |
| D | 门槛只扫候选集 `judge_gate(requirement, [m.evidence for m in candidates.all], [])` | **1 red**：`test_gate_judged_from_all_evidences`（`assert '未提及' == '不通过'`） |
| E | `cited_ev` 不过滤 `accepted` | **1 red**：`test_cited_ev_is_accepted_only`（`assert ['E01','E02'] == ['E01']`） |
| F | `compose_reason(..., model_reasoning="")` | **1 red**：`test_reason_contains_model_reasoning` |
| G | `search_trace` 里 `accepted` / `rejected` 记成空 | **1 red**：`test_search_trace_records_model_decision`（`assert [] == ['E01']`） |
| H | **把「能力名裸子串」兜底加回 `match_evidence`** | **2 red**：`test_capability_substring_leaves_the_candidate_set_entirely` 与 Task 5 已有的 `test_capability_substring_does_not_create_a_hit` |

### 变异 H 的实际输出（额外要求里点名的那条）

改坏（`backend/app/services/judging.py` 的 `match_evidence` 里临时插入）：

```python
        hits = hit_signals(haystack, signals) if signals else []

        # MUTATION-H: 能力名裸子串兜底（Task 5 删掉的分支）
        cap = requirement.capability
        if cap and cap.lower() in haystack and cap not in hits:
            hits = list(hits) + [cap]
```

```
$ cd backend && .venv/Scripts/python.exe -m pytest \
    "tests/test_judging.py::TestCandidateSet::test_capability_substring_leaves_the_candidate_set_entirely" \
    "tests/test_judging.py::TestHitSignalsStayInsideUniverse::test_capability_substring_does_not_create_a_hit" -q
E       AssertionError: assert [MatchedEvide..._stale=False)] == []
E
E         Left contains one more item: MatchedEvidence(evidence=EvidenceBlock(ev_code='E01', raw_quote='ʹ�� Golang �ع�����', ...
E           hit_signals=['Go'], signal_count=1, is_recent=True, is_stale=False)
E         Use -v to get more diff
FAILED tests/test_judging.py::TestCandidateSet::test_capability_substring_leaves_the_candidate_set_entirely
FAILED tests/test_judging.py::TestHitSignalsStayInsideUniverse::test_capability_substring_does_not_create_a_hit
2 failed, 1 warning in 2.24s
```

即：**`strict` 里出现了 `E01`（`hit_signals=['Go']`）** —— 正是额外要求里点名的
那条断言要抓的东西。改回（把 MUTATION-H 那段删掉）后：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
449 passed, 6 warnings in 6.61s
```

---

## 六、改动的文件清单

| 文件 | 改了什么 |
|---|---|
| `backend/app/services/model_judging.py` | 新增 `judge_requirement_with_model`；import 段补齐；模块 docstring 补一句 |
| `backend/tests/test_model_judging.py` | 新增 `_StubLLM` 与 `TestJudgeRequirementWithModel`（9 条） |
| `backend/tests/test_judging.py` | 新增 `TestCandidateSet::test_capability_substring_leaves_the_candidate_set_entirely`（1 条） |

**没有动**：`anchors.py` / `scoring.py` / `vocabulary.py` / `judge_gate` /
`persistence.py` / `api/v1/analysis.py` / `backend/exp/` / `frontend/` / `docs/`。
变异 H 只是临时改 `judging.py` 做检查，**已完整还原**（`git diff backend/app/services/judging.py` 为空）。

---

## 七、自审发现

1. **任务书里的 `validate_citations(model, candidates, requirement)` 传错了类型。**
   `validate_citations` 的签名是 `candidates: Sequence[MatchedEvidence]`，
   而 `CandidateSet` 不可迭代 —— 直接传会 `TypeError: 'CandidateSet' object is
   not iterable`（实现过程中真的撞到了）。改成 `candidates.all`。

2. **任务书 `test_search_trace_records_model_decision` 的夹具自相矛盾。**
   它让模型只报 `hit_signals=["Java"]`，却断言 `canonical_score == 5`。
   但锚定表给 5 分要「命中 ≥2」（任务书自己的类 docstring 也这么写），
   而模型路径的命中集 = **模型报上来且验证通过的信号**（Task 5 定的口径，
   `TestDuplicateEvidenceReference::test_duplicate_does_not_inflate_the_signal_count`
   已经把它钉住了 —— 那里模型报两项映射到一项，命中数就是 1）。
   只报 `Java` → 命中 1 项 → 部分满足 2 分，不是 5 分。
   **处理**：把夹具的 `hit_signals` 补成 `["Java", "Spring"]`（模型报满两项），
   模型分数给 3 —— 于是「模型说 3 分、锚定表说 5 分」这档差异被测到，
   用例的**意图**（模型与锚定表不一致要记进轨迹）一条没丢。
   没有放宽任何断言。

3. **`build_missing` 在「简历未证明」时返回空串，而纯计算路径
   （`_unproven_outcome`）写的是「简历中未找到相关描述」。**
   两条路径的 `missing` 文案不一致。本单按任务书原样实现（用
   `build_missing`），**没有改 `judging.py`** —— 改它会牵动纯计算路径的既有
   行为与断言。列为遗留问题。

4. **`evidences` 与 `candidates` 的关系没有校验。**
   调用方若传的 `evidences` 里没有候选集那些证据，门槛仍按 `evidences` 判，
   引用仍按 `candidates` 判。Task 7 的 `judge_many_with_model` 里
   `build_candidates(requirement, evidences)` 与 `judge_requirement_with_model(
   requirement, candidates, evidences, ...)` 用的是同一份 `evidences`，
   所以天然一致；但这个约定没有断言保护。

5. **`from app.services.llm import LLMClient` 是新引入的模块依赖。**
   `llm.py` 在 import 时会读 `app.core.config.settings`（读 `.env`）。
   全量 449 条通过，没有引入新的 import 期副作用；但它让 `model_judging`
   从「纯逻辑模块」变成「依赖配置模块」，将来若要单独复用需注意。

---

## 八、遗留问题与担忧

1. **`missing` 文案两条路径不一致**（见自审 3）—— 需要 Task 7 或后续单确认
   口径：模型路径「简历未证明」时 `missing` 到底给不给文案。

2. **Task 7 的任务书里 import 的是 `_build_missing`，而实际公开名是
   `build_missing`**（Task 1 改名后）。Task 7 照抄会 `ImportError`。
   本单没有替它改（不在本单文件清单内），但**必须提醒 Task 7 的执行者**。
   同时 Task 7 还需要 `judge_requirement` 与 `build_candidates`
   （本单没有在 `model_judging.py` 里 import 这两个，是留给 Task 7 自己加的）。

3. **模型路径的命中数取决于模型报得全不全。**
   锚定表的「命中 ≥2」门槛吃的是模型报上来且验证通过的信号 ——
   模型少报一项就掉一档（这是 Task 4/5 定的口径：模型说了算命中了哪些信号）。
   本单没有改动这个口径，但它意味着**同一条要求，模型少报一项就会掉档**，
   而系统无法区分「模型眼花了」与「这条要求本来就只命中一项」。
   差异会落进 `search_trace` 的 `dropped_signals` 与 `agreed`，但不掉档这件事本身
   用户看不到 —— 这可能是下一轮该讨论的点（是否要有一个「模型报得太少」的兜底）。

4. **`search_trace` 里模型路径多写了十几个键**（`strict_hit` /
   `similar_recall` / `accepted` / `rejected` / `dropped_signals` /
   `model_reasoning` / `model_verdict` / `model_score` / `model_score_valid` /
   `canonical_state` / `canonical_score` / `agreed` / `judging_prompt_version` /
   `judging_note`）。落库与前端展示若按固定 schema 读，需要有人确认这些键
   不会把已有的轨迹字段挤掉（这里是 `trace.update(...)` 覆盖同名键，
   不会新增列，但 `accepted` / `rejected` 这类通用名若与已有字段同名会覆盖）。

5. **本单没有端到端跑过真模型。** `_StubLLM` 只验证了调用契约
   （`system` / `user` / `schema_hint` 三个关键字参数、返回 dict）。
   真模型的输出格式是否总能被 `parse_judge_response` 接住，要等 Task 7/8
   接上真客户端时才知道。
