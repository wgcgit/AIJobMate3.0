"""调用计量 —— token 用量统计

**这里测的东西是被一次真实调用逼出来的。**

OpenAI SDK 返回的 `usage` 是 pydantic 模型（`CompletionUsage`），
按字典 `.get()` 会直接抛
`AttributeError: 'CompletionUsage' object has no attribute 'get'`。

之前一直没暴露：所有测试都用桩模型，`usage` 恒为 None；
而 `.env` 里的 API key 是占位串，一次真实调用都没发生过 ——
计量这条路径在真机上从来没跑过。

所以两种形状都要锁住：SDK 的模型形状、桩给的字典形状。
"""

from dataclasses import dataclass

from app.services.llm import CallMeter, _usage_value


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
