# Task 3 报告：计量器加锁 + `high_cost` 阈值改成 40

## 实现内容

### `backend/app/services/llm.py`

1. **新增 `import threading`**。
2. **`CallMeter` 整体替换**（按 brief 逐字）：
   - 新增字段 `no_cache_at: int = 40` 与
     `_lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)`。
     `compare=False` 是必需的 —— `Lock` 不可比较，否则 dataclass 的 `__eq__` 会炸。
   - `over_budget` / `near_budget` **语义保持不变**（`calls > budget` / `calls >= warn_at`），
     只是改成持锁读取。
   - 新增 `high_cost` 属性：`calls > self.no_cache_at`（即 40）。
   - 新增 `try_call()`：**在同一个锁里**检查 `calls >= budget` 并占名额，
     返回 `True`/`False`。最多放行 `budget` 次。
   - 新增 `record_usage()`：只补 token，不记调用次数。
   - 新增 `record_cached()`：记缓存命中。
   - `record()` 保留原语义（记一次调用 + token），只是整体挪进锁里。
   - `to_dict()` 增加 `high_cost` 键。
3. **`chat_json()`**：预算检查换成 `try_call()`（发出前就占名额），
   调用后的 `record()` 换成 `record_usage()`。
4. **`embed()`**：`self.meter.cached += 1` → `self.meter.record_cached()`。
   embedding **仍然不消耗 LLM 调用预算**（`calls` 不动），符合要求。
5. **`LLMClient.__init__`**：接上 `no_cache_at=settings.LLM_CALL_NO_CACHE`。
   `settings.LLM_CALL_NO_CACHE`（`backend/app/core/config.py:30`）此前全项目无人引用，
   现在是唯一定义处的消费者。
6. 模块 docstring 第 5 条原写「超预算记 high_cost 但不阻断」——
   现在 high_cost 的阈值是 40 而不是超预算，措辞已改成「调用次数超过阈值记 high_cost 但不阻断」。

### `backend/app/services/analysis.py`

成本统计段只改了一行（brief 明确要求其余不动）：

```python
result.high_cost = meter.high_cost   # 原为 meter.over_budget
```

`if meter.over_budget:` 那两行保持原样。

### `backend/tests/test_llm_meter.py`

末尾新增 `TestConcurrency`（2 条）与 `TestHighCostThreshold`（4 条），逐字采用 brief 给的代码。
这 6 条测试**不需要 `import pytest`**（没有用到 `pytest.raises` / `mark`），故未添加。

## 测试与结果

### RED（实现前）

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_llm_meter.py -q
```

```
FAILED tests/test_llm_meter.py::TestConcurrency::test_try_call_respects_budget_atomically
FAILED tests/test_llm_meter.py::TestHighCostThreshold::test_high_cost_is_false_below_40
FAILED tests/test_llm_meter.py::TestHighCostThreshold::test_high_cost_is_true_above_40
FAILED tests/test_llm_meter.py::TestHighCostThreshold::test_high_cost_is_not_the_same_as_over_budget
FAILED tests/test_llm_meter.py::TestHighCostThreshold::test_default_no_cache_at_is_40
5 failed, 9 passed, 1 warning in 2.92s
```

失败原因正是预期的「方法/字段还不存在」：

```
TypeError: CallMeter.__init__() got an unexpected keyword argument 'no_cache_at'
AttributeError: 'CallMeter' object has no attribute 'no_cache_at'
AttributeError: 'CallMeter' object has no attribute 'try_call'
```

（`test_parallel_records_do_not_lose_counts` 在旧实现下**恰好也通过** ——
CPython 的 GIL 让单条 `self.calls += 1` 在纯 Python 层面很少真丢；
但 GIL 不保证「读-改-写」不交错，且 `try_call` 那条明确暴露了缺方法。
加锁是防御性的、也是 PRD 层面的正确做法。）

### GREEN（实现后）

```
cd backend && .venv/Scripts/python.exe -m pytest tests/test_llm_meter.py -q
14 passed, 1 warning in 1.89s
```

### 全量

```
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
315 passed, 1 warning in 5.05s
```

基线 309 → **315**，与 brief 预期一致；原有 309 条**全绿**，
包括 `tests/test_pipeline.py::TestCostGuardrails::test_over_budget_marks_degraded`
（它直接把 `meter.calls` 设成 61 断言 `over_budget`/`near_budget` —— 语义未动，测试通过）。

输出里只有一条与本任务无关的既有 pydantic 弃用警告，无新增告警。

## 改动文件

- `backend/app/services/llm.py`
- `backend/app/services/analysis.py`
- `backend/tests/test_llm_meter.py`

## 自查

- **完整性**：brief 的 Step 1–6 全部落地。`try_call` / `record_usage` / `record_cached` /
  `high_cost` / `no_cache_at` 五个新成员 + 三个方法全部到位；
  `chat_json`、`embed`、`LLMClient.__init__`、`analysis.py` 四处改动全部到位。
- **死锁自查**：
  - `to_dict()` **不持锁**，它调用的 `over_budget`/`near_budget`/`high_cost`
    各自独立取锁 —— 不会二次取同一把锁。
  - `try_call()` / `record()` / `record_usage()` / `record_cached()` 持锁期间
    只调 `_usage_value`（纯读取，不碰计量器）—— 无嵌套取锁。
  - `threading.Lock` 是非重入锁，以上路径无任何「持锁再取锁」的可能。
- **计数原子性**：所有对 `calls`/`cached`/`prompt_tokens`/`completion_tokens` 的写
  都在锁内；`try_call()` 的「检查 + 加一」是同一个临界区。
- **不超发**：`try_call()` 保证 `calls` 永不超过 `budget`（拒绝条件是 `calls >= budget`）。
- **embedding 不吃预算**：`embed()` 只走 `record_cached()`，`calls` 不变 —— 保持原语义。
- **未越界**：没有新建文件；没有改 `over_budget`/`near_budget` 语义；
  没有动 `analysis.py` 里 `if meter.over_budget:` 那段；
  没有引入 brief 之外抽象。
- **`compare=False`**：`CallMeter() == CallMeter()` 实测为 `True`，没有把 Lock 拖进比较。
- **`repr=False`**：`repr(CallMeter())` 里看不到 `_lock`，可读性没坏。

## 问题与顾虑

1. **预算语义有意收紧一位（已在 commit body 里写明）。**
   `try_call()` 在 `calls >= budget` 时拒绝，所以预算 60 正好放行 **60** 次、
   第 61 次在**发出前**被挡下；旧代码（先判 `calls > budget` 再计数）会放进第 61 次。
   「预算 60 次」应该是 60 次 —— 这是有意的。
   连带后果：走 `try_call()` 的正常路径下 `meter.calls` 不会超过 `budget`，
   于是 `analysis.py` 里 `if meter.over_budget:` 那段**平时不再触发**；
   预算耗尽改由 `chat_json` 抛 `LLMBudgetExceeded` 表达。
   **Task 4–7 必须捕获 `LLMBudgetExceeded` 并降级**（逐项判定那边就是单条退回纯计算），
   否则第 61 次调用会直接把整次分析打挂。这条我在 brief 里已确认，
   但值得在后续任务里再核一遍「上层是否真的兜住了」。

2. **失败/超时的调用会白占一个名额。**
   `try_call()` 在发起调用前就 `calls += 1`；若这次调用随后超时或抛异常，
   名额不会退还。旧实现（失败时根本不 `record`）不占名额。
   这是 brief 指定的设计（原子占位换来的确定性），代价是失败也计入 40/60 阈值。
   若 Task 4–7 里失败率偏高，`high_cost` 可能被「失败次数」提前点亮。
   按 PRD 字面（「模型调用超过 40 次」）这个行为其实是对的，但值得留意。

3. **`to_dict()` 的输出多了一个 `high_cost` 键。**
   该字典只被 `backend/exp/live_run.py:93` 打印，没有落库或对外契约，
   所以没有兼容性问题。

4. **`analysis.py` 的 `meter` 若是 mock 对象**，`meter.high_cost` 会返回一个
   Mock 而非 bool。当前测试里没有 Mock 化的 meter（已 grep 确认无 `MagicMock`），
   `FakeLLM` 用的是真 `CallMeter`，所以现在没问题。
   若后续任务引入 mock meter，需要注意这个取值。

5. **`over_budget` 现在与 `try_call()` 的上限语义不同源**
   （`over_budget` 是 `calls > budget`，`try_call` 是 `calls >= budget` 时拒绝）。
   这是 brief 明确要求保留的（`test_pipeline` 直接把 `calls` 设成 61 断言它），
   不改。但读代码时容易误以为两者一致 —— 已写进 `try_call()` 的 docstring。

---

## 修复轮（评审 2 Important + 4 Minor）

评审指出 Task 3 有两条「自己承诺的保证没兑现」：一是 `over_budget` 在正常路径下
恒为假，`analysis.py` 里的降级分支成了死代码；二是两个并发用例对着**非原子**
实现跑 20 次 / 50 次（`sys.setswitchinterval(1e-9)`）零失败 —— 抓不到自己要抓的 bug。
另有 4 条 Minor（M4/M5/M6/M7）。这一轮全部处理完。

### Important 1 —— 预算耗尽改用「拒绝标志」表达

**没有采用评审建议的改法**（把 `over_budget` 改成 `calls >= budget`）：
那样「正好用满 60 次、一次都没被拒」的正常跑法会被误标降级，
而且 note 会写「超出预算 60」—— 事实不对。

改法：`CallMeter` 加一个私有标志 `_refused`（`init=False`，默认 `False`），
`try_call()` 在**拒绝的那一条分支上**（锁内）置 `True`，
`over_budget` 变成 `self.calls > self.budget or self._refused`。

三种情况的语义（逐条对过）：

| 情况 | `calls` | `_refused` | `over_budget` |
|---|---|---|---|
| 正好用满 60 次、从未被拒 | 60 | False | **False**（不误标降级） |
| 需要第 61 次、被拒 | 60 | True | **True**（降级分支真的能踩到） |
| `record()` 把 `calls` 推到 61+ | 61 | False | **True**（口径不变） |

连带改动：

- `analysis.py` 的 note 改成「LLM 调用 {calls} 次（预算 {budget}），预算已耗尽，
  本次结果标记为降级」—— 上面三种情况都为真（「超出预算」在 `calls == budget` 时是假的）。
- `llm.py` 里 `over_budget` 与 `try_call` 的 docstring 重写：不再是
  「`over_budget` 平时恒为假、预算耗尽只表现为 `LLMBudgetExceeded`」，
  改成「超预算 = 要么已经用超了（`calls > budget`），要么有一次调用因为预算用尽被拒绝
  （`_refused`）」。`try_call` 仍写明「在**发出请求之前**拒绝、被拒不占名额」。
- `to_dict()` 增加 `refused` 键（`over_budget` 本来就已经反映它）。
- `LLMBudgetExceeded` 的消息改成「LLM 调用预算已耗尽（已用 N 次，预算 M）」
  —— 原来那句「已用 60 次调用，超出预算 60」在拒绝点上也不准确。

既有断言保持不变且仍然成立：
`tests/test_pipeline.py::TestCostGuardrails::test_over_budget_marks_degraded`
（`meter.calls = 61` → `61 > 60` ✓）、
`tests/test_llm_meter.py::TestHighCostThreshold::test_high_cost_is_not_the_same_as_over_budget`
（41 次 → `41 > 60` 为假、`_refused` 为假 ✓）。

### Important 2 —— 并发用例改成对非原子实现敏感

原来的两条（`test_parallel_records_do_not_lose_counts`、
`test_try_call_respects_budget_atomically`）**对着非原子实现跑 20/50 次零失败** ——
它们只是「多开几个线程多打几次」，抓不到 bug。改成三类手法：

1. **白盒确定性**（不依赖 GIL 调度）：主线程 `m._lock.acquire()` 占住锁，
   工作线程调 `try_call()` / `record()` / `record_usage()` ——
   断言它**必须被挡住**（`not done.wait(0.3)`），放锁之后必须立刻完成。
   没有锁时工作线程立刻完成 → 这条必红。
2. **屏障同时放行**：32 个线程用 `threading.Barrier` 同时冲到检查点，
   配合 `sys.setswitchinterval(1e-9)`。预算 16 → 断言恰好 16 个名额。
3. **撑开窗口**（抓「检查在锁外、计数在锁里」的半吊子实现）：
   `_SlowReadMeter` 在读 `calls` 时**先取值再睡 5ms** ——
   窗口够宽，所有线程就会同时读到同一个旧值，于是全都通过检查 → 超发。
   原子实现里读与写都在锁里，线程被串行化 → 结果正确。

覆盖没有缩水：丢计数（普通版 + 屏障版）与预算不被超发（普通版 + 临界区版）都在，
另外新增 3 条白盒用例。测试总数只增不减。

### Minor

- **M5**：`llm.py` 的 `_lock` **不再是 dataclass 字段**。
  评审给的写法（`field(default_factory=threading.Lock, init=False, repr=False, compare=False)`）
  实测**不够**：`dataclasses.asdict()` 会遍历**所有**字段并递归 `deepcopy`，
  `init=False` 也躲不掉 → 仍然 `TypeError: cannot pickle '_thread.lock' object`（已实测）。
  所以锁改成 `__post_init__` 里配的实例属性，另加 `__getstate__` / `__setstate__`
  （deepcopy / pickle 时不带锁、回来时新配一把）。
  结果（已实测并写进用例）：`asdict(m)` ✓、`deepcopy(m)` ✓（且是新锁）、
  `replace(m)` ✓（且是新锁，不再共享）。
- **M4**：`to_dict()` 整把锁内取值 —— **注意不能**在 `with self._lock:` 里再调
  `self.over_budget` / `near_budget` / `high_cost`，那些 property 自己会拿锁，
  `threading.Lock` 不可重入 → 自死锁。改成在同一个 `with` 块里读原始字段、
  就地算出三个标志。
- **M6**：真实 `LLMClient.chat_json` 的预算路径之前一次都没跑过
  （所有测预算的用例用的假 LLM 都 override 了 `chat_json`）。
  做法：`monkeypatch` 掉 `app.services.llm.OpenAI`（最省事的接缝），
  桩客户端记下每次 `chat.completions.create`。钉住三条：
  (a) 用满预算后再调一次 → 抛 `LLMBudgetExceeded`，且**桩没被调用**（请求没发出去）；
  (b) 调用失败（抛异常）**照样占名额**（`calls` +1，无 token）；
  (c) 超时 → 抛 `LLMTimeout`，同样占名额。
- **M7**：`analysis.py:333` 的注释改成只说今天为真的事 ——
  「超过 40 次就标 high_cost（该标记会写进报告快照）」。
  **本轮不实现**缓存抑制（那是另一件事）。

### 变异验证（必须每条都红）

命令：`cd backend && .venv/Scripts/python.exe -m pytest tests/test_llm_meter.py tests/test_pipeline.py -q`
（变异用临时脚本施加在 `backend/app/services/llm.py` 上，验完立刻还原并重跑全量绿）

**变异 1 —— `try_call()` 去掉锁**（检查与计数都不在临界区里）：

```python
# 改前
with self._lock:
    if self.calls >= self.budget:
        self._refused = True
        return False
    self.calls += 1
    return True
# 改后
if self.calls >= self.budget:
    self._refused = True
    return False
self.calls += 1
return True
```

结果：**2 failed, 29 passed**（连跑 5 次都是 2 failed）

- `tests/test_llm_meter.py:146: in test_try_call_blocks_until_lock_is_released`
  → `E assert not True`（`try_call` 没等锁）
- `tests/test_llm_meter.py:297: in test_budget_check_and_increment_are_one_critical_section`
  → `E assert 16 == 4`（16 个名额全放行，预算 4 被超发）

**变异 2 —— 检查在锁外、计数在锁里**（半吊子实现，整把锁还在）：

```python
if self.calls >= self.budget:
    self._refused = True
    return False
with self._lock:
    self.calls += 1
return True
```

结果：**1 failed, 30 passed**（连跑 5 次都是 1 failed）

- `tests/test_llm_meter.py:297: in test_budget_check_and_increment_are_one_critical_section`
  → `E assert 16 == 4`

**变异 3 —— `record()` 去掉锁**：

```python
# 改前
with self._lock:
    self.calls += 1
    if usage: ...
# 改后
self.calls += 1
if usage: ...
```

结果：**2 failed, 29 passed**（连跑 5 次都是 2 failed）

- `tests/test_llm_meter.py:168: in test_record_blocks_until_lock_is_released` → `E assert not True`
- `tests/test_llm_meter.py:235: in test_parallel_records_do_not_lose_counts_under_barrier`
  → `E assert 1 == 32`（32 次并发只记上 1 次）

**变异 4 —— 拿掉 `_refused = True`**（Important 1 的信号）：

```python
if self.calls >= self.budget:
    return False
```

结果：**4 failed, 62 passed**

- `tests/test_llm_meter.py:327: in test_refused_call_makes_over_budget_true` → `E assert False is True`
- `tests/test_llm_meter.py:343: in test_refusal_is_visible_in_to_dict` → `E assert False is True`
- `tests/test_llm_meter.py:445: in test_budget_refusal_raises_without_issuing_request` → `E assert False is True`
- `tests/test_pipeline.py:400: in test_refused_call_marks_degraded` → `E assert False is True`

四条变异全部被抓，且都是确定性失败（每条连跑 5 次结果一致）。

### 覆盖与结果

- 聚焦：`cd backend && .venv/Scripts/python.exe -m pytest tests/test_llm_meter.py -q`
  → **31 passed**（改前 17 条）
- 连同 pipeline：`pytest tests/test_llm_meter.py tests/test_pipeline.py -q` → **66 passed**
- 全量：`cd backend && .venv/Scripts/python.exe -m pytest tests/ -q` → **347 passed**（改前 315，只增不减）

### 没做的事 / 需要知道的

- **`CallMeter.record()` 没动**（按任务要求：它是生产死代码，但
  `test_pipeline` 的 `FakeLLM` 和 `test_prd_acceptance` 依赖它计数）。
- **`persistence.py` 没动**（`1 if result.high_cost else 0` 对鸭子类型 meter 的加固是另一件事）。
- **缓存抑制没实现**（M7 只改注释）。
- **一条与本轮无关的既有 flaky**：`tests/test_analysis_id_space.py`（另一个任务的未跟踪文件）
  在个别运行里 `TestSubmittedIdIsTheReportId` 4 条一起红
  （`job_id=1 在 job_snapshots 表里查不到`），随后又全绿。
  已确认与本轮改动无关：把本轮改动 stash 掉同样能复现（stash 后那次是 1 failed），
  且同一份代码连跑 3 次全量都是 347 passed。它用的是内存 SQLite + 模块级 `_TASKS`，
  看着像用例之间互相污染，但没深查（不在本轮范围内）。
- **工作树里还有别的任务的未提交改动**（`app/api/v1/analysis.py`、`app/services/persistence.py`、
  `tests/test_report_response.py`、`frontend/e2e/flow.spec.ts`、
  `docs/superpowers/plans/…`、未跟踪的 `tests/test_analysis_id_space.py`、
  `tests/test_hard_constraints.py`）。**本轮只提交了自己的 4 个文件 + 本报告。**
