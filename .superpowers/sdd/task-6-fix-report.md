# Task 6 评审修复轮 —— 文案层三处要还的账

> 仓库：`D:\Software\ClaudeCodeProject\AIJobMate3.0`
> 日期：2026-12-01
> 修复单：`.superpowers/sdd/task-6-fix-brief.md`
> 原报告：`task-6-report.md`
> 评审结论：**Needs fixes** —— 判定链路本身 ✅ 合规，未过的是**用户可见文案层**。

**这一轮只动文案与可观测性，不动判定逻辑。**
`model_verdict` / `model_score` / `canonical_*` / `agreed` 的算法一行没动，
`AcceptedEvidence` 的形状没动，`anchors.py` / `scoring.py` / `vocabulary.py` /
`judge_gate` / `persistence.py` / `api/v1/analysis.py` 一个字没动。

---

## 一、改了什么

### I1 —— `missing` 文案两条路径一致了

改的是 `build_missing` 那一侧（`backend/app/services/judging.py`）：

```python
    if state == "简历未证明":
        return "简历中未找到相关描述"
```

`_unproven_outcome` **一个字没动** —— 纯计算路径的文案是 PRD 定的。

**纯计算路径不受影响的机制**：`judge_requirement` 在 `matched` 为空时提前
`return _unproven_outcome(...)`，**永远走不到 `build_missing` 的未证明分支**；
而 `apply_anchor_table` 只产出「满足 / 部分满足」两态。
所以这个分支**只有模型路径会变**。

### I2-a —— 提示词不再让模型写结论 + 版本号 bump

`build_judge_prompt` 的「【要求】」那一段：

```
【要求】先写证据，再写推理，最后落结论。
reasoning 里只写证据与推断：哪条证据说明了什么、为什么这样推断。
不要写结论、档位或分数 —— 结论由系统给出。
```

`JUDGING_PROMPT_VERSION`：**v3 → v4**。

顺带把 `JUDGE_SCHEMA_HINT` 里 `reasoning` 的示例值从
`"先证据，再推理，最后结论"` 改成 `"先证据，再推断，不写结论"` ——
示例本身就是模型会照抄的模板，留着「最后结论」四个字等于与新约束对着干。

### I2-b —— 禁词守卫生效到模型路径

**禁词清单搬到生产代码**（`backend/app/services/judging.py`）：

```python
BANNED_PHRASES: List[str] = [
    "你不具备", "缺失该能力", "能力不足", "未达到要求", "不可投",
]
```

内容与原测试里的 `BANNED` **逐字相同**。
测试改成 `from app.services.judging import BANNED_PHRASES` —— **只此一份，不抄第二份**。

生产函数：

```python
def sanitize_model_reasoning(text: str) -> Tuple[str, List[str]]:
```

**命中禁词整段拦下**（返回空串），不是就地替换 ——
就地替换要按状态选替换词，而模型文本的状态归属无从判断。
被拦下的原文记进检索轨迹（不进报告）。

模型路径接线（`model_judging.py`）：

| 位置 | 改法 |
|---|---|
| `reason` | `compose_reason(..., model_reasoning=safe_reasoning, ...)` —— 命中禁词时 `safe_reasoning` 是空串，报告里只剩系统摘要 |
| `trace["model_reasoning"]` | 存**过了守卫**的文本（不再直接存原文） |
| `trace["model_reasoning_withheld"]` | `bool`，恒在（下游不必先判键在不在） |
| `trace["model_reasoning_blocked_terms"]` | `list`，恒在 |
| `trace["model_reasoning_raw"]` | **仅命中禁词时**才有：被拦下的原文 |

### I2-c —— 模型那段加标签「模型推理：」

```python
    if model_reasoning:
        return f"模型推理：{model_reasoning}\n{summary}"
```

**「模型推理：」四个字是控制器定的，照抄。**
系统摘要不加标签、不改一个字；纯计算路径不传 `model_reasoning`，
所以**纯计算路径的 `reason` 一字不变**。

### I3 —— 轨迹里记下纯计算路径的命中数

```python
    pure_matched = match_evidence(requirement, evidences)
    pure_hit_count = len({s for m in pure_matched for s in m.hit_signals})
    ...
    trace["pure_hit_count"] = pure_hit_count
```

口径用**并集** —— 与 `compute_anchors` 的 `hit_signal_count` 一致。
同时把模型路径自己的命中数也写进轨迹（`trace["hit_signal_count"]`），
这样两个数在同一个 dict 里能直接比。

### M1 —— 轨迹记「被采纳证据命中了哪几项信号」

- `trace["accepted"]` **保持原样**（仍是 `ev_code` 列表，Task 8/9 可能按它读）；
- **另加** `trace["accepted_detail"]`，每项
  `{"ev_code": ..., "hit_signals": [...], "why": ...}`。

`why` 从**模型的输出**里按 `ev_code` 查（`ModelJudgement.evidence` 里的 `why`），
**`AcceptedEvidence` 的形状没动**（那是 Task 4/5 定的，改了会波及 `anchors.py`）。
重复的 `ev_code` 取**第一条**的 `why`（与 `validate_citations` 的去重口径一致）。

### M2 —— `dropped_signals` 与 `judging_note` 有了用例钉住

两个键本来就在轨迹里，只是没有任何用例守着 ——
将来有人 `trace.update` 写错键名，用例全绿。补了用例（见第三节）。

### M3 —— 失败用例用真实客户端会抛的异常类型

`LLMTimeout` / `LLMBudgetExceeded`（`llm.py` 里定义，**都不是 `RuntimeError` 的子类**）。
另加一条断言 `not issubclass(LLMTimeout, RuntimeError)` ——
**前提也要钉住**，否则旧用例（用 `RuntimeError`）是假绿。

### M4 —— 前端 `.judge-reason` 加一行 CSS

```css
.judge-reason {
  margin-top: 8px;
  font-size: 13px;
  color: #475569;
  white-space: pre-line;   /* ← 只加这一行 */
}
```

`frontend/src/views/analysis/Report.vue` **只加这一行**，别的内容一个字没动。

---

## 二、测试结果

### 后端（全量）

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q
475 passed, 6 warnings in 6.25s
```

分文件：

| 文件 | 条数 | 说明 |
|---|---|---|
| `tests/test_model_judging.py` | **113 passed** | 原 89 + 本单新增 24 |
| `tests/test_judging.py` | **60 passed** | 原 58 + 本单新增 2 |
| `tests/`（全量） | **475 passed** | 无失败、无 skip |

> 修复单里的「449」是本轮开工时的基线，本仓库另有会话在同时改动，
> 以当场跑出来的为准。

### 前端

```
$ cd frontend && npx vitest run
 Test Files  6 passed (6)
      Tests  35 passed (35)
```

> 用的是 `npx vitest run`（一次性），**没有用 `npm test`**（那是 watch 模式会挂住）。
> 前端本轮只改了一行 CSS，**没加前端用例** —— 理由见第六节自审 3。

---

## 三、逐条变异检查证据

每个变异都是**改坏被它盯的那一处**，跑对应用例确认**红**，再改回确认**绿**。

### 点名必须做的五条

| # | 变异 | 改坏 → 红 | 改回 → 绿 |
|---|---|---|---|
| **I1** | `build_missing` 的未证明分支改成 `return ""` | **1 red**：`test_model_path_missing_equals_pure_path_missing`（`assert '' == '简历中未找到相关描述'`） | 3 passed |
| **I2-b** | `sanitize_model_reasoning` 里 `blocked = []`（守卫放行禁词） | **4 red**：`test_banned_phrase_never_reaches_the_report`、`test_every_prd_banned_word_is_blocked`、`test_withheld_reasoning_is_recorded_in_the_trace`、`test_withheld_reasoning_keeps_the_system_summary` | 5 passed |
| **I2-c** | 删掉「模型推理：」标签 | **1 red**：`test_model_segment_carries_the_label` | 3 passed |
| **M1** | `trace["accepted_detail"]` 改成 `[]` | **2 red**：`test_accepted_detail_records_signals_and_why`、`test_accepted_detail_covers_every_accepted_evidence` | 3 passed |
| **M3** | 失败用例的异常类型换成 `RuntimeError` | **1 red**：`test_llm_timeout_propagates` | 3 passed |

### 额外的三条（顺手做的，成本很低）

| # | 变异 | 改坏 → 红 | 改回 → 绿 |
|---|---|---|---|
| I3 | `trace["pure_hit_count"]` 改成 0 | **1 red**：`test_model_and_pure_hit_counts_are_both_in_the_trace` | 1 passed |
| M2-a | `trace["dropped_signals"]` 改成 `[]` | **1 red**：`test_dropped_signals_are_recorded_with_the_reason` | 3 passed |
| M2-b | `judging_note` 里的「已采信锚定表」改成「已采信模型」 | **1 red**：`test_judging_note_records_the_disagreement` | 3 passed |

> M2-b 的第一次变异写成了「把 note 换成固定文案『已采信锚定表』」——
> 那条变异**测试照样绿**（因为断言只要求 note 含这四个字）。
> 说明那个变异太弱，换成「把『已采信锚定表』改成『已采信模型』」才真的红。

### 实际输出摘录

I1（改坏）：

```
FAILED tests/test_model_judging.py::TestUnprovenMissingIsIdenticalAcrossPaths::test_model_path_missing_equals_pure_path_missing
E       AssertionError: assert '' == '简历中未找到相关描述'
1 failed, 2 passed, 1 warning in 1.52s
```

I2-b（改坏）：

```
FAILED tests/test_model_judging.py::TestModelReasoningIsGuarded::test_banned_phrase_never_reaches_the_report
FAILED tests/test_model_judging.py::TestModelReasoningIsGuarded::test_every_prd_banned_word_is_blocked
FAILED tests/test_model_judging.py::TestModelReasoningIsGuarded::test_withheld_reasoning_is_recorded_in_the_trace
FAILED tests/test_model_judging.py::TestModelReasoningIsGuarded::test_withheld_reasoning_keeps_the_system_summary
4 failed, 1 passed, 1 warning in 2.52s
```

M3（改坏）：

```
FAILED tests/test_model_judging.py::TestRealFailureTypesPropagate::test_llm_timeout_propagates
1 failed, 2 passed, 1 warning in 2.26s
```

**变异残留检查**：`grep -rn "MUTATION" backend/app backend/tests` → **无输出**。

---

## 四、改了哪些测试、每条钉住什么

### `backend/tests/test_model_judging.py`（新增 6 个类，24 条）

| 类 / 用例 | 钉住什么 |
|---|---|
| `TestUnprovenMissingIsIdenticalAcrossPaths`（3 条） | **I1**：模型路径未证明时 `missing` 与纯计算路径**逐字相等**；纯计算路径的 `reason` 一个字没动 |
| `TestReasoningPromptDoesNotAskForConclusions`（3 条） | **I2-a**：提示词里有「不要写结论」；**不再**要求模型写「满足到什么程度」；证据与推断仍要 |
| `TestModelReasoningIsGuarded`（5 条） | **I2-b**：PRD 点名的每一个禁词都进不了报告；每个词都被守卫拦下；被拦下的记进轨迹；拦下后只剩系统摘要（连标签都不出现）；干净文本照常出现 |
| `TestModelReasoningHasALabel`（3 条） | **I2-c**：模型那段带「模型推理：」；系统摘要不变；纯计算路径的 `reason` **没有**这个标签 |
| `TestPureHitCountIsRecorded`（1 条） | **I3**：轨迹里 `hit_signal_count == 1` 且 `pure_hit_count == 2` |
| `TestAcceptedDetailIsRecorded`（3 条） | **M1**：`accepted` 形状不变；`accepted_detail` 记 `hit_signals` 与 `why`；多条被采纳都要有明细 |
| `TestTraceKeysArePinned`（3 条） | **M2**：`dropped_signals` 非空且 `reason == DROP_REASON_NOT_IN_UNIVERSE`；不一致时 `judging_note` 含「已采信锚定表」；一致时**不该有** `judging_note` |
| `TestRealFailureTypesPropagate`（3 条） | **M3**：`LLMTimeout` 原样抛出；`LLMTimeout` **不是** `RuntimeError` 的子类（前提钉住）；`LLMBudgetExceeded` 原样抛出 |
| `TestPromptVersion`（改） | 版本号期望值 v3 → **v4** |

### `backend/tests/test_judging.py`（新增 2 条，改 1 处）

| 用例 | 钉住什么 |
|---|---|
| `TestCopy::test_banned_list_is_the_production_one` | 测试用的清单**就是生产代码那一份**（`is` 断言，不是等值）—— 抄两份就会漂 |
| `TestCopy::test_banned_list_is_not_empty` | 清单不能被悄悄清空 —— 空清单的守卫是空守卫 |
| `TestCopy.BANNED`（改） | 从「测试文件里的字面量」改成 `import` 生产代码的 `BANNED_PHRASES` |

> **没有在测试里再抄一份禁词清单。**
> PRD 那五个词是在 `test_model_judging.py::TestModelReasoningIsGuarded::test_every_prd_banned_word_is_blocked`
> 里出现的 —— 那是**规范镜像**（盯「PRD 点名的词一个都不能漏」），
> 不是守卫生效用的那份清单。守卫生效的那份只有生产代码一处。

---

## 五、改动的文件清单

| 文件 | 改了什么 |
|---|---|
| `backend/app/services/judging.py` | `BANNED_PHRASES` + `sanitize_model_reasoning`（新增）；`compose_reason` 加「模型推理：」标签；`build_missing` 加「简历未证明」分支 |
| `backend/app/services/model_judging.py` | `JUDGING_PROMPT_VERSION` v3→v4；提示词「【要求】」段改写；`JUDGE_SCHEMA_HINT` 的 reasoning 示例改写；禁词守卫接线；`accepted_detail` / `pure_hit_count` / `hit_signal_count` / `model_reasoning_*` 进轨迹 |
| `backend/tests/test_judging.py` | `TestCopy.BANNED` 改成 import 生产清单；新增 2 条 |
| `backend/tests/test_model_judging.py` | 新增 6 个类 24 条；`TestPromptVersion` 期望值改 v4；import `LLMTimeout` |
| `frontend/src/views/analysis/Report.vue` | `.judge-reason` 加 `white-space: pre-line;`（**只这一行**） |

**没有动**：`anchors.py` / `scoring.py` / `vocabulary.py` / `judge_gate` /
`persistence.py` / `api/v1/analysis.py` / `backend/exp/` / `docs/` /
`.superpowers/sdd/progress.md` / `frontend/tests/`。

> `git status` 开工前就显示 `.superpowers/sdd/progress.md` 与
> `docs/superpowers/plans/2026-11-30-per-item-model-judging.md` 有别人的未提交改动 ——
> **本单没有碰这两个文件，也没有把它们加进暂存区。**

---

## 六、自审发现

1. **前端 `Report.vue` 开工前是干净的。**
   `git status` 只有 `.superpowers/sdd/progress.md` 与那个 docs plan 是 modified，
   `Report.vue` 没有未提交改动 —— 可以安全叠那一行 CSS。

2. **M4 没有配前端用例，这是有意的取舍，不是漏了。**
   jsdom **不加载 SFC 的 `<style>` 块** —— `white-space: pre-line` 在
   `@vue/test-utils` + jsdom 下拿不到计算样式，写「断言 `getComputedStyle`」
   的用例必然是假绿（或者恒红）。
   真正能验的是「`.judge-reason` 的规则里有这一行」——那只能读源文件，
   属于**对源码文本断言**，价值有限、还会被无意义的重排打破。
   而且修复单点名的文件清单里就没有前端测试文件。
   **这条留给前端真机验**（Task 7/8 接上真数据时看报告里多行 `reason` 的显示）。

3. **禁词清单的「不许抄两份」我一开始抄了，改掉了。**
   初版在 `test_judging.py` 里写了一句
   `assert self.BANNED == ["你不具备", ...]` —— 那就是第二份清单，
   正是修复单禁止的东西。改成 `assert self.BANNED is production`（同一个对象）
   + 「清单非空」断言，PRD 那五个词挪到模型路径的用例里做**行为**断言。

4. **`trace["model_reasoning"]` 的语义变了：从原文变成过了守卫的文本。**
   修复单只点名了三个新键（`model_reasoning_withheld` /
   `model_reasoning_blocked_terms` / `model_reasoning_raw`），没说 `model_reasoning` 怎么办。
   我的选择：**`model_reasoning` 存守卫后的文本**，
   原文（若被拦下）存进 `model_reasoning_raw`。
   理由：`model_reasoning` 是「进了报告的那段」，存原文的话
   禁词会经由这个键留在落库的轨迹里 —— 报告不渲染轨迹，但轨迹是要落库的。
   **如果 Task 8/9 想读原文，它应该读 `model_reasoning_raw`。**
   这一条已写进代码注释。

5. **`model_reasoning_withheld` / `model_reasoning_blocked_terms` 我做成了恒在**
   （不在时是 `False` / `[]`），而不是「命中禁词时才有」。
   理由：下游（Task 8/9 渲染轨迹）读这两个键时不必先判键在不在。
   `model_reasoning_raw` 仍然是**命中禁词时才有** —— 它装的是原文，
   干净时没有「被拦下的原文」这回事。

6. **`accepted_detail` 的 `why` 取重复 `ev_code` 的第一条。**
   模型把同一条证据报两次时，`validate_citations` 只认第一条、
   第二条进「被否决」。所以 `accepted_detail` 的 `why` 也取第一条 ——
   两处口径一致。

7. **I1 有一个前提我验证过但值得写出来**：`apply_anchor_table` 只产出
   「满足 / 部分满足」，纯计算路径又会在 `matched` 为空时提前返回 ——
   所以 `build_missing` 的「简历未证明」分支**只有模型路径会走到**。
   这不是「碰巧没影响」，是结构上走不到。若将来纯计算路径改了
   （比如允许带证据但未证明），这个分支就会同时影响两条路径 ——
   届时 `_unproven_outcome` 与 `build_missing` 的文案仍要保持一致。

8. **I3 的 `pure_hit_count` 用 `evidences`（全部证据）算的，
   不是 `candidates`。** 纯计算路径的 `judge_requirement(requirement, evidences)`
   也是拿全部证据算的 —— 口径一致，两个数才可比。

---

## 七、遗留问题与担忧

1. **I3 只做了「留事实」，Task 7 派单里要写清那两件事。**
   修复单点名了：① 漏报不可观测（轨迹不记模型压根没报的信号）；
   ② 降级反而分更高（同一条证据，模型少报一项 → 模型路径「部分满足 2 分」，
   纯计算路径「满足 5 分」）。
   本单按要求**只**在轨迹里留了 `pure_hit_count` 这个事实，
   **Task 7 的派单还没写** —— 建议在 Task 7 开工前把这两条写进去，
   否则「模型少报一项 → 掉档 → 分数还比降级低」这条链在报告里没人看得懂。

2. **`trace` 又多了几个键。**
   现在模型路径的轨迹键有：`strict_hit` / `similar_recall` / `accepted` /
   `accepted_detail` / `rejected` / `dropped_signals` / `model_reasoning` /
   `model_reasoning_withheld` / `model_reasoning_blocked_terms` /
   `model_reasoning_raw` / `hit_signal_count` / `pure_hit_count` /
   `model_verdict` / `model_score` / `model_score_valid` / `canonical_state` /
   `canonical_score` / `agreed` / `judging_prompt_version` / `judging_note`。
   `search_trace` 是 JSON 列，没有 schema 约束，键多不会撑爆列 ——
   但 Task 8/9 若按固定 schema 读，要确认这些键不会覆盖同名键
   （这里全是 `trace.update` 覆盖，写进去的值是本单自己算的）。

3. **`JUDGING_PROMPT_VERSION` 从 v3 跳到 v4，但落库的 `prompt_ver` 字段
   （`persistence.PROMPT_VER`）是另一个值**（`v31-structuring-1`）。
   两者不是一回事 —— 一个是提示词版本，一个是落库的版本标记。
   `judging_prompt_version` 只在轨迹里，Task 8 若要在报告里显示
   「这一条是按哪版提示词判的」，得从轨迹里取。

4. **`sanitize_model_reasoning` 只挡了 `reasoning` 一处。**
   模型输出里还有 `why`（进轨迹的 `rejected[].why` / `accepted_detail[].why`）
   和 `verdict` / `score`（进轨迹，不进报告）。
   `why` 目前只进轨迹、不进用户可见的 `reason` ——
   但**如果 Task 8 把轨迹渲染给用户看，禁词就会从 `why` 漏出去**。
   **建议 Task 8 渲染轨迹前先过一遍 `sanitize_model_reasoning`**，
   或者本单就顺手把 `why` 也过一遍（我没做，因为修复单只点名了 `reasoning`）。

5. **禁词是纯字面匹配，挡不住同义改写。**
   模型写「你达不到这个水平」照样能进报告。
   PRD §文案规范列的是那五个词，本单照做 ——
   但这是一道**基于词表的守卫，不是语义守卫**。
   真要挡住同义改写需要另一个机制（模型自审 / 第二道模型），
   那是 PRD 范围之外的事。

6. **本单没有端到端跑过真模型。**
   `_StubLLM` 只验了调用契约。新的提示词（v4）要求模型「不写结论」，
   真模型是否照做、守卫生效比例有多高 —— 要等 Task 7/8 接上真客户端才知道。
   **提示词改了就可能有副作用**：模型可能因为「不写结论」而把 `reasoning`
   写得更短（甚至空），那 `reason` 就只剩系统摘要了 ——
   这不算错（系统摘要本来就够），但用户会看到「模型推理：」后面是空的。
   **Task 7 跑真模型时留意这一条。**
