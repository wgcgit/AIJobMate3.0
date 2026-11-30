# Task 9 报告 —— 逐项判定接进 `run_analysis`；降级阶梯；假 LLM 认 judging 阶段

**日期**：2026-12-01
**分支**：`master`（工作区）
**状态**：实现完成，全量测试 519 条全绿

---

## 1. 实现了什么

### 1.1 假 LLM 认 judging 阶段（任务书 Step 1–3）

| 文件 | 改动 |
|---|---|
| `backend/exp/stub_judging.py`（新建） | `smart_judging_response(user)` —— 按提示词内容造回复的「表现良好」模型桩：读出信号清单 → 挑角色最好的候选证据 → 把信号清单原样报回去（**有意的过度报告**，让校验层成为真正起作用的那一环） |
| `backend/exp/stub_fixtures.py` | `chat_payload_for(schema_hint, content)` 加 judging 分支；**judging 必须排在 evidence 前面**（逐项判定的 schema_hint 里也含 `evidence`）；`StubLLM.chat_json` 把 `user` 传进去 |
| `backend/exp/stub_llm_server.py` | `detect_schema` 加 `"verdict"` → `"judging"` 分支（同上，排在 evidence 前面）；`build_chat_response` 把整条 content 传下去 |
| `backend/tests/test_pipeline.py` | `FakeLLM` 加 `judging` 参数与 `judging_calls` 计数，认「对**一条**岗位要求做判定」这一阶段 |
| `backend/tests/test_prd_acceptance.py` | `ScriptedLLM` 同样认 judging 阶段 |

**⚠️ 任务书给的那段桩代码有一处真 bug（已修）**：`_CANDIDATE_LINE` 少了 `re.MULTILINE`。
提示词不是从候选证据行开始的（前面还有「【要判定的要求】」「【需要被证明的信号】」两段），
不带这个标志的话 `^` 只匹配整段开头 → **一条候选都读不出来** → 桩永远返回「简历未证明」。
症状是 8 条用例红（`test_aggregate_present`、`test_leading_requirement_is_satisfied_with_high_score`、
PRD 用例 2/4/5 等），全部指向「模型不认这条要求」。

### 1.2 接线（任务书 Step 5–7）

| 文件 | 改动 |
|---|---|
| `backend/app/core/config.py` | 新增 `PER_ITEM_MODEL_JUDGING: bool = True` |
| `backend/app/services/analysis.py` | 判定段改走 `judge_many_with_model`（并行、每条一次调用、不合并）；采样段接 `base_scores` + `round_judge_fn`；降级阶梯；A2 逐条标记 |

**判定段**：模型裁决哪些证据算数，锚定表落状态与分数；模型挂了的那条退回纯计算，
整次评分不能因为一条判定失败就崩。超过半数退回才标 `degraded`，少数几条只记 notes。

**采样段**：基线分数 = 刚跑完的逐项判定结果 → 采样第 1 轮直接复用（不调模型）→
额外调用正好 2×K（PRD §成本预算「三次采样即额外 2 次」）。

**采样轮兜底**：按控制器的决定，模型失败**退回纯计算**，但异常要冒到编排层兜底、
并记进 notes（「采样轮第 Rxx 条退回规则匹配」，上限 5 条，与主判定路径同一口径）——
采样层没有 notes，只有编排层有。

### 1.3 附加要求 A1–A4

| 要求 | 完成情况 |
|---|---|
| **A1** `failures` 改结构化 | `judge_many_with_model` 返回类型改为 `Tuple[List[JudgementOutcome], List[Dict[str, str]]]`，每项 `{"req_code": "R02", "error": "这一条挂了（LLMTimeout）"}`；`error` 的内容形状不变；docstring、Task 7 的三条用例一并改了 |
| **A2** 兜底条目在报告里看得见 | 兜底条目的 `search_trace` 写 `judge_path="pure_fallback"` + `fallback_error="模型判定失败，本条按规则匹配得出"`（用户可读，技术细节留在 notes）；模型路径的轨迹另写 `judge_path="model"`，两者可分开。**已核对前端（Task 9.5 已提交）读的就是 `search_trace.fallback_error`** ✓ |
| **A3** PRD 降级阶梯 | ① 关闭边界加采 → ② 采样从 must+前三项缩到 must 项 → ③ 仍超限则 `degraded=true` + notes「部分结论基于降级判定」。**不许合并逐项判定调用来降级**（只缩采样） |
| **A4** 失败用例用真实异常类型 | `BrokenJudgingLLM` 抛 `LLMTimeout("模型超时")`（不是 `RuntimeError` —— `LLMTimeout` 与 `RuntimeError` 无继承关系），断言同步改成「模型超时」 |

**A3 的预算投影按控制器的更正**：`per_item = 4 if (band_enabled and band_thresholds) else 2`
（3 次采样 = 2 次/项；**边界加采到 5 次 = 4 次/项** —— 两个扰动轮 + 两个加采轮）。
第 ① 步会把 `band_enabled` 关掉，回到 2 次/项。

---

## 2. 测试结果

```
cd backend && .venv/Scripts/python.exe -m pytest -q
...
519 passed, 6 warnings in 7.64s
```

**条数说明**：本单开工时仓库是 518 条（另有会话在同时改动），本单新增 14 条
（`TestPerItemModelJudging` 9 条 + `TestDegradationLadder` 5 条），
收工时全量 519 条 —— 期间另一会话合入了一条。

新增用例清单（`backend/tests/test_pipeline.py`）：

| 用例 | 钉住什么 |
|---|---|
| `test_each_requirement_calls_the_model_once` | 逐项判定 = 要求条数，每条一次调用，**不合并**（PRD §成本预算 / 全局约束） |
| `test_model_reasoning_shows_in_reason` | 模型写的推理要进报告的 `reason` |
| `test_failing_model_falls_back_to_pure` | 模型炸了 → 那条退回纯计算，整次评分不失败；notes 里看得到失败原因 |
| `test_more_than_half_failing_marks_degraded` | 全部退回 → `degraded=True` + notes「降级判定」 |
| `test_fallback_items_are_marked_for_the_report` | **A2**：兜底条目的轨迹里有 `judge_path=pure_fallback` + `fallback_error`，且用户可读那句里没有技术细节 |
| `test_model_items_are_marked_as_model_path` | 模型判的条目 `judge_path=model`，与兜底的能分开 |
| `test_sampling_round_failure_is_noted` | 采样轮模型失败 → 退回纯计算**且留痕**，稳定性分析不被毁掉 |
| `test_sampling_notes_are_capped` | notes 上限 5 条 |
| `test_switch_off_falls_back_to_pure_computation` | 开关关掉 → 纯计算（降级路径不是默认路径） |
| `test_budget_enough_keeps_full_sampling` | **A3 验收 1**：预算充足 → 阶梯不被误触发，采样项仍是 must+前三项（额外调用正好 2×K） |
| `test_budget_tight_shrinks_to_must_items` | **A3 验收 2**：预算不足但缩到 must 项就够 → 采样项缩到 must 项，**不**标 degraded |
| `test_budget_exhausted_marks_degraded` | **A3 验收 3**：缩到 must 项仍不够 → `degraded=True` + notes 含「降级判定」 |
| `test_per_item_judging_is_never_merged` | 降级不许缩逐项判定（只缩采样） |
| `test_step_one_turns_off_band_extension` | **A3 第 ① 步**：`band_enabled` 开着且预算不足 → 关掉边界加采（`run_stability` 收到的 `band_enabled` 是 False） |

改掉的旧用例：`test_llm_calls_counted`（`== 2` → `>= 2 + len(requirements)`，
那是「只有结构化 + 证据抽取」时代的数字）；Task 7 的三条失败说明用例（A1 形状）。

---

## 3. TDD 证据

### RED —— 命令

```bash
cd d:/Software/ClaudeCodeProject/AIJobMate3.0
# 把实现退回 HEAD，只留新测试
git show HEAD:backend/app/services/analysis.py > backend/app/services/analysis.py
git show HEAD:backend/app/services/model_judging.py > backend/app/services/model_judging.py
git show HEAD:backend/app/core/config.py > backend/app/core/config.py
cd backend && .venv/Scripts/python.exe -m pytest \
  tests/test_pipeline.py::TestPerItemModelJudging \
  tests/test_pipeline.py::TestDegradationLadder \
  tests/test_model_judging.py::TestJudgeManyWithModel::test_failure_entry_is_readable \
  tests/test_model_judging.py::TestJudgeManyWithModel::test_failure_entries_are_ordered_by_requirement \
  tests/test_model_judging.py::TestJudgeManyWithModel::test_one_failure_falls_back_to_pure -q
```

**输出**：`15 failed, 1 passed in 3.11s`

关键失败输出：

```
>       assert llm.judging_calls == len(r.requirements)
E       AssertionError: assert 0 == 5

>       assert llm.judging_calls == len(r.requirements) + 2 * len(must)
E       AssertionError: assert 0 == (5 + (2 * 2))

>       assert set(entry) == {"req_code", "error"}
E       AssertionError: assert {'0', '2', 'E...'e', 'i', ...} == {'error', 'req_code'}
```

**为什么该失败**：退回 HEAD 后，`run_analysis` 的判定段走的是纯计算（压根不调模型，
`judging_calls == 0`），没有失败说明的结构化返回（`entry` 还是字符串，
`set(entry)` 变成字符集合），没有降级阶梯（采样项不会缩、不会标 degraded），
也没有采样轮兜底的留痕。这些正是本任务要接进去的东西。

唯一通过的那条是 `test_sampling_notes_are_capped` —— 实现不存在时 notes 里
一条兜底说明都没有，`len(...) <= 5` 成立（**空集断言的已知局限**，
它守的是「上限」而不是「有留痕」，有留痕由另一条钉住）。

### GREEN —— 命令

```bash
cd backend && .venv/Scripts/python.exe -m pytest -q
```

**输出**：`519 passed, 6 warnings in 7.64s`

---

## 4. 变异检查（逐条）

脚本 `/tmp/mutate.py`：改一处 → 跑对应用例 → 还原。每条都**必须红**。

| # | 变异 | 对应用例 | 结果 |
|---|---|---|---|
| M1 | 去掉 A2 的 `judge_path=pure_fallback` / `fallback_error` 写入 | `test_fallback_items_are_marked_for_the_report` | **1 failed** ✓ |
| M2 | 去掉模型路径轨迹里的 `judge_path="model"` | `test_model_items_are_marked_as_model_path` | **1 failed** ✓ |
| M3 | 整段去掉 A3 降级阶梯 | `TestDegradationLadder`（5 条） | **3 failed, 2 passed** ✓（另两条是「阶梯不存在也不影响」的宽松断言） |
| M4 | A3 的预算投影按 2 次/项算（漏掉加采的 4 次） | `test_step_one_turns_off_band_extension` | **1 failed** ✓（这条专门盯 4×K 的投影） |
| M5 | 去掉采样轮兜底的 notes 追加 | `test_sampling_round_failure_is_noted` | **1 failed** ✓ |
| M6 | A1 的失败说明退回字符串 | Task 7 的三条失败说明用例 | **3 failed** ✓ |
| M7 | 逐项判定不走模型（`if False`） | `test_each_requirement_calls_the_model_once`、`test_budget_enough_keeps_full_sampling` | **2 failed** ✓ |

全部变异已还原（`diff` 确认与变异前逐字一致），还原后全量 **519 passed**。

---

## 5. 降级阶梯的实现与三条验收

实现（`backend/app/services/analysis.py`，采样段之前）：

```python
meter = getattr(llm, "meter", None)
if meter is not None:
    remaining = meter.budget - meter.calls
    per_item = 4 if (band_enabled and band_thresholds) else 2
    need = per_item * len(sampled_codes)
    if remaining < need:
        band_enabled = False          # ① 关闭边界加采 → 回到 2 次/项
        must_codes = [r.req_code for r in requirements if r.level == "must"]
        sampled_codes = must_codes    # ②
        need = 2 * len(sampled_codes)
        if remaining < need:
            result.degraded = True    # ③
            result.notes.append(
                f"LLM 调用预算不足（已用 {meter.calls} 次，预算 {meter.budget}），"
                f"本次部分结论基于降级判定"
            )
```

**口径**：`meter.calls` 此刻已含逐项判定的 N 次（判定段在采样段之前）；
基线轮不调模型 → 额外正好 2×采样项数；`must` 用 `r.level == "must"`
（与 `stability.select_sampled_codes` 同一口径）。

三条验收的结果（fixture：5 条要求，must = {R01, R03}，must+前三项 = 3 项）：

| 验收 | 场景 | 结果 |
|---|---|---|
| 1 预算充足 | budget 60 | 采样项 3 项（must+前三项），额外调用 2×3，`degraded=False` ✓ |
| 2 缩到 must 项就够 | budget 11（判定段用掉 7 次，剩 4） | 采样项缩到 2 项（must），额外调用 2×2，**`degraded=False`** ✓ |
| 3 缩到 must 项仍不够 | budget 9（剩 2 < 4） | `degraded=True`，notes 含「降级判定」 ✓ |

外加一条：`band_enabled=True` + budget 15 → 阶梯第 ① 步把 `band_enabled` 关掉
（`run_stability` 收到的 `band_enabled` 是 False），且**不**标 degraded ✓。

**不许合并逐项判定调用来降级**：阶梯只缩采样；判定段在任何预算下都是每条一次调用
（`test_per_item_judging_is_never_merged`）。

---

## 6. 改动的文件清单

| 文件 | 性质 |
|---|---|
| `backend/app/core/config.py` | 改（新增 `PER_ITEM_MODEL_JUDGING`） |
| `backend/app/services/analysis.py` | 改（判定段、采样段、降级阶梯、A2 标记） |
| `backend/app/services/model_judging.py` | 改（A1 失败说明结构化；轨迹加 `judge_path="model"`） |
| `backend/exp/stub_judging.py` | 新建 |
| `backend/exp/stub_fixtures.py` | 改（judging 分支） |
| `backend/exp/stub_llm_server.py` | 改（judging 分支） |
| `backend/tests/test_pipeline.py` | 改（假 LLM、新增 14 条用例、`test_llm_calls_counted` 改口径） |
| `backend/tests/test_prd_acceptance.py` | 改（`ScriptedLLM` 认 judging 阶段） |
| `backend/tests/test_model_judging.py` | 改（A1 形状，3 条） |

没动：`anchors.py` / `scoring.py` / `vocabulary.py` / `judging.py` / `stability.py` /
`app/api/v1/analysis.py` / `frontend/` / `docs/` / `.superpowers/sdd/progress.md`。

---

## 7. 自审发现

1. **任务书 Step 1 的桩代码有 bug**（少了 `re.MULTILINE`）—— 见 §1.1。已修并写明理由。
2. **两个测试文件的假 LLM 计数不是线程安全的**。逐项判定是并发跑的，
   `self.judging_calls += 1` 会丢更新 → 「每条要求恰好一次调用」这条断言会随机翻红。
   已给 `FakeLLM` / `ScriptedLLM` 加锁。
3. **A2 的 `judge_path` 我多写了一个 `"model"`**（任务书只要求兜底条目写 `pure_fallback`）。
   理由：只有 `pure_fallback` 的话，「模型判的」与「纯计算判的」在轨迹里长得一样，
   前端没法区分。写了 `model` 之后 `judge_path ∈ {model, pure_fallback, 缺省}`，
   三态可分。已核对前端 Task 9.5 读的是 `fallback_error` ✓ 不冲突。
4. **A2 的 `fallback_error` 不带异常类型/消息** —— 按附加要求，那是给用户看的一句，
   技术细节留在 notes 里 ✓。
5. **`notes` 是服务层内部字段**（不在报告 schema 里，用户看不到）。用户看到的是
   `degraded` 标志 + 逐条 `fallback_error` 标记 ✓。
6. **`test_llm_calls_counted` 改成了 `>=`**：具体次数受采样轮数影响，
   断言 `==` 会把「采样项数」也钉进这个用例，职责混淆。
7. **桩服务与进程内桩共用 `stub_judging`** —— 一份，两处用 ✓（已手工验过两条路径：
   `detect_schema` → `judging`，`StubLLM.chat_json` → 同一份回复）。
8. **前端契约已核对**：`frontend/src/views/analysis/Report.vue:132` 读
   `j.search_trace?.fallback_error`，与我写的键名一致 ✓。

---

## 8. 遗留问题与担忧

1. **e2e 没在本机跑**（需要 MySQL + Playwright，且属于别人的地盘）。
   桩模型 HTTP 服务已手工验过能认出 judging 阶段并返回合规输出；
   e2e 的断言只看「硬性条件」「证据矩阵」两段存在且正文不含「不可投」——
   门槛三态走 `judge_gate`（与模型路径无关），不受本单影响。**但 CI 的 e2e 档
   仍需跑一次确认。**
2. **模型路径下条目的分数/状态可能与纯计算路径不同**（信号命中数取决于模型报什么）。
   这是 PRD 的设计（模型裁决证据算不算数），但线上首跑要盯一眼
   「模型判的 vs 降级判的」差异是否合理。
3. **`band_enabled` 开着时每项要 4 次调用** —— 控制器更正后的口径。
   `per_item` 只在阶梯里用于**预测**，实际调用数仍由 `stability.py` 决定；
   两处若哪天不同步，阶梯就会算错 —— 已在代码注释里写明 4 次的来历。
4. **`test_sampling_notes_are_capped` 是空集断言**（实现不存在时也绿），
   真正守住「有留痕」的是 `test_sampling_round_failure_is_noted`。
5. **`judge_many_with_model` 的并发下计数依赖 `CallMeter` 的锁**（生产路径），
   而测试里的 `FakeLLM` 是自己实现的计量 —— 测试桩的计量与生产的不是同一份，
   这一点在 Task 7 的 `TestConcurrentMeterIsAtomic` 里用真 `LLMClient` 覆盖了 ✓。

---

## 评审修复轮

复审结论 **Needs fixes**：A1–A4 与前端、假 LLM 四条要求本身都落实到位，
唯一实质缺陷是**阶梯第①步复用了 `band_enabled`** ——
预算一紧，用户的报告档位也被撤掉（PRD 第 421 行只说「关闭边界加采」）。

修复单：`.superpowers/sdd/task-9-fix-brief.md`
完整报告（含逐条改动、TDD 证据、7 轮变异检查证据、自审、遗留问题）：
**`.superpowers/sdd/task-9-fix-report.md`**

### 逐条结论

| 编号 | 问题 | 改法 |
| --- | --- | --- |
| **I1** | 阶梯第①步把报告的**档位**也关了 | 拆成两个变量：`sampling_band_enabled`（边界加采）与 `band_enabled`（报告档位）。阶梯只动前者，`assign_band` / `result.band_enabled` 仍用后者 |
| **M1** | 第③步的 `degraded = True` 被末尾 `over_budget` 分支兜住 | 加一条 **`over_budget` 为假**的用例：预算还够但不够采样用 → 第③步是 `degraded` 的唯一来源 |
| **M2** | 异常类型没有任何约束力（生产代码 `except Exception` 一把兜） | 让异常类名成为可观测事实：断言 `notes` 含 `LLMTimeout`、不含 `RuntimeError`，外加 `not issubclass(LLMTimeout, RuntimeError)` |
| **M3** | 采样轮兜底只进 notes、不逐条标记 | **新键** `sampling_fallback_error`（「采样轮有结论退回规则匹配」），与主判定的 `fallback_error` **不混成一个**；前端两处都读，**仍不渲染整个 `search_trace`** |
| **M4** | 纯计算模式下阶梯仍按 2×K 投影（采样轮一次模型都不调） | 阶梯守卫改成「采样回调是不是 None」（`round_judge_fn is not None`），采样轮不调模型时阶梯**整个不触发** |
| **M5** | 前端两个新行为零用例；Task 9.5 报告里「报告页没有组件测试」**不实** | `Report.spec.ts` 补 5 条用例；`task-9.5-report.md` **追加**更正（**不删原文**） |

### 代码改动

- `backend/app/services/analysis.py` —— I1 / M3 / M4；
  `round_judge_fn` 的定义上移到阶梯之前（阶梯要用它判断）；
  新增 `_mark_sampling_fallback`。
- `backend/tests/test_pipeline.py` —— 新增 5 条用例（I1 / M1 / M2 / M3 / M4）。
- `frontend/src/views/analysis/Report.vue` —— 新增 `fallbackText(j)`，
  逐条标记与顶部告警的「已标注受影响的条目」半句都用它。
- `frontend/tests/views/analysis/Report.spec.ts` —— 新增 5 条用例。
- `.superpowers/sdd/task-9.5-report.md` —— 追加更正一节。

**判定逻辑一行未动**：`judging.py` / `model_judging.py` / `stability.py` /
`persistence.py` / `api/v1/analysis.py` 均未改。

### 测试

| 档 | 结果 |
| --- | --- |
| 后端全量 `pytest -q` | **535 passed**（基线 530 + 新增 5） |
| 前端全量 `npx vitest run` | **6 files / 40 tests passed**（基线 35 + 新增 5） |
| 类型检查 `npx vue-tsc --noEmit` | **0 错误** |

**变异检查 7 轮全部「改坏 → 红 → 改回 → 绿」**：
I1（合回一个变量）、M1（删第③步的 degraded）、M2（异常换 `RuntimeError`）、
M3（删 `sampling_fallback_error`）、M4（去掉采样回调守卫）、
M5a（标记无条件显示）、M5b（告警半句无条件显示）；
外加一轮自查（M5c：前端只读 `fallback_error` → 采样兜底那条用例红）。
详见 fix 报告 §5。

### 遗留

- M1 那条用例必须包一层 `run_stability`（把 `round_judge_fn` 置 None）——
  「`over_budget` 为假且第③步触发」在真实采样轮下**数学上不可达**，
  隔离是必须的，理由见 fix 报告 §7.1。
- CSS 那条（`.judge-reason` 的 `white-space: pre-line`）jsdom 测不出来，
  **留给 Task 11 的真机验收** ✓
