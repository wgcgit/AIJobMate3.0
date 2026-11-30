"""调用计量 —— token 用量统计

**这里测的东西是被一次真实调用逼出来的。**

OpenAI SDK 返回的 `usage` 是 pydantic 模型（`CompletionUsage`），
按字典 `.get()` 会直接抛
`AttributeError: 'CompletionUsage' object has no attribute 'get'`。

之前一直没暴露：所有测试都用桩模型，`usage` 恒为 None；
而 `.env` 里的 API key 是占位串，一次真实调用都没发生过 ——
计量这条路径在真机上从来没跑过。

所以两种形状都要锁住：SDK 的模型形状、桩给的字典形状。

**并发这块的教训**：第一版的并发用例只是「多开几个线程多打几次」，
评审拿一个**故意非原子**的 `CallMeter`（没有锁、检查与计数分开）跑
20 次 / 50 次（`sys.setswitchinterval(1e-9)`），**零失败** ——
也就是说它们根本抓不到自己要抓的 bug。

所以这里的并发用例分两类：
- **白盒确定性**：主线程占住锁，工作线程必须被挡住。不依赖 GIL 调度。
- **撑开窗口**：读 `calls` 时故意慢一点，让「检查→计数」的窗口可观测，
  于是非原子实现必然露馅。
"""

from dataclasses import dataclass
import copy
import dataclasses
import sys
import threading
import time

import pytest

from app.services.llm import (
    CallMeter,
    LLMBudgetExceeded,
    LLMClient,
    LLMTimeout,
    _usage_value,
)


@dataclass
class _FakeUsage:
    """模拟 SDK 的 CompletionUsage —— 属性访问，不是字典。"""
    prompt_tokens: int = 0
    completion_tokens: int = 0


class TestCallMeter:

    def test_dict_usage(self):
        m = CallMeter()
        m.record({"prompt_tokens": 10, "completion_tokens": 5})
        assert m.calls == 1
        assert m.prompt_tokens == 10
        assert m.completion_tokens == 5

    def test_model_usage(self):
        """SDK 的形状 —— 之前就是在这里崩的。"""
        m = CallMeter()
        m.record(_FakeUsage(prompt_tokens=242, completion_tokens=19))
        assert m.calls == 1
        assert m.prompt_tokens == 242
        assert m.completion_tokens == 19

    def test_none_usage_still_counts_call(self):
        m = CallMeter()
        m.record(None)
        assert m.calls == 1
        assert m.prompt_tokens == 0

    def test_partial_usage(self):
        """只有 prompt_tokens 的形状也不能崩。"""
        m = CallMeter()
        m.record({"prompt_tokens": 7})
        assert m.calls == 1
        assert m.prompt_tokens == 7
        assert m.completion_tokens == 0

    def test_garbage_values_do_not_crash(self):
        m = CallMeter()
        m.record({"prompt_tokens": "不是数字", "completion_tokens": None})
        assert m.calls == 1
        assert m.prompt_tokens == 0
        assert m.completion_tokens == 0


class TestUsageValue:

    def test_dict_shape(self):
        assert _usage_value({"prompt_tokens": 3}, "prompt_tokens") == 3

    def test_model_shape(self):
        assert _usage_value(_FakeUsage(prompt_tokens=4), "prompt_tokens") == 4

    def test_missing_field(self):
        assert _usage_value({}, "prompt_tokens") == 0
        assert _usage_value(_FakeUsage(), "prompt_tokens") == 0
        assert _usage_value(None, "prompt_tokens") == 0


class _SlowReadMeter(CallMeter):
    """读 `calls` 时故意慢一点 —— 把「检查→计数」的窗口撑开。

    窗口够宽，**非原子**实现（检查在锁外）就会让所有线程同时读到同一个
    旧值，于是全都通过检查 → 超发 / 丢计数。
    原子实现里读与写都在锁里，线程被串行化 → 结果正确。

    注意是**先取值再睡**：睡完再取的话，值可能已经被别的线程改了。
    """

    def __getattribute__(self, name):
        value = object.__getattribute__(self, name)
        if name == "calls":
            time.sleep(0.005)
        return value


class TestConcurrency:
    """并发下计数不能丢，预算不能被超发。

    **每条用例都必须对「没有锁 / 检查与计数被拆开」的实现敏感。**
    """

    # ------------------------------------------------------------ 白盒确定性

    def test_try_call_blocks_until_lock_is_released(self):
        """`try_call` 必须在锁上排队 —— 不依赖 GIL 调度，确定性。

        去掉锁（或把检查与计数拆到锁的两侧）时，工作线程会立刻完成，
        `not done.wait(0.3)` 为假 → 这条用例红。
        """
        m = CallMeter(budget=60)
        m._lock.acquire()
        done = threading.Event()

        def worker():
            m.try_call()
            done.set()

        t = threading.Thread(target=worker)
        t.start()
        try:
            assert not done.wait(0.3), (
                "try_call 没有等锁 —— 检查与计数不在同一个临界区里"
            )
        finally:
            m._lock.release()
        assert done.wait(2.0), "放锁之后 try_call 应当立刻完成"
        t.join()
        assert m.calls == 1

    def test_record_blocks_until_lock_is_released(self):
        """`record` 的「读—加—写」也必须在锁里。"""
        m = CallMeter(budget=1000)
        m._lock.acquire()
        done = threading.Event()

        def worker():
            m.record(None)
            done.set()

        t = threading.Thread(target=worker)
        t.start()
        try:
            assert not done.wait(0.3), "record 没有等锁 —— 计数会丢"
        finally:
            m._lock.release()
        assert done.wait(2.0)
        t.join()
        assert m.calls == 1

    def test_record_usage_blocks_until_lock_is_released(self):
        """`record_usage` 的 token 累加也必须在锁里。"""
        m = CallMeter(budget=1000)
        m._lock.acquire()
        done = threading.Event()

        def worker():
            m.record_usage(_FakeUsage(prompt_tokens=5, completion_tokens=1))
            done.set()

        t = threading.Thread(target=worker)
        t.start()
        try:
            assert not done.wait(0.3), "record_usage 没有等锁 —— token 会丢"
        finally:
            m._lock.release()
        assert done.wait(2.0)
        t.join()
        assert m.prompt_tokens == 5
        assert m.completion_tokens == 1

    # ------------------------------------------------------------ 屏障放行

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

    def test_parallel_records_do_not_lose_counts_under_barrier(self):
        """同样的覆盖，但用屏障同时放行 + 撑开的窗口。

        非原子实现下所有线程会读到同一个 `calls`，于是**丢计数**。
        """
        n = 32
        m = _SlowReadMeter(budget=1000, warn_at=800)
        barrier = threading.Barrier(n)

        def hit(_i):
            barrier.wait()
            m.record(None)

        threads = [threading.Thread(target=hit, args=(i,)) for i in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert m.calls == n

    def test_try_call_respects_budget_atomically(self):
        """检查预算与计数必须在同一个锁里。

        「先检查再计数」在并发下会漏 —— N 个线程可能同时通过检查，
        于是超预算 N 次。这里用屏障同时放行，把窗口拉到最大。
        """
        n, budget = 32, 16
        m = CallMeter(budget=budget, warn_at=8)
        barrier = threading.Barrier(n)
        granted = []
        lock = threading.Lock()

        def try_one(_i):
            barrier.wait()
            if m.try_call():
                with lock:
                    granted.append(1)

        old = sys.getswitchinterval()
        sys.setswitchinterval(1e-9)
        try:
            threads = [threading.Thread(target=try_one, args=(i,)) for i in range(n)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        finally:
            sys.setswitchinterval(old)

        assert len(granted) == budget
        assert m.calls == budget

    def test_budget_check_and_increment_are_one_critical_section(self):
        """检查与计数必须在**同一个**临界区里。

        与上面那条的区别：这一条抓的是「检查在锁外、计数在锁里」的
        那种半吊子实现 —— 那种实现整把锁还在，但预算照样会被超发。

        手法：读 `calls` 变慢，让「读到旧值」和「写回新值」之间拉出空档。
        - 原子实现：读与写都在锁里 → 串行 → 恰好 `budget` 个名额
        - 检查在锁外：所有线程同时读到旧值 → 全通过 → 超发
        """
        n, budget = 16, 4
        m = _SlowReadMeter(budget=budget, warn_at=2)
        barrier = threading.Barrier(n)
        granted = []
        lock = threading.Lock()

        def try_one(_i):
            barrier.wait()
            if m.try_call():
                with lock:
                    granted.append(1)

        threads = [threading.Thread(target=try_one, args=(i,)) for i in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(granted) == budget, "预算被超发 —— 检查与计数没有在同一个临界区"
        assert m.calls == budget


class TestBudgetExhaustionSignal:
    """预算耗尽要有一个**确切、可查**的信号。

    之前 `over_budget` 只有 `calls > budget` 一个口径，而 `try_call`
    在 `calls >= budget` 时就拒绝 —— 于是正常路径下它恒为假，
    `analysis.py` 里「超预算 → 降级」那段成了死代码。
    """

    def test_exactly_budget_used_is_not_over_budget(self):
        """正好用满、一次都没被拒 → 不是超预算（不能误标降级）。"""
        m = CallMeter(budget=60, warn_at=45, no_cache_at=40)
        for _ in range(60):
            assert m.try_call() is True
        assert m.calls == 60
        assert m.over_budget is False
        assert m.near_budget is True

    def test_refused_call_makes_over_budget_true(self):
        """需要第 `budget + 1` 次而被拒 → 预算耗尽，`over_budget` 为真。"""
        m = CallMeter(budget=3)
        assert m.try_call() is True
        assert m.try_call() is True
        assert m.try_call() is True
        assert m.over_budget is False

        assert m.try_call() is False  # 第 4 次被拒
        assert m.over_budget is True
        assert m.calls == 3  # 被拒不占名额

    def test_refused_call_consumes_no_slot(self):
        m = CallMeter(budget=1)
        assert m.try_call() is True
        assert m.try_call() is False
        assert m.calls == 1
        assert m.prompt_tokens == 0

    def test_refusal_is_visible_in_to_dict(self):
        m = CallMeter(budget=1)
        m.try_call()
        m.try_call()
        d = m.to_dict()
        assert d["calls"] == 1
        assert d["over_budget"] is True
        assert d["refused"] is True

    def test_no_refusal_means_no_refusal_flag(self):
        m = CallMeter(budget=2)
        m.try_call()
        m.try_call()
        d = m.to_dict()
        assert d["over_budget"] is False
        assert d["refused"] is False


class TestMeterIsCopyable:
    """计量器得能被 `asdict` / `deepcopy` / `replace` 处理。

    之前锁是 `init=True` 的 dataclass 字段：`asdict` 与 `deepcopy` 直接
    `TypeError: cannot pickle '_thread.lock' object`，`replace()` 还会
    把原对象的锁**共享**给新对象。
    """

    def test_asdict_works(self):
        m = CallMeter()
        m.record(None)
        d = dataclasses.asdict(m)
        assert d["calls"] == 1

    def test_deepcopy_works(self):
        m = CallMeter()
        m.record(None)
        c = copy.deepcopy(m)
        assert c.calls == 1
        assert c._lock is not m._lock

    def test_replace_gets_a_new_lock(self):
        m = CallMeter(budget=10)
        m2 = dataclasses.replace(m, budget=20)
        assert m2.budget == 20
        assert m2._lock is not m._lock

    def test_two_meters_do_not_share_a_lock(self):
        a = CallMeter()
        b = CallMeter()
        assert a._lock is not b._lock


class TestRealClientBudgetPath:
    """真实 `LLMClient.chat_json` 的预算路径。

    之前所有测预算的用例都用的假 LLM —— 它自己 override 了 `chat_json`，
    于是真实现（`try_call` → `record_usage` 的配对、被拒时抛
    `LLMBudgetExceeded`）一次都没跑过。这里把 OpenAI 客户端打桩。
    """

    @staticmethod
    def _stub_openai(monkeypatch, records, error=None):
        class _Message:
            def __init__(self, content):
                self.content = content

        class _Choice:
            def __init__(self, content):
                self.message = _Message(content)

        class _Response:
            def __init__(self, content, usage):
                self.choices = [_Choice(content)]
                self.usage = usage

        class _Completions:
            def create(self, **kwargs):
                records.append(kwargs)
                if error is not None:
                    raise error
                return _Response(
                    '{"ok": true}', _FakeUsage(prompt_tokens=3, completion_tokens=2)
                )

        class _Chat:
            def __init__(self):
                self.completions = _Completions()

        class _StubOpenAI:
            def __init__(self, **kwargs):
                self.chat = _Chat()
                self.embeddings = None

        monkeypatch.setattr("app.services.llm.OpenAI", _StubOpenAI)

    def test_budget_refusal_raises_without_issuing_request(self, monkeypatch):
        records = []
        self._stub_openai(monkeypatch, records)
        client = LLMClient(meter=CallMeter(budget=2))

        assert client.chat_json("sys", "usr") == {"ok": True}
        assert client.chat_json("sys", "usr") == {"ok": True}
        assert len(records) == 2

        with pytest.raises(LLMBudgetExceeded):
            client.chat_json("sys", "usr")

        assert len(records) == 2, "被拒的那次不应该发出请求"
        assert client.meter.calls == 2
        assert client.meter.over_budget is True
        assert client.meter.prompt_tokens == 6

    def test_failed_call_still_consumes_its_slot(self, monkeypatch):
        records = []
        self._stub_openai(monkeypatch, records, error=RuntimeError("boom"))
        client = LLMClient(meter=CallMeter(budget=2))

        with pytest.raises(RuntimeError):
            client.chat_json("sys", "usr")

        assert len(records) == 1
        assert client.meter.calls == 1, "失败的调用也已经占了名额"
        assert client.meter.prompt_tokens == 0

    def test_timeout_consumes_slot_and_raises_llm_timeout(self, monkeypatch):
        class FakeTimeoutError(Exception):
            pass

        records = []
        self._stub_openai(monkeypatch, records, error=FakeTimeoutError("too slow"))
        client = LLMClient(meter=CallMeter(budget=2))

        with pytest.raises(LLMTimeout):
            client.chat_json("sys", "usr")

        assert client.meter.calls == 1
        assert client.meter.over_budget is False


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
