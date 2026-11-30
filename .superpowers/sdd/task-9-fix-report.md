# Task 9 评审修复轮 —— 实现报告

修复单：`.superpowers/sdd/task-9-fix-brief.md`
base：`f9b0915`（Task 9 实现）+ `3af72a3`（前端降级标记）
复审结论：**Needs fixes** —— 一条 Important（I1）+ 四条 Minor（M1–M4），
外加 M5（前端两条新行为零用例 + Task 9.5 报告里一句不实）。

**这一轮只动降级阶梯与它的可观测性，不动判定逻辑。**
`judge_requirement_with_model` / `validate_citations` / `apply_anchor_table` /
`AcceptedEvidence` 的算法**一行未动**（见 §1 的文件清单）。

---

## 1. 改了什么（逐条对应修复单）

### I1（Important）—— 阶梯第①步把报告的**档位**也关掉了

**病因**：`band_enabled` **同时**驱动两件事 ——
`run_stability(..., band_enabled=)`（边界加采，省调用）与
`assign_band(...)` / `result.band_enabled`（报告给不给档位，用户看的东西）。
阶梯第①步写 `band_enabled = False` → **预算一紧，用户的档位标签直接消失**。
PRD 第 421 行只说「关闭边界加采」，没说撤档位。

**改法**（`backend/app/services/analysis.py`）：把两件事**分成两个变量**。

```python
        # 采样轮的边界加采开关 —— 与「报告要不要给档位」是**两件事**：
        # 预算紧的时候只该关加采（省调用），不该撤档位（那是用户看的东西）。
        sampling_band_enabled = band_enabled
```

- 阶梯第①步改成 `sampling_band_enabled = False`（**`band_enabled` 一字未动**）；
- 投影那一行改用它：`per_item = 4 if (sampling_band_enabled and band_thresholds) else 2`；
- `run_stability(..., band_enabled=sampling_band_enabled)`；
- `assign_band(...)` 与 `result.band_enabled` **继续用原来的 `band_enabled`** ✓。

### M1（Minor）—— 第③步的 `degraded = True` 没被独立钉住

**病因**：末尾的 `meter.over_budget` 分支也会写 `degraded`，把手滑测试兜住。

**改法**：加一条 **`meter.over_budget` 为假**的用例 ——
预算还够（`calls ≤ budget`）但**不够采样用**（`remaining < need`），
这时第③步是 `degraded` 的**唯一**来源。

**手法说明**：这条用例里 `run_stability` 被 `monkeypatch` 包了一层，
把 `round_judge_fn` 置成 `None` —— 否则采样轮会把 `calls` 推过 `budget`，
`over_budget` 为真，又把手滑测试兜住了（这正是复审实测到的那条假绿）。
被包的 `run_stability` **仍然是真跑**（不是桩），稳定性报告照常产出。

### M2（Minor）—— A4 的异常类型没有断言钉住

**病因**：生产代码 `except Exception` 一把兜，**不看异常类型** ——
把桩换成 `RuntimeError`，9 条用例照样全绿，「用真实类型」这条要求
**没有任何约束力**。

**改法**：让**异常类型本身成为可观测的事实** ——
失败说明（`_describe_failure` 的「短原因（异常类型）」）里带了类名，于是断言：

1. `notes` 里含 **`LLMTimeout`** 这个类名；
2. `notes` 里**不含** `RuntimeError`（真实客户端抛的就不是它）；
3. `not issubclass(LLMTimeout, RuntimeError)` —— 锁住那个事实本身。

第 1、2 条对「把桩换成 `RuntimeError」这个变异**都红**；
第 3 条是**常量事实锁**（不随桩变），它的作用是把「真实类型不是
`RuntimeError` 的子类」这句话写进可执行断言里，不让它只活在注释里。

### M3（Minor）—— 采样轮兜底**只进 notes、不逐条标记**

**病因**：采样轮里模型判定失败的那条，最终分数**可能来自纯计算那一轮**，
但它的 `search_trace` 仍写着 `judge_path="model"` → 前端不会打「降级」标记。
PRD 失败处理表第 338 行明写「**标注受影响的条目**」—— 主判定兜底标了，
采样轮兜底没标，漏了一半。

**改法**（**两个键，不混成一个**）：

| 键 | 含义 | 文案 |
| --- | --- | --- |
| `fallback_error` | 主判定兜底（**整条**退回纯计算） | 「模型判定失败，本条按规则匹配得出」（**已有，文案未改**） |
| `sampling_fallback_error` | 采样轮兜底（分数**可能**来自规则匹配那一轮） | 「采样轮有结论退回规则匹配」（**新键**） |

后端：`analysis.py` 新增 `_mark_sampling_fallback(judgements, req_code)`，
在 `round_judge_fn` 的 `except` 里调用 —— **合并**进原有的 `search_trace`，
所以 `judge_path` 仍是 `"model"`（这条本来就是模型判的）。

前端（`frontend/src/views/analysis/Report.vue`）：新增 `fallbackText(j)`，
**只读这两个键**，逐条标记与顶部告警的「已标注受影响的条目」半句都用它：

```ts
function fallbackText(j: any): string {
  const t = j?.search_trace
  if (!t) return ''
  return t.fallback_error || t.sampling_fallback_error || ''
}
```

**没有渲染整个 `search_trace`** —— 里面有 `model_reasoning_raw`，
可能含禁词；`accepted_detail[].why` 同理。逐条标记与告警半句都只经
`fallbackText` 这一个口。

### M4（Minor）—— 纯计算模式下阶梯仍然按 2×K 投影

**病因**：`PER_ITEM_MODEL_JUDGING=False` 时采样轮**一次模型都不会调**
（`round_judge_fn` 是 `None`）→ 按 2×K 投影预算是**假的** →
可能无谓地缩采样，甚至**误标 degraded**。

**改法**：阶梯**只在采样轮真的会调模型时才生效**，
判断条件用「采样回调是不是 None」（不是看全局开关 ——
`stability_enabled` 为假时同样不该触发）：

```python
        if meter is not None and round_judge_fn is not None:
```

**代码位置调整**：`round_judge_fn` 的定义**上移**到阶梯之前 ——
阶梯要用它做判断。（`sampling_notes` 一同上移。）

### M5（Minor）—— 前端两个新行为零用例；Task 9.5 报告里有一句不实

**改法**：

1. `frontend/tests/views/analysis/Report.spec.ts` 补 5 条用例
   （逐条清单见 `.superpowers/sdd/task-9.5-report.md` 的「更正」一节）；
2. `.superpowers/sdd/task-9.5-report.md` **追加**更正（**不删原文**）：
   「报告页没有组件测试」那句**是错的** —— 该文件存在且已测降级告警。
   顺带更正「只读 `fallback_error` 一个键」已过时（现为两个键）。

**CSS 那条本轮没管** —— `.judge-reason` 的 `white-space: pre-line`
在 jsdom 里测不出来（jsdom 不加载 SFC 的 `<style>`），
**留给 Task 11 的真机验收**。

---

## 2. 改动的文件清单

| 文件 | 改了什么 |
| --- | --- |
| `backend/app/services/analysis.py` | I1（拆两个开关）、M3（`sampling_fallback_error` + `_mark_sampling_fallback`）、M4（阶梯守卫）；`round_judge_fn` 上移 |
| `backend/tests/test_pipeline.py` | I1 / M1 / M2 / M3 / M4 共 5 条新用例 |
| `frontend/src/views/analysis/Report.vue` | M3（读两个键）+ M5（`fallbackText`） |
| `frontend/tests/views/analysis/Report.spec.ts` | M5 的 5 条新用例 |
| `.superpowers/sdd/task-9.5-report.md` | M5 的追加更正 |
| `.superpowers/sdd/task-9-fix-report.md` | 本报告（新建） |
| `.superpowers/sdd/task-9-report.md` | 追加「## 评审修复轮」 |

**没有动**：`judging.py` / `model_judging.py` / `stability.py` / `persistence.py` /
`api/v1/analysis.py` / `backend/exp/` / `docs/` / `.superpowers/sdd/progress.md`
（那是别人的地盘）。`backend/tests/test_prd_acceptance.py` 未改 —— 本轮没有触及它。

---

## 3. 测试结果

| 档 | 命令 | 结果 |
| --- | --- | --- |
| 后端全量 | `cd backend && .venv/Scripts/python.exe -m pytest -q` | **535 passed**, 6 warnings, 7.84s |
| 前端全量 | `cd frontend && npx vitest run` | **6 files / 40 tests passed**, 7.93s |
| 类型检查 | `cd frontend && npx vue-tsc --noEmit` | **无输出（0 错误）** |

**基线对比**：本轮开工前的后端全量是 **530 passed**，
本轮新增 5 条后端用例 → **535 passed**；
前端基线 35 条 → 本轮新增 5 条 → **40 条**。

> 注：本仓库另有会话在同时改动，条数以当场跑出来的为准。

---

## 4. TDD 证据

### RED（先写测试，后改实现）

后端 —— 先写 5 条新用例，跑：

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_pipeline.py -q \
  -k "real_exception_type or sampling_fallback_is_marked or step_one_keeps or step_three_degrades or ladder_is_skipped"
```

关键失败输出：

```
FAILED tests/test_pipeline.py::TestPerItemModelJudging::test_sampling_fallback_is_marked_with_its_own_key
FAILED tests/test_pipeline.py::TestDegradationLadder::test_step_one_keeps_the_report_band
FAILED tests/test_pipeline.py::TestDegradationLadder::test_ladder_is_skipped_when_sampling_will_not_call_the_model
3 failed, 2 passed, 49 deselected, 1 warning in 2.28s
```

其中 I1 那条的失败点：

```
>       assert r.band_enabled is True, \
E       assert False is True
```

M4 那条的失败点：

```
>       assert set(seen["sampled_codes"]) == full, \
E       assert {'R01', 'R03'} == {'R01', 'R03', 'R04'}
```

前端 —— 先写 5 条新用例，跑：

```
cd frontend && npx vitest run tests/views/analysis/Report.spec.ts
```

```
 FAIL  tests/views/analysis/Report.spec.ts > 报告页降级标记 > 采样轮兜底的条目也应标出降级
AssertionError: expected '...' to contain '降级：采样轮有结论退回规则匹配'

 FAIL  tests/views/analysis/Report.spec.ts > 报告页降级标记 > 有被标记的条目时顶部告警应说明已标注
AssertionError: expected '...' to contain '已标注受影响的条目'

 Tests  2 failed | 14 passed (16)
```

> M1 与 M2 两条在 RED 阶段是**绿的** —— 这不是漏写：
> M1 是「把第③步的 degraded 独立钉住」（现状本来就绿，
> 它的验收标准是**变异检查**：删掉那行必须红）；
> M2 的「异常类名进 notes」在现状里**已经**成立
> （`_describe_failure` 本来就带类型名），
> 缺的是**断言** —— 它的验收标准同样是变异检查（把异常换成
> `RuntimeError` 必须红）。这两条在 §5 里有完整的变异证据。

### GREEN（改完实现）

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_pipeline.py -q
→ 54 passed, 1 warning in 3.15s

cd frontend && npx vitest run tests/views/analysis/Report.spec.ts
→ Test Files 1 passed (1) / Tests 16 passed (16)
```

全量：

```
cd backend && .venv/Scripts/python.exe -m pytest -q
→ 535 passed, 6 warnings in 7.84s

cd frontend && npx vitest run
→ Test Files 6 passed (6) / Tests 40 passed (40)

cd frontend && npx vue-tsc --noEmit
→ 无输出
```

---

## 5. 变异检查证据

**手法**：改坏被某条用例盯的那一处 → 跑那条用例 → 必须红 →
改回 → 必须绿。每一处都用 `cp` 备份原文件、跑完原样还原
（还原后跑全量确认 535 / 40 / tsc 0）。

### 变异 1（I1）—— 把两个变量又合回一个

改坏：`sampling_band_enabled = False` → `band_enabled = False`；
`per_item` 与 `run_stability` 的实参也一并改回 `band_enabled`
（= 合回一个变量，等价于修复前的代码）。

```
$ ...pytest -k "step_one_keeps"
>       assert r.band_enabled is True, \
E       assert False is True
FAILED tests/test_pipeline.py::TestDegradationLadder::test_step_one_keeps_the_report_band
1 failed, 53 deselected
```

改回：

```
$ ...pytest -k "step_one"
2 passed, 52 deselected
```

### 变异 2（M1）—— 删掉第③步的 `result.degraded = True`

改坏：删掉阶梯第③步里的 `result.degraded = True    # ③` 那一行。

```
$ ...pytest -k "step_three_degrades"
        assert llm.meter.over_budget is False, \
        assert llm.meter.calls <= llm.meter.budget
>       assert r.degraded is True, \
E       AssertionError: 阶梯第 ③ 步必须标降级
E       assert False is True
FAILED tests/test_pipeline.py::TestDegradationLadder::test_step_three_degrades_without_over_budget
1 failed, 53 deselected
```

**关键**：前两条断言（`over_budget is False`、`calls <= budget`）**都过了** ——
证明这条用例真的在测第③步，不是被末尾的 `over_budget` 分支兜住。

改回：还原文件 → 全量 535 passed ✓

### 变异 3（M2）—— 把用例的异常换成 `RuntimeError`

改坏：`BrokenJudgingLLM` 里 `raise LLMTimeout("模型超时")`
→ `raise RuntimeError("模型超时")`。

```
$ ...pytest -k "real_exception_type"
E       AssertionError: 失败说明里要带异常类名，否则「用真实类型」这条要求没有约束力
E       assert False
E        +  where False = any(<generator object ...>)
FAILED tests/test_pipeline.py::TestPerItemModelJudging::test_failure_notes_carry_the_real_exception_type
1 failed, 53 deselected
```

第二条断言（`notes` 里不该出现 `RuntimeError`）**也红** —— 单独验过：

```
$ ...python -c "...跑一遍 BrokenJudgingLLM 打印 notes..."
assert2 (no RuntimeError in notes) -> False
```

改回：还原文件 → 全量 535 passed ✓

### 变异 4（M3）—— 删掉 `sampling_fallback_error`

改坏：删掉 `round_judge_fn` 的 `except` 里的
`_mark_sampling_fallback(judgements, r.req_code)` 那一行。

```
$ ...pytest -k "sampling_fallback_is_marked"
E       AssertionError: 采样轮兜底的那条要带 sampling_fallback_error
E       assert []
FAILED tests/test_pipeline.py::TestPerItemModelJudging::test_sampling_fallback_is_marked_with_its_own_key
1 failed, 53 deselected
```

改回：还原文件 → 全量 535 passed ✓

### 变异 5（M4）—— 去掉「采样回调为 None 就不触发」的判断

改坏：`if meter is not None and round_judge_fn is not None:`
→ `if meter is not None:`。

```
$ ...pytest -k "ladder_is_skipped"
>       assert set(seen["sampled_codes"]) == full, \
E       assert {'R01', 'R03'} == {'R01', 'R03', 'R04'}
E         Extra items in the right set: 'R04'
FAILED tests/test_pipeline.py::TestDegradationLadder::test_ladder_is_skipped_when_sampling_will_not_call_the_model
1 failed, 53 deselected
```

改回：还原文件 → 全量 535 passed ✓

### 变异 6a（M5 前端）—— 让标记无条件显示

改坏：`<p v-if="fallbackText(j)" class="judge-fallback">`
→ `<p v-if="j" class="judge-fallback">`。

```
$ npx vitest run tests/views/analysis/Report.spec.ts
 × 没有被标记的条目时不应出现降级标记
AssertionError: expected '...' not to contain '降级：'
 Tests  1 failed | 15 passed (16)
```

改回 → 16 passed ✓

### 变异 6b（M5 前端）—— 让告警半句无条件显示

改坏：`return hasMarked ? \`${head}，已标注受影响的条目。\` : \`${head}。\``
→ `return \`${head}，已标注受影响的条目。\``。

```
$ npx vitest run tests/views/analysis/Report.spec.ts
 × 没有被标记的条目时顶部告警不该说已标注
AssertionError: expected '...' not to contain '已标注受影响的条目'
 Tests  1 failed | 15 passed (16)
```

改回 → 16 passed ✓

### 变异 7（额外自查，M5 前端）—— 前端只读 `fallback_error`

改坏：`return t.fallback_error || t.sampling_fallback_error || ''`
→ `return t.fallback_error || ''`。

```
$ npx vitest run tests/views/analysis/Report.spec.ts
 × 采样轮兜底的条目也应标出降级
AssertionError: expected '...' to contain '降级：采样轮有结论退回规则匹配'
 × 有被标记的条目时顶部告警应说明已标注
AssertionError: expected '...' to contain '已标注受影响的条目'
 Tests  2 failed | 14 passed (16)
```

**这条是额外做的**（修复单没点名）——
它证明「前端读第二个键」这件事**真的被钉住了**，
不是靠后端那条 `sampling_fallback_error` 的用例顺带覆盖。

改回 → 16 passed ✓，全量 40 passed ✓，`vue-tsc --noEmit` 0 错误 ✓

---

## 6. 自审发现

1. **`band_enabled` 拆成两个变量后，`must_floor_anomaly` 那条路径仍然正确** ——
   它在第 3 步就把 `band_enabled` 置 False（锚定集没达标，不出档位），
   `sampling_band_enabled = band_enabled` 在阶梯之前取值 → **继承**了那个 False，
   采样轮的边界加采也一并关掉 —— 与修复前的行为一致 ✓
   （`must_floor_anomaly` 是「锚定集没达标」，那时**本来就不该**加采）。

2. **`run_stability` 拿到的 `band_enabled` 语义没变** ——
   阶梯触发时它是 False（不扩展采样），不触发时它是 `band_enabled`（与修复前一致）。
   `stability.py` **一行未动** ✓

3. **`round_judge_fn` 上移会不会改变行为？** ——
   它的定义不依赖阶梯的任何结果（只依赖 `llm` / `settings` / `sampling_notes`），
   上移是纯位置调整 ✓。上移的**唯一目的**是让阶梯能判断
   「采样回调是不是 None」。

4. **`_mark_sampling_fallback` 合并进原有 `search_trace`** ——
   所以采样兜底那条的 `judge_path` 仍是 `"model"`（它本来就是模型判的），
   **不会**被误写成 `pure_fallback`；M3 的用例专门断言了这一点 ✓

5. **`sampling_notes` 的 5 条上限不影响标记** ——
   标记在 `if len(sampling_notes) < 5` **之外**调用，
   所以第 6 条起的兜底**仍然会被逐条标记**（只有 notes 封顶）✓
   （这正是原代码里 notes 与标记分离的意思。）

6. **前端 `fallbackText` 的返回类型** —— `t.fallback_error` 在 `search_trace` 里
   是 `Record<string, any>`，所以返回 `any`；函数签名写的是 `string`。
   `vue-tsc --noEmit` **0 错误**（`any` 可赋给 `string`），
   但严格模式下这算一处宽松处 —— 已知的既有风格（`search_trace` 本来就是
   `Record<string, any>`），不额外收紧。

7. **没有渲染整个 `search_trace`** —— 逐条标记与告警半句**都只经
   `fallbackText` 这一个口**，它只读两个键。`model_reasoning_raw` /
   `accepted_detail[].why` 不会出现在页面上 ✓

8. **`task-9.5-report.md` 的更正没删原文** ——
   原文「且报告页没有组件测试」**保留在第 89–90 行**，
   更正**追加在文末**的「## 更正（Task 9 评审修复轮追加，2026-12-01）」一节，
   留痕能看出改过 ✓

9. **`judging.py` / `model_judging.py` / `stability.py` / `persistence.py` /
   `api/v1/analysis.py` 一行未动** —— 用 `git diff --stat` 核过 ✓

---

## 7. 遗留问题与担忧

1. **M1 那条用例用了 `monkeypatch` 包 `run_stability`** ——
   包的是真函数（只把 `round_judge_fn` 置 None），不是桩。
   它的代价是：**这条用例不再覆盖真实采样轮**。
   我确认过这是**数学上无法避免**的：第③步触发意味着
   `remaining < 2 × must数`，而采样轮随后必然要发
   `2 × must数` 次模型调用 → 最终 `calls` 必然 > `budget` →
   `over_budget` 必然为真 → **末尾分支永远会兜住第③步**。
   换句话说，「`over_budget` 为假且第③步触发」在真实采样轮下**不可达**。
   所以隔离是必须的，不是偷懒。

2. **M4 改完之后，纯计算模式（`PER_ITEM_MODEL_JUDGING=False`）下
   阶梯完全不发** —— 这是对的（采样轮不调模型，缩采样没意义），
   但要注意：那个模式下**没有稳定性降级的保护网**了。
   不过那个模式的采样轮本来就是纯计算，采样只是重排顺序取中位数 ——
   不调模型就没有成本压力，阶梯本就不该管。**判断上认为无风险。**

3. **`sampling_fallback_error` 这个新键没有下游消费者** ——
   前端已读（`fallbackText`），但**落库 / 报告快照的 schema**
   （`persistence.py`）那边 `search_trace` 是整列 JSON，**不需要改** ✓
   （已核对：`persistence.py` 属于「不要动」的地盘，本轮没碰，
   也没发现它对 `search_trace` 的键有白名单。）

4. **`notes` 里采样轮的兜底说明**仍**不带异常类名** ——
   主判定路径的 notes 带（`_describe_failure`），采样轮的不带
   （文案是「采样轮第 Rxx 条退回规则匹配」）。
   修复单 M2 只要求主判定路径；采样轮那边要不要加类名，
   属于**下一轮**的可选项 —— 现在没加，避免超范围改文案。

5. **CSS 那条（`.judge-reason` 的 `white-space: pre-line`）仍未验** ——
   jsdom 测不出来，按修复单要求**留给 Task 11 的真机验收** ✓

6. **本仓库另有会话在同时改动** —— 本报告里的条数（535 / 40）是
   本轮当场跑出来的；提交时若数字变了，以**提交那一刻**跑出来的为准。
