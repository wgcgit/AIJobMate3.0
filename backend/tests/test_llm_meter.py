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
