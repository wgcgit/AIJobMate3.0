## Task 3: 计量器加锁 + `high_cost` 阈值改成 40

**Files:**
- Modify: `backend/app/services/llm.py`（`CallMeter`、`chat_json`、`embed`、`LLMClient.__init__`）
- Modify: `backend/app/services/analysis.py`（成本统计）
- Modify: `backend/tests/test_llm_meter.py`

**Interfaces:**
- Consumes: 无
- Produces:
  ```python
  # llm.py
  @dataclass
  class CallMeter:
      calls: int = 0
      cached: int = 0
      prompt_tokens: int = 0
      completion_tokens: int = 0
      started_at: float = field(default_factory=time.monotonic)
      budget: int = 60
      warn_at: int = 45
      no_cache_at: int = 40

      @property
      def over_budget(self) -> bool: ...
      @property
      def near_budget(self) -> bool: ...
      @property
      def high_cost(self) -> bool: ...
      def try_call(self) -> bool: ...
      def record(self, usage: Any = None) -> None: ...
      def record_usage(self, usage: Any = None) -> None: ...
      def record_cached(self) -> None: ...
  ```

**背景（实现者必读）：**

两件事。

**(a) 计数不是原子的。** `self.calls += 1` 在并发下会丢计数，
超预算判断也会失准。逐项判定要并行 21 次调用，这个问题会立刻变成真的。

**(b) `high_cost` 的阈值接错了线。** PRD §性能与成本写的是
「单任务模型调用超过 **40** 次时，该次评分不写缓存，并在报告快照中标记 `high_cost=true`」。
而 `analysis.py` 里是 `result.high_cost = meter.over_budget`，
`over_budget` 是 `calls > 60` —— 于是这个标记在正常跑（40~60 次）时**永远不亮**。
`settings.LLM_CALL_NO_CACHE = 40` 这个常量已经定义了，**但全项目没有任何地方用它**。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_llm_meter.py` 末尾加：

```python
class TestConcurrency:
    """并发下计数不能丢。"""

    def test_parallel_records_do_not_lose_counts(self):
        """`self.calls += 1` 不是原子的 —— 并发下会丢。

        逐项判定要并行 21 次调用，这个问题会立刻变成真的。
        """
        from concurrent.futures import ThreadPoolExecutor

        m = CallMeter(budget=100, warn_at=80)

        def hit(_i):
            m.record(None)
            return True

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(hit, range(200)))

        assert m.calls == 200

    def test_try_call_respects_budget_atomically(self):
        """检查预算与计数必须在同一个锁里。

        「先检查再计数」在并发下会漏 —— N 个线程可能同时通过检查，
        于是超预算 N 次。
        """
        from concurrent.futures import ThreadPoolExecutor

        m = CallMeter(budget=10, warn_at=8)
        granted = []

        def try_one(_i):
            if m.try_call():
                granted.append(1)
            return True

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(try_one, range(50)))

        assert len(granted) == 10
        assert m.calls == 10


class TestHighCostThreshold:
    """PRD §性能与成本：超过 40 次就标 high_cost。"""

    def test_high_cost_is_false_below_40(self):
        m = CallMeter(budget=60, warn_at=45, no_cache_at=40)
        for _ in range(40):
            m.record(None)
        assert m.high_cost is False

    def test_high_cost_is_true_above_40(self):
        m = CallMeter(budget=60, warn_at=45, no_cache_at=40)
        for _ in range(41):
            m.record(None)
        assert m.high_cost is True

    def test_high_cost_is_not_the_same_as_over_budget(self):
        """41 次：high_cost 为真，但没超 60 的硬上限。"""
        m = CallMeter(budget=60, warn_at=45, no_cache_at=40)
        for _ in range(41):
            m.record(None)
        assert m.high_cost is True
        assert m.over_budget is False

    def test_default_no_cache_at_is_40(self):
        assert CallMeter().no_cache_at == 40
```

- [ ] **Step 2: 跑测试确认失败**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_llm_meter.py -q
```
Expected: FAIL —— `AttributeError: 'CallMeter' object has no attribute 'try_call'`

- [ ] **Step 3: 实现加锁与阈值**

把 `backend/app/services/llm.py` 的 `CallMeter` 整个类替换成：

```python
@dataclass
class CallMeter:
    """调用计量：区分「调用次数」与「成本」两件事

    **必须线程安全。** 逐项判定会并行发起几十次模型调用，
    `self.calls += 1` 不是原子的 —— 并发下会丢计数，
    超预算判断也会失准（漏判 = 真超预算）。
    """

    calls: int = 0
    cached: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    started_at: float = field(default_factory=time.monotonic)
    budget: int = 60
    warn_at: int = 45
    no_cache_at: int = 40
    _lock: threading.Lock = field(
        default_factory=threading.Lock, repr=False, compare=False
    )

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def over_budget(self) -> bool:
        with self._lock:
            return self.calls > self.budget

    @property
    def near_budget(self) -> bool:
        with self._lock:
            return self.calls >= self.warn_at

    @property
    def high_cost(self) -> bool:
        """PRD §性能与成本：「单任务模型调用超过 40 次时，
        该次评分不写缓存，并在报告快照中标记 high_cost=true」。

        之前 `analysis.py` 里是 `result.high_cost = meter.over_budget`，
        而 `over_budget` 是 `calls > 60` —— 于是这个标记
        在正常跑（40~60 次）时永远不亮。
        """
        with self._lock:
            return self.calls > self.no_cache_at

    def try_call(self) -> bool:
        """原子地检查预算并占一个名额。

        **检查与计数必须在同一个锁里。** 「先检查再计数」在并发下会漏 ——
        N 个线程可能同时通过检查，于是超预算 N 次。

        **语义：最多放行 `budget` 次调用。** `calls >= budget` 就拒绝，
        所以第 61 次（预算 60）在发出前就被挡下。

        **与 `over_budget` 的关系**：`over_budget` 是 `calls > budget`，
        保留旧语义不动 —— `tests/test_pipeline.py::test_over_budget_marks_degraded`
        直接把 `meter.calls` 设成 61 来断言它。走 `try_call()` 的正常路径下
        `calls` 不会超过 `budget`，所以 `over_budget` 平时恒为假；
        预算耗尽的表现变成了**这一次调用抛 `LLMBudgetExceeded`**，
        由调用方兜底（逐项判定那边就是单条退回纯计算）。

        返回 True 表示名额已占；False 表示已超预算。
        """
        with self._lock:
            if self.calls >= self.budget:
                return False
            self.calls += 1
            return True

    def record(self, usage: Optional[Any] = None) -> None:
        """记一次调用与 token 用量。

        **`usage` 不一定是字典** —— OpenAI SDK 返回的是 pydantic 模型
        （`CompletionUsage`），按字典 `.get()` 会直接抛
        `AttributeError: 'CompletionUsage' object has no attribute 'get'`。
        之前没暴露，是因为所有测试都用桩模型、`usage` 恒为 None，
        而 `.env` 里的 key 是占位串 —— 一次真实调用都没发生过。

        所以这里两种形状都接：字典按 key 取，模型按属性取。
        """
        with self._lock:
            self.calls += 1
            if usage:
                self.prompt_tokens += _usage_value(usage, "prompt_tokens")
                self.completion_tokens += _usage_value(usage, "completion_tokens")

    def record_usage(self, usage: Optional[Any] = None) -> None:
        """只记 token 用量，不记调用次数。

        配合 `try_call()`：名额在发起调用前就占了，
        调用结束后只补 token。
        """
        if not usage:
            return
        with self._lock:
            self.prompt_tokens += _usage_value(usage, "prompt_tokens")
            self.completion_tokens += _usage_value(usage, "completion_tokens")

    def record_cached(self) -> None:
        """记一次缓存命中。"""
        with self._lock:
            self.cached += 1

    def to_dict(self) -> dict:
        return {
            "calls": self.calls,
            "cached": self.cached,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "elapsed_seconds": round(self.elapsed, 2),
            "over_budget": self.over_budget,
            "near_budget": self.near_budget,
            "high_cost": self.high_cost,
            "budget": self.budget,
        }
```

在文件顶部加 import：

```python
import threading
```

把 `chat_json` 里的预算检查与记账改成：

```python
        # 名额在发起调用前就占掉 —— 检查与计数必须在同一个锁里，
        # 否则并发下会超预算。
        if not self.meter.try_call():
            raise LLMBudgetExceeded(
                f"已用 {self.meter.calls} 次调用，超出预算 {self.meter.budget}"
            )
```

并把调用后的

```python
        self.meter.record(getattr(response, "usage", None))
```

改成

```python
        self.meter.record_usage(getattr(response, "usage", None))
```

把 `embed()` 里的

```python
            self.meter.cached += 1
```

改成

```python
            self.meter.record_cached()
```

把 `LLMClient.__init__` 里的

```python
        self.meter = meter or CallMeter(
            budget=settings.LLM_CALL_BUDGET,
            warn_at=settings.LLM_CALL_WARN,
        )
```

改成

```python
        self.meter = meter or CallMeter(
            budget=settings.LLM_CALL_BUDGET,
            warn_at=settings.LLM_CALL_WARN,
            no_cache_at=settings.LLM_CALL_NO_CACHE,
        )
```

- [ ] **Step 4: 改 `analysis.py` 的 `high_cost` 取值**

在 `backend/app/services/analysis.py` 的成本统计段把

```python
        result.high_cost = meter.over_budget
```

改成

```python
        # PRD §性能与成本：超过 40 次就标 high_cost（并据此不写缓存）。
        # 之前取的是 over_budget（>60），于是这个标记在正常跑时永远不亮。
        result.high_cost = meter.high_cost
```

**下面那两行 `if meter.over_budget:` 保持不动。**
走 `try_call()` 的正常路径下 `calls` 不会超过 `budget`，
所以那个分支平时不触发；预算耗尽的表现变成了
**那一次调用抛 `LLMBudgetExceeded`** → 逐项判定那边单条退回纯计算 →
失败说明进 `notes` → 超过半数就标 `degraded`。
两条路径合起来仍然覆盖「超预算要降级」这个语义。

- [ ] **Step 5: 跑测试确认通过**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/test_llm_meter.py -q
```
Expected: PASS（8 + 6 = 14 条）

- [ ] **Step 6: 跑全量测试**

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```
Expected: PASS —— 315 条

- [ ] **Step 7: 提交**

```bash
git add backend/app/services/llm.py backend/app/services/analysis.py \
        backend/tests/test_llm_meter.py
git commit -m "fix(计量): 计量器加锁，high_cost 阈值接到 PRD 说的 40

**计数不是原子的。** self.calls += 1 在并发下会丢计数，
超预算判断也会失准。逐项判定要并行 21 次调用，
这个问题会立刻从「理论隐患」变成「真超预算」。

改成 try_call()：检查预算与占名额在同一个锁里。
「先检查再计数」在并发下会漏 —— N 个线程可能同时通过检查，
于是超预算 N 次。

**high_cost 的阈值接错了线。** PRD §性能与成本写的是
「超过 40 次时标记 high_cost=true」，而代码里是
result.high_cost = meter.over_budget，over_budget 是 calls > 60 ——
于是这个标记在正常跑（40~60 次）时永远不亮。
settings.LLM_CALL_NO_CACHE = 40 这个常量早就定义了，
但全项目没有任何地方用它。

Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>"
```

---

