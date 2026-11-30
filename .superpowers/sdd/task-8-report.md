# Task 8 报告：稳定性采样接上模型

## 实现了什么

### 1. `sample_once` 扩成唯一实现（不删、不抄第二遍）

新签名（**旧的参数顺序与语义不变**，都是默认值的可选参数）：

```python
def sample_once(
    requirements: Sequence[StructuredRequirement],
    evidences,
    seed: int,
    required_signals_hit: int = 2,
    judge_fn=None,          # Optional[RoundJudgeFn]
    base_scores=None,       # Optional[Dict[str, int]]
    sampled_codes=None,     # Optional[Sequence[str]]
) -> _Sample:
```

每条要求的判定顺序（**只有这一份**）：

1. `base_scores` 里有这条 → 直接复用基线分数，不调模型、不走纯计算；
2. `judge_fn` 给了、且这条在被采样范围内 → 调 `judge_fn(r, evs, anchor_order)`；
3. 否则 → 走纯计算 `judge_requirement(...)`。

`sampled_codes` 的语义：`None` = 不限定（全部项都可走 `judge_fn`）；
给了就只允许其中的条走 `judge_fn`（空列表 = 一条都不走，与
`run_stability` 里 `sampled_codes=[]` 的语义一致）。
**判定顺序「基线优先」这一点在 `sample_once` 里是硬约束** ——
基线分数命中就短路，后面的模型/纯计算分支根本不进来。

### 2. `run_stability` 只做编排，不写第二份判定

新增两个可选参数（默认 `None`，旧调用完全不受影响）：

```python
base_scores: Optional[Dict[str, int]] = None,
round_judge_fn: Optional[RoundJudgeFn] = None,
```

- `do_round` **调用 `sample_once`**，不自己写循环；
- 第 1 轮（基线轮）：`use_base=True` → **不传 `judge_fn`**，模型调用 0 次。
  基线分数没覆盖到的项在基线轮走**纯计算**，而不是补一次模型调用 ——
  这样额外调用正好是 2×K（PRD §成本预算「三次采样即额外 2 次」）。
- 第 2、3 轮（扰动轮）：传 `round_judge_fn`，且 `sampled_codes` 限定范围 ——
  只有被采样的项走模型，其余项走纯计算。
- 加采轮（PRD §稳定性第 2 条，seed 1003/1004）同样是扰动轮，走模型。

新增类型别名：

```python
RoundJudgeFn = Callable[
    [StructuredRequirement, Sequence[EvidenceBlock], Tuple[str, ...]],
    JudgementOutcome,
]
```

### 3. 扰动语义没有被削掉

采样轮调 `judge_fn(r, evs, anchor_order)` 时，`evs` 与 `anchor_order`
都来自 `_perturb(evidences, seed)` —— **扰动后的**证据顺序与锚点顺序，
不是「重问同一句」。模型在场时顺序真的会改变裁决，
采样测的正是「模型 + 确定性层」的**联合**抖动，中位数把它吸收掉。

### 4. 模块 docstring 补了一段

原来那句「扰动的不是『重新问一遍模型』」单看会与「采样轮要调模型」打架，
已补一段说明：PRD 那句指的是**扰动手段**（扰顺序而不是重问同一句），
不是禁止重新调用；并写清基线轮复用、额外调用正好 2×K。

### 5. 行为兼容性

`round_judge_fn=None` 且 `base_scores=None` 时，
`run_stability` 的行为与改动前**逐字节等价**（同样 seed 1000/1001/1002、
同样纯计算路径）——原有 18 条测试全部未改即通过。

---

## 测试结果

```
cd backend && .venv/Scripts/python.exe -m pytest -q
505 passed, 6 warnings in 7.03s
```

- 本单新增：`tests/test_stability.py` **12 条** → 该文件 16 → 28 条
  （`TestModelRounds` 7 + `TestSampleOnce` 4 + `TestSingleImplementation` 1）。
- 全量当场跑出来 **505 条全绿**（本仓库另有会话在同时改动，
  全量条数以当场跑出来的为准；本单开工时约 493）。
- 改动前的全量基线**没有单独跑**（直接进了 TDD 的 RED 阶段），
  所以不报一个没量过的数字；等价信息是 RED 阶段
  `tests/test_stability.py` 原有 16 条**全部原样通过**。

`tests/test_stability.py` 单跑：

```
28 passed, 1 warning in 1.35s
```

---

## TDD 证据

### RED

先把 `backend/app/services/stability.py` 回退到 HEAD（新测试留在树上）：

```bash
cd "d:/Software/ClaudeCodeProject/AIJobMate3.0" && cp backend/app/services/stability.py /tmp/stability_new.py \
  && git checkout -- backend/app/services/stability.py \
  && cd backend && .venv/Scripts/python.exe -m pytest tests/test_stability.py -q
```

```
FAILED tests/test_stability.py::TestModelRounds::test_base_round_reuses_given_scores
FAILED tests/test_stability.py::TestModelRounds::test_without_base_scores_first_round_is_perturbed
FAILED tests/test_stability.py::TestModelRounds::test_only_sampled_codes_call_the_judge_fn
FAILED tests/test_stability.py::TestModelRounds::test_adopted_score_is_median
FAILED tests/test_stability.py::TestModelRounds::test_base_round_makes_zero_model_calls
FAILED tests/test_stability.py::TestModelRounds::test_unsampled_item_never_reaches_the_judge_fn
FAILED tests/test_stability.py::TestSampleOnce::test_base_scores_short_circuit_the_judge_fn
FAILED tests/test_stability.py::TestSampleOnce::test_only_sampled_codes_reach_the_judge_fn
8 failed, 18 passed, 1 warning in 2.35s
```

关键失败输出：

```
E       TypeError: sample_once() got an unexpected keyword argument 'judge_fn'
E       TypeError: run_stability() got an unexpected keyword argument 'base_scores'
```

**为什么该失败**：`sample_once` / `run_stability` 还不接模型回调，
给不出 `judge_fn` / `base_scores` / `sampled_codes` 这些参数 ——
接口尚未存在，正是本单要补的。

（另 2 条 `test_without_judge_fn_is_pure_computation` /
`test_legacy_call_signature_still_works` 在 RED 阶段就是绿的 ——
它们是「默认路径没被改坏」的回归护栏，本来就该绿。）

### GREEN

恢复实现后：

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_stability.py -q
28 passed, 1 warning in 1.41s
```

```
cd backend && .venv/Scripts/python.exe -m pytest -q
505 passed, 6 warnings in 7.03s
```

---

## 每条新测试钉住什么

| 测试 | 钉住什么 |
|---|---|
| `TestModelRounds::test_base_round_reuses_given_scores` | 给了 `base_scores` → 基线轮直接复用；两轮扰动各调 2 次 = 4 次 |
| `TestModelRounds::test_without_base_scores_first_round_is_perturbed` | 没给基线 → 三轮都是扰动轮，3 次调用（纯计算路径的原有行为没变） |
| `TestModelRounds::test_only_sampled_codes_call_the_judge_fn` | 只有被采样的项走 `round_judge_fn` |
| `TestModelRounds::test_adopted_score_is_median` | 采用的是中位数（离群基线被吸收） |
| `TestModelRounds::test_baseline_is_one_of_the_three_samples` | 基线值**确实是三次采样之一**并参与中位数（基线 4、判定回调给 5/1 → 中位数 4；若基线没采进来会是 2） |
| `TestModelRounds::test_base_round_makes_zero_model_calls` | **基线轮零次模型调用**：调用序列恰为 `["R01","R02","R01","R02"]`（基线轮若调了模型，序列会变成 `["R02","R01","R02","R01","R02"]`，5 次） |
| `TestModelRounds::test_unsampled_item_never_reaches_the_judge_fn` | **未采样的项一次模型调用都没有**；且它取基线轮的值（3 分）而不是模型给的 2 分 |
| `TestSampleOnce::test_base_scores_short_circuit_the_judge_fn` | `sample_once` 的判定顺序第 1 条：基线分数短路，`judge_fn` 一次都不调 |
| `TestSampleOnce::test_only_sampled_codes_reach_the_judge_fn` | `sample_once` 的判定顺序第 2 条：只有 `sampled_codes` 里的项调 `judge_fn`；其余走纯计算 |
| `TestSampleOnce::test_without_judge_fn_is_pure_computation` | 不给 `judge_fn` → 纯计算（默认路径没被改坏） |
| `TestSampleOnce::test_legacy_call_signature_still_works` | 老调用（位置参数 + `required_signals_hit`）照样能用 |
| `TestSingleImplementation::test_run_stability_delegates_to_sample_once` | **`run_stability` 必须走 `sample_once`**（monkeypatch 打桩数调用次数 = 3）—— 抄第二份就会漂 |

---

## 变异检查证据（逐条）

每次变异：改坏 → 跑测试 → 必须红 → 改回 → 必须绿。
下面 5 条变异全部是在**最终的 28 条测试**上重跑过的（数字一致）。

### M1 —— 基线轮也调模型（去掉「基线轮不发模型调用」）

```python
-            judge_fn=None if use_base else round_judge_fn,
+            judge_fn=round_judge_fn,
```

```
FAILED tests/test_stability.py::TestModelRounds::test_base_round_makes_zero_model_calls
1 failed, 27 passed, 1 warning in 2.09s
```

红 ✓（调用序列变成 5 次）。改回后 28 passed ✓。

### M2 —— `judge_fn` 不再限定采样范围

```python
-    eligible: Optional[set] = None if sampled_codes is None else set(sampled_codes)
+    eligible: Optional[set] = None  # MUTANT: 不限定采样范围
```

```
FAILED tests/test_stability.py::TestModelRounds::test_only_sampled_codes_call_the_judge_fn
FAILED tests/test_stability.py::TestModelRounds::test_unsampled_item_never_reaches_the_judge_fn
FAILED tests/test_stability.py::TestSampleOnce::test_only_sampled_codes_reach_the_judge_fn
3 failed, 25 passed, 1 warning in 2.43s
```

红 ✓（要求 3 被钉住）。改回后绿 ✓。

### M3 —— `sample_once` 不复用基线分数（去掉基线短路分支）

```python
-        if base_scores is not None and r.req_code in base_scores:
+        if False and base_scores is not None and r.req_code in base_scores:
```

```
FAILED tests/test_stability.py::TestModelRounds::test_baseline_is_one_of_the_three_samples
FAILED tests/test_stability.py::TestModelRounds::test_unsampled_item_never_reaches_the_judge_fn
FAILED tests/test_stability.py::TestSampleOnce::test_base_scores_short_circuit_the_judge_fn
3 failed, 25 passed, 1 warning in 2.46s
```

红 ✓。改回后绿 ✓。

### M4 —— `run_stability` 忽略 `base_scores`

```python
-            base_scores=base_scores if use_base else None,
+            base_scores=None,  # MUTANT: 忽略基线分数
```

```
FAILED tests/test_stability.py::TestModelRounds::test_baseline_is_one_of_the_three_samples
FAILED tests/test_stability.py::TestModelRounds::test_unsampled_item_never_reaches_the_judge_fn
2 failed, 26 passed, 1 warning in 2.39s
```

红 ✓。改回后绿 ✓。

### M5 —— `run_stability` 内联第二份判定实现（任务书里的写法）

把 `do_round` 里的 `sample_once(...)` 调用换成任务书那种内联循环
（自己 `_perturb`、自己判、自己拼 `_Sample`）：

```
FAILED tests/test_stability.py::TestModelRounds::test_base_round_makes_zero_model_calls
FAILED tests/test_stability.py::TestSingleImplementation::test_run_stability_delegates_to_sample_once
2 failed, 26 passed, 1 warning in 2.45s
```

红 ✓（「同一件事只许一份实现」这条家规被钉住了）。改回后 28 passed ✓。

---

## 改动的文件清单

| 文件 | 改动 |
|---|---|
| `backend/app/services/stability.py` | `sample_once` 扩成唯一实现（+`judge_fn`/`base_scores`/`sampled_codes`）；`run_stability` 加 `base_scores`/`round_judge_fn`，`do_round` 改为调用 `sample_once`；新增 `RoundJudgeFn` 类型别名；模块 docstring 补一段 |
| `backend/tests/test_stability.py` | 新增 `TestModelRounds`（7 条）、`TestSampleOnce`（4 条）、`TestSingleImplementation`（1 条），共 12 条 |

**没动**：`anchors.py` / `scoring.py` / `vocabulary.py` / `model_judging.py` /
`judging.py` / `analysis.py` / `backend/exp/` / `frontend/` / `docs/` /
`.superpowers/sdd/progress.md`。

---

## 自审发现

1. **`sample_once` 里 `base_scores` 短路必须在 `judge_fn` 之前** ——
   否则「复用基线」就会变成「重新问一遍模型」，直接违反 PRD §成本预算。
   现有实现是 `continue` 短路，写法上也钉死了（M3 变异验证过）。
2. **`run_stability` 的基线轮不能传 `judge_fn`** ——
   这是「基线轮零次模型调用」的实现位置。只靠 `sample_once` 里的
   「基线分数命中就短路」是不够的：基线分数没覆盖到的项会被补一次模型调用，
   额外调用就变成 2×K+（多出来的是那些项）。现在基线轮**整个不发模型调用**，
   没覆盖到的项走纯计算。M1/M5 两个变异都验证过这一点。
3. **`sampled_codes` 的 `None` 与 `[]` 语义** ——
   `None` = 不限定（全部项可走 `judge_fn`），
   `[]` = 一条都不走。这与 `run_stability` 里
   `sampled = set(sampled_codes) if sampled_codes is not None else {全部}` 一致。
   任务书原文写的是「`sampled_codes` 为空或这条在 `sampled_codes` 里」，
   本单把它读作「`None`（未限定）」；若读成「空列表 = 全部」，
   就会与「未采样的项不许走模型」这条硬要求冲突。
4. **`adopted` 取的是 `samples[0]` 的值** ——
   采样项用中位数覆盖，未采样项保留基线轮的值。
   这与「未采样项走纯计算」不冲突：未采样项**本来就不取中位数**，
   所以第 2、3 轮它算出来的纯计算结果不会进最终分数 ——
   未采样项在最终报告里的分数就是基线轮那一个（3 分）。
5. **加采轮（seed 1003/1004）走模型** —— 符合「扰动轮」语义，
   且 PRD §稳定性第 2 条没说加采要免模型调用。
6. **`judge_fn` 的 `evs` 是扰动后的列表** —— `_perturb` 返回的是新 list，
   `sample_once` 直接把它交给 `judge_fn`，模型看到的确实是扰动后的顺序。

---

## 遗留问题与担忧

1. **Task 9（报告层/编排层）还没接上** ——
   本单只提供了 `base_scores` / `round_judge_fn` 两个口子，
   真正把 `judge_requirement_with_model` 包成 `RoundJudgeFn`、
   并把基线那次逐项判定的结果喂给 `run_stability` 的活儿还没人做。
   在那之前，生产路径仍是纯计算。
2. **`judge_requirement_with_model` 失败会抛异常** ——
   Task 6 的口径是「失败抛异常，由调用方兜底」。
   采样轮里这个兜底**尚未决定**：采样轮该不该降级成纯计算？
   降级的话，该项在某一轮的值就与其它轮不同源，
   中位数会把「降级」当成抖动吸收掉（悄悄少一个数据点）。
   我的倾向是**采样轮不静默降级**，让异常冒到编排层统一处理 ——
   但这是 Task 9 的决定，此单未擅自实现。
3. **基线轮「没被基线分数覆盖」的项走纯计算，是一个降级** ——
   如果基线那次判定是模型判的，而采样轮该项的基线值缺失，
   基线轮那次的纯计算值与第 2、3 轮的模型值不同源。
   理想做法是上游保证 `base_scores` 覆盖全部采样项。
   本单把这条写进了 docstring（`base_scores` 给了就第 1 轮直接用），
   但没有强制校验。要不要在 `run_stability` 里对
   「采样项缺基线分数」记一条提示/警告，**留给 Task 9 决定**。
4. **`sample_once` 是公开函数，但没有任何生产代码调它** ——
   目前只有 `run_stability` 用它。本单按要求保留了它并扩成唯一实现，
   `TestSingleImplementation` 还钉住了「`run_stability` 必须调它」。
5. **本仓库另有会话在同时改动** —— 全量条数从本单开工时的 ~493
   涨到当场跑出来的 505。本单只碰了上表两个文件。
