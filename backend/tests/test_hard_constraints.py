"""PRD 里的**数字**钉死 —— 改了就得改测试 ✓ ✓

## 为什么要有这个文件 ✓

**这些数字写在 PRD 里，也写在 `app/core/config.py` 里** ✓ ✓
→ 但**没有任何一条用例断言它们** ✓ ✗
→ 有人把 `LLM_CALL_BUDGET` 从 60 改成 600 ✓ ✗
→ **所有用例照样全绿** ✓ ✗ → **预算悄悄翻了十倍** ✓ ✗
→ 而 PRD 里那个数是**有代价的** ✓ ✓（60 次是成本上限 ✓ ✗ → 600 次就是十倍的钱 ✓ ✗）。

同理：**覆盖度护栏 0.60** 改成 0.30 ✓ ✗ → 「证据不足不出分」这条护栏就废了 ✓ ✗
→ 而**没有任何用例会红** ✓ ✗。

## 这类测试的性质 ⚠️

**它天生就是绿的** ✓ ✓ —— 它**不测行为**，它**锁数值** ✓ ✓
→ 所以它**不是** TDD 意义上的「先红后绿」✓ ✗
→ 它的价值在**将来**：改了数值 → **当场红** ✓ ✓
→ 并且红的时候**指着 PRD 那一行** ✓ ✓ → 改的人**看得见规格** ✓ ✓。

## 一条条对应的 PRD 位置 ✓

| 断言 | PRD |
|---|---|
| `LLM_CALL_BUDGET == 60` | §性能与成本：「单任务总调用数上限 **60**」✓ |
| `LLM_CALL_WARN == 45` | §性能与成本：「超过 **45** 次时置软告警」✓ |
| `COVERAGE_FLOOR == 0.40` | §聚合与护栏 + §护栏表：「覆盖度护栏 \| **0.40**」✓（2026-12-15 签字 0.60→0.40） |
| `MUST_WEIGHT_FLOOR == 0.40` | §权重：「归一化后 must 项权重合计不得低于 **0.40**」✓ |
| `REQUIRED_SIGNALS_HIT == 2` | §三态判定：五档锚定表里「命中信号 **≥2**」✓ |
"""

import pytest

from app.core.config import settings


class TestPrdNumbersArePinned:
    """PRD 里的数字，改了就得改这里 —— 并且看得见 PRD 那一行。"""

    def test_llm_call_budget_is_60(self):
        """PRD §性能与成本：单任务总调用数上限 60。"""
        assert settings.LLM_CALL_BUDGET == 60, (
            "模型调用上限被改了 —— PRD §性能与成本写的是 60。"
            "要改的话先改 PRD，别只改代码。"
        )

    def test_llm_call_warn_is_45(self):
        """PRD §性能与成本：超过 45 次置软告警。"""
        assert settings.LLM_CALL_WARN == 45, (
            "软告警阈值被改了 —— PRD §性能与成本写的是 45。"
        )

    def test_coverage_floor_is_040(self):
        """PRD §聚合与护栏：覆盖度低于 0.40 时只出矩阵，不出分数。

        2026-12-15 签字（选项丙）：0.60 → **0.40**，与 γ=0.1、判定层四件同窗。
        """
        assert abs(settings.COVERAGE_FLOOR - 0.40) < 1e-9, (
            "覆盖度护栏被改了 —— PRD 写的是 0.40（2026-12-15 签字）。"
            "要改回 0.60 的话先改 PRD，别只改代码。"
        )

    def test_must_weight_floor_is_040(self):
        """PRD §权重：归一化后 must 项权重合计不得低于 0.40。"""
        assert abs(settings.MUST_WEIGHT_FLOOR - 0.40) < 1e-9, (
            "must 地板被改了 —— PRD §权重写的是 0.40。"
        )

    def test_required_signals_hit_is_2(self):
        """PRD §三态判定：五档锚定表里「命中信号 ≥2」是分档的门槛。"""
        assert settings.REQUIRED_SIGNALS_HIT == 2, (
            "命中信号数门槛被改了 —— PRD §三态判定的锚定表写的是 2。"
        )


class TestMeterIsWiredToThoseNumbers:
    """配置里的数**真的**被用上了 ✓ —— 不是配了但没接 ✓ ✓

    ⚠️ **这一条才可能是红的** ✓ ✓ —— 它测的是**接线** ✓ ✓
    → 有人把 `CallMeter(budget=600, ...)` 写死 ✓ ✗
    → 配置里那个 60 就**形同虚设** ✓ ✗ → **而配置本身看不出问题** ✓ ✗。
    """

    def test_llm_client_meter_uses_configured_budget(self, monkeypatch):
        """`LLMClient` 的计量器必须用配置里的数，不是写死的。"""
        monkeypatch.setattr(settings, "OPENAI_API_KEY", "test-key")

        from app.services.llm import LLMClient

        llm = LLMClient()
        assert llm.meter.budget == settings.LLM_CALL_BUDGET
        assert llm.meter.warn_at == settings.LLM_CALL_WARN
