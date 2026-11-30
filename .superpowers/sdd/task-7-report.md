# Task 7 报告：并行执行逐项判定

## 实现了什么

### 生产代码（`backend/app/services/model_judging.py`）

新增 `judge_many_with_model(...)`，签名与任务书一致：

```python
def judge_many_with_model(
    requirements: Sequence[StructuredRequirement],
    evidences: Sequence[EvidenceBlock],
    llm: LLMClient,
    required_signals_hit: int = 2,
    max_workers: int = 8,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> Tuple[List[JudgementOutcome], List[str]]:
```

要点：

- **逐项判定，每项一次独立调用，不合并。** 并发只是让它们同时跑 ——
  把多条要求塞进一次调用是降级，不许（PRD §性能与成本 + 全局约束）。
  实现上就是「一条要求 → 一个 `pool.submit`」，没有任何批处理分支。
- **单条失败不拖垮整次评分。** `judge_requirement_with_model` 失败
  （`LLMBudgetExceeded` / `LLMTimeout` / SDK 原生异常 / 结构校验失败）
  → 该条退回纯计算 `judge_requirement`。
  **纯计算自己也炸**时（真 bug）→ 异常照原样抛出，整次评分失败 ——
  好过给用户一份缺条目的报告。
- **失败说明可分辨。** 每条形如 `R02：这一条挂了（RuntimeError）`：
  带 `req_code`、带异常原因、带异常类型；**不带 traceback**，
  消息里的换行被折成空格，超过 200 字截断。
  失败说明按**要求顺序**排（并发完成顺序是随机的，报告要读得稳）。
- **进度回调留在主线程。** worker 只干活，进度由主线程在 `as_completed`
  里报 —— `analysis.py` 的 `report()` 最终要写数据库，
  从 worker 线程调它会跨线程用会话。
- **结果顺序与要求顺序一致**（worker 只写自己那一个下标）。

辅助函数 `_describe_failure(exc)` 负责把异常变成一句人能读的说明。

### 测试（`backend/tests/test_model_judging.py`）

新增 18 条用例，分三组：

- `TestJudgeManyWithModel`（11 条）—— 并行执行器本体
- `TestConcurrentMeterIsAtomic`（5 条）—— 并发下的计量与预算
- `TestPureHitCountUsesUnion`（2 条）—— **并集口径 vs max 口径**（复审留的 Minor）

测试用的是**真的 `LLMClient`**（只把 OpenAI 客户端换成桩），
不是假 LLM —— 假 LLM 自己实现计量，
于是「并发下计数会不会丢」根本测不到生产代码那一层。

---

## 测试结果

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q
493 passed, 6 warnings in 6.74s
```

单文件：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
131 passed, 1 warning in 2.06s
```

（任务书里写的「40 条」「453 条」是旧数字 —— 本仓库本文件改动前已有 113 条，
全量另有会话在同时改动，以当场跑出来的为准。）

---

## TDD 证据

### RED

先写测试、跑，确认它因为「功能不存在」而红：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
=================================== ERRORS ====================================
________________ ERROR collecting tests/test_model_judging.py ________________
ImportError while importing test module '...\backend\tests\test_model_judging.py'.
tests\test_model_judging.py:33: in <module>
    from app.services.model_judging import (  # noqa: E402
E   ImportError: cannot import name 'judge_many_with_model' from 'app.services.model_judging'
=========================== short test summary info ===========================
ERROR tests/test_model_judging.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 warning, 1 error in 2.58s
```

**为什么该失败**：`judge_many_with_model` 是本任务要新增的函数，
实现前它不存在 —— 导入失败正是「功能没写」的应有表现。

### GREEN

实现后：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q
........................................................................ [ 54%]
...........................................................              [100%]
131 passed, 1 warning in 2.06s
```

全量：

```
$ cd backend && .venv/Scripts/python.exe -m pytest -q
493 passed, 6 warnings in 6.74s
```

---

## 每条新测试钉住什么

### `TestJudgeManyWithModel`

| 用例 | 钉住什么 |
|---|---|
| `test_all_items_judged` | N 条要求 → N 个 outcome，无失败 |
| `test_order_is_preserved` | **结果顺序 = 要求顺序**（并发不乱序） |
| `test_one_call_per_requirement` | **每项一次调用、不合并**：调用次数 == 条数；每次调用提示词里只有一个「编号：」 |
| `test_calls_run_in_parallel` | **确实并发**（峰值活跃调用 > 1） |
| `test_progress_is_reported` | 进度回调被调用，最后一次是 `(N, N)` |
| `test_progress_runs_on_the_main_thread` | **进度回调在主线程**（API 层要写数据库） |
| `test_one_failure_falls_back_to_pure` | 一条失败 → 那条走纯计算（轨迹里没有 `model_verdict`），其余照常走模型路径 |
| `test_failure_entry_is_readable` | 失败说明带编号 + 原因，**不含 traceback**、不含换行 |
| `test_failure_entries_are_ordered_by_requirement` | 多条失败按要求顺序排 |
| `test_empty_requirements_returns_nothing` | 空输入不调模型 |
| `test_judging_never_calls_embedding` | **判定路径不走 embedding**（桩里 `embeddings.create` 会抛，另有计数器） |

### `TestConcurrentMeterIsAtomic`

| 用例 | 钉住什么 |
|---|---|
| `test_every_call_is_counted_exactly_once` | 12 条并发 → `meter.calls == 12`（**不多不少**） |
| `test_failed_items_fall_back_and_the_rest_keep_going` | 抛异常的那两条走兜底、其余照常；失败的调用**也占名额**，总次数仍是 N |
| `test_budget_exhaustion_degrades_only_the_rest` | 预算 3 / 要求 8 条 → 恰好放行 3 次，其余 5 条降级并进失败说明 |
| `test_non_atomic_meter_loses_counts` | **变异检查**：非原子计量器下计数对不上 N（守住断言的敏感性） |
| `test_non_atomic_meter_over_grants_the_budget` | **变异检查**：非原子计量器把预算放超（8 条全放行，一条都不降级） |

### `TestPureHitCountUsesUnion`（复审留的 Minor）

| 用例 | 钉住什么 |
|---|---|
| `test_union_counts_two_signals_across_two_evidence` | 两条证据各命中一项（E01→Java、E02→Spring）→ `pure_hit_count == 2` **且** `hit_signal_count == 2` |
| `test_max_semantics_would_have_given_one` | 对照：同一场景在 `max` 口径下是 **1** —— 两个口径分得开，这条用例才有咬合力 |

**为什么原来那条用例不够**：原来那条（`TestPureHitCountIsRecorded`）是
一条证据同时命中 Java + Spring —— 并集口径与 max 口径取值相同（都是 2），
把生产代码改成 `max(...)` 测试照样全绿。Task 1 就是在同一个坑上翻过车
（并集口径 vs max 口径），所以这条单开一组用例钉住。

---

## 变异检查证据（逐条）

### 变异 1：`pure_hit_count` 并集 → max

改生产代码（`backend/app/services/model_judging.py`）：

```python
-    pure_hit_count = len({s for m in pure_matched for s in m.hit_signals})
+    pure_hit_count = max((len(m.hit_signals) for m in pure_matched), default=0)
```

跑：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q -k "PureHitCount"
.F.                                                                      [100%]
________________ TestPureHitCountUsesUnion.test_union_counts_two_signals_across_two_evidence ________________
>       assert trace["pure_hit_count"] == 2, "并集口径：两条证据各命中一项 = 2 项"
E       AssertionError: 并集口径：两条证据各命中一项 = 2 项
E       assert 1 == 2
tests\test_model_judging.py:2103: AssertionError
=========================== short test summary info ===========================
FAILED tests/test_model_judging.py::TestPureHitCountUsesUnion::test_union_counts_two_signals_across_two_evidence
1 failed, 2 passed, 128 deselected, 1 warning in 2.32s
```

**红的只有新加的那条**；原有的 `TestPureHitCountIsRecorded`（旧场景）
**照样绿** —— 正好证明「原来那条用例抓不到这个 bug」，
新用例才是有咬合力的那条。

改回：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q -k "PureHitCount"
3 passed, 128 deselected, 1 warning in 1.34s
```

### 变异 2：生产 `CallMeter.try_call` 改成非原子（检查与计数分开）

改 `backend/app/services/llm.py`（**临时改，验完即还原，不进提交**）：

```python
     def try_call(self) -> bool:
-        with self._lock:
-            if self.calls >= self.budget:
-                self._refused = True
-                return False
-            self.calls += 1
-            return True
+        current = self.calls
+        time.sleep(0.005)
+        if current >= self.budget:
+            self._refused = True
+            return False
+        self.calls = current + 1
+        return True
```

跑：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py -q -k "TestConcurrentMeterIsAtomic"
FAILED tests/test_model_judging.py::TestConcurrentMeterIsAtomic::test_every_call_is_counted_exactly_once
FAILED tests/test_model_judging.py::TestConcurrentMeterIsAtomic::test_failed_items_fall_back_and_the_rest_keep_going
FAILED tests/test_model_judging.py::TestConcurrentMeterIsAtomic::test_budget_exhaustion_degrades_only_the_rest
3 failed, 2 passed, 126 deselected, 1 warning in 2.64s
```

关键失败输出：

```
>       assert llm.meter.calls == n
E       assert 2 == 12
E        +  where 2 = CallMeter(calls=2, ... budget=200 ...).calls
```

```
>       assert llm.meter.calls == budget
E       assert 1 == 3
E        +  where 1 = CallMeter(calls=1, ... budget=3 ...).calls
```

即：**计数丢了、预算放超了** —— 两条都在。

改回（`git diff app/services/llm.py` 为空）：

```
$ cd backend && .venv/Scripts/python.exe -m pytest tests/test_model_judging.py tests/test_llm_meter.py -q
162 passed, 1 warning in 3.18s
```

### 变异 3（非原子计量器对照，常驻在测试里）

`_NonAtomicMeter` 住在测试里，跑同一条场景：

- `test_non_atomic_meter_loses_counts` → `meter.calls != 8`（丢计数）
- `test_non_atomic_meter_over_grants_the_budget` → 预算 4 / 8 条，
  `failures == []`（8 条全放行 = 超发）

这两条是**绿的**（它们断言的正是「非原子计量器下同一条断言会失败」），
作用是把「断言对锁有敏感性」这件事常驻守住。

---

## 线程安全：我核了什么，结论是什么

任务书里所有 worker 线程**共用一个 `llm: LLMClient`**。逐项核过三处：

| 共享物 | 核法 | 结论 |
|---|---|---|
| `llm.meter`（`CallMeter`） | 读 `llm.py:147-168`：`try_call()` 的「检查预算 + 计数」在**同一个 `with self._lock:` 临界区**里；`record` / `record_usage` 同样在锁内 | **安全**。并发下不会超预算、不会丢计数。用变异 2 实测：拆开锁 → 计数从 12 掉到 2、预算从 3 放成 8 |
| `llm.client`（`OpenAI(...)`） | 读 `llm.py:363-407`：`chat_json` 每次只读 `self.client` / `self.model` / `self.meter`，不发任何共享可变状态；OpenAI SDK 客户端本身支持并发请求 | **安全** |
| `llm._embedding_cache`（普通 dict） | grep 全仓：`llm.embed` 只被 `vocabulary_loader.py` 调用；`judge_requirement_with_model` 只调 `chat_json` | **判定路径压根不走 embedding**，碰不到它。测试用「会抛的桩 + 计数器」钉住（`test_judging_never_calls_embedding`） |

另外核过的三处共享状态：

- `outcomes` 列表：每个 worker 只写自己那一个下标（列表元素赋值不与别的线程打架）。
- `failures` 列表：入队前拿 `failures_lock`；返回前按要求顺序排序。
- `requirement.search_trace`：模型路径是 `trace = dict(requirement.search_trace or {})` ——
  **先拷贝再写**，不往共享 dict 里塞；纯计算兜底路径只读不写。

---

## 改动的文件清单

| 文件 | 改动 |
|---|---|
| `backend/app/services/model_judging.py` | 新增 `judge_many_with_model` + `_describe_failure`；import 段补 `concurrent.futures` / `threading.Lock` / `Callable` / `build_candidates` / `judge_requirement` |
| `backend/tests/test_model_judging.py` | 新增 18 条用例 + 桩（`_StubCompletions` / `_NonAtomicMeter` 等） |

`backend/app/services/llm.py` **仅在变异检查期间临时改过，已还原**
（`git diff` 为空，不在提交里）。

---

## 自审发现

1. **任务书的失败说明格式是 `f"{req_code}：{exc}"`，我加了异常类型** ——
   `R02：这一条挂了（RuntimeError）`。理由：`LLMBudgetExceeded` 与
   `LLMTimeout` 对用户的含义完全不同，光看消息文本分不出来；
   类型排在后面，不抢正文。Task 9 写进 `notes` 时不会破坏「带 req_code」的形状。
2. **失败说明按要求顺序排**（任务书是完成顺序）。并发完成顺序随机，
   直接写进报告会让「哪几条降级了」每次读起来不一样。
3. **异常消息截断到 200 字 + 折掉换行**。SDK 异常可能把整个响应体带上，
   直接写进报告是日志倾倒。原来的 `f"{exc}"` 还可能带换行，
   报告里一行会被撑成多行。
4. **`judge_requirement` 兜底用的是默认 `anchor_order`** ——
   与纯计算路径其它调用一致，没有把 Model 路径的顺序传进去（Model 路径的
   `anchor_order` 是给稳定性采样扰动用的，兜底不该继承）。
5. **测试用真 `LLMClient` 而非假 LLM**：任务书给的 `_CountingLLM` 桩自己
   实现计数，于是「并发下 `meter.calls` 会不会丢」测不到生产代码那一层；
   而这正是本单额外要求 2 的核心。桩 OpenAI 后，计量走的是
   `LLMClient.chat_json` → `CallMeter.try_call` 的**真路径**。
6. **没有合并调用**：实现里没有任何「把 N 条要求拼进一次 prompt」的分支，
   `test_one_call_per_requirement` 从调用次数与提示词里「编号：」的个数
   两个角度守着。

---

## 遗留问题与担忧

1. **Task 9 要接 `notes`**：`failures` 现在是 `List[str]`
   （`"R02：这一条挂了（RuntimeError）"`）。Task 9 若要按 `req_code`
   结构化处理，得自己按「：」切 —— 我保留了任务书指定的
   `List[str]` 形状（接口不许擅自改），但如果 Task 9 更想要
   `List[Dict]`，现在说还来得及。
2. **降级的条数没有单独计数**：调用方若要「超过半数才标 degraded」，
   用 `len(failures)` 与 `len(requirements)` 比即可 —— 比例阈值是
   调用方的口径，本层不替它定。
3. **`max_workers=8` 是默认值，不是策略**：PRD 只说「并行」，
   没给并发上限。真跑 21 条要求、8 并发、每条 ~3s，最坏 ~9s。
   若要按机器核数或预算动态调整，得在 Task 9 的调用层做 ——
   本层照任务书给固定默认值 + 可覆盖参数。
4. **预算耗尽时仍会并发发起**：`try_call` 被拒的调用**不占名额**
   （`llm.py` 的既有语义），所以超预算的那几条会各自抛
   `LLMBudgetExceeded` → 各自降级。并发下最多多出 N 个「被拒」的尝试，
   但它们不发出网络请求，只是多了异常开销。
5. **本单没有改 `analysis.py`**：Task 9 才把 `judge_many_with_model`
   接进真实链路。在那之前，这一层是「有实现、有测试、无人调用」的状态。
