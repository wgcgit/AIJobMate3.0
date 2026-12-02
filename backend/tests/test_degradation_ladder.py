"""降级阶梯 —— PRD §性能与成本

PRD §性能与成本：「若模型调用次数超预算，按以下阶梯降级：
**① 关闭边界加采；② 稳定性采样从 must + 前三项缩到 must 项；③ 仍超限则标记降级。**」

## 这个文件守的 ✓ ✓

1. **额度够 ⇒ 不降级** ✓ ✓（不白降级 ✓ ✓）
2. **① 真的关掉边界加采** ✓ ✓ —— 它不是一句注释，是一个**能看见的开关** ✓ ✓
3. **① 在「本就没开」时明说无事可做** ✓ ✓ —— 不假装做了动作 ✓ ✓
4. **② 缩到 must 项** ✓ ✓
5. **③ 仍不够 ⇒ 标降级** ✓ ✓
6. **阶梯关了就是关了** ✓ ✓（总开关 ✓ ✓）
7. **触发了哪几步看得见** ✓ ✓ —— 报告里写清楚 ✓ ✓

## 变异复现 ✓ ✓

每条用例都对应一处「把阶梯改回内联 if」的改法 ⇒ 改回去就红 ✓ ✓。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.services.degradation import (  # noqa: E402
    STEP_BOUNDARY,
    STEP_DEGRADED,
    STEP_SHRINK,
    plan_degradation,
)


SAMPLED = ["R01", "R02", "R03", "R04", "R05"]
MUST = ["R01", "R02"]


def _plan(**kw):
    base = dict(
        budget=60,
        used=0,
        sampled_codes=SAMPLED,
        must_codes=MUST,
        band_enabled=True,
        has_band_thresholds=True,
    )
    base.update(kw)
    return plan_degradation(**base)


class TestNoDegradationWhenTheBudgetIsEnough:
    """**额度够 ⇒ 一步都不降** ✓ ✓"""

    def test_a_generous_budget_fires_nothing(self):
        plan = _plan(budget=60, used=0)
        assert plan.steps == []
        assert plan.fired is False
        assert plan.sampled_codes == SAMPLED
        assert plan.band_enabled is True
        assert plan.degraded is False

    def test_a_generous_budget_says_nothing(self):
        """**没降级就别在报告里提** ✓ ✓ —— 那是噪声 ✓ ✗"""
        plan = _plan(budget=60, used=0)
        assert plan.notes == []


class TestStepOneBoundarySampling:
    """**① 关闭边界加采** ✓ ✓"""

    def test_step_one_turns_the_boundary_sampling_off(self):
        """⚠️ **变异复现** ✓ ✓ —— 把 ① 去掉，这��会红 ✓ ✗"""
        # 5 项 × 每项 4 次（边界加采开着）= 20 次；只剩 10 次 ⇒ 不够 ⇒ 降级
        plan = _plan(budget=60, used=50)
        assert STEP_BOUNDARY in plan.steps
        assert plan.band_enabled is False

    def test_step_one_says_what_it_did(self):
        """**看得见** ✓ ✓"""
        plan = _plan(budget=60, used=50)
        assert any("降级阶梯①" in n for n in plan.notes), plan.notes

    def test_step_one_is_a_no_op_when_the_band_is_off(self):
        """**本就没开 ⇒ 明说无事可做** ✓ ✓

        ⚠️ **不许假装做了动作** ✓ ✓ ——
        假装做了比不做好：排查的人会照着假线索找 ✓ ✗。

        ⚠️ **前提是阶梯确实触发了** ✓ ✓ ——
        额度够时**整条阶梯都不该动** ✓ ✓（连「无事可做」都不必说 ✓ ✓）。
        """
        # 只剩 2 次额度 ⇒ 5 项 × 2 次 = 10 次 ⇒ 不够 ⇒ 阶梯触发 ✓ ✓
        plan = _plan(budget=60, used=58, band_enabled=False)
        assert plan.fired, "额度不够却没降级"
        assert STEP_BOUNDARY not in plan.steps
        assert plan.band_enabled is False
        assert any("无事可做" in n for n in plan.notes), plan.notes

    def test_step_one_is_a_no_op_without_band_thresholds(self):
        """**没有档位线 ⇒ 没什么「近档位线」可加采** ✓ ✓"""
        plan = _plan(budget=60, used=58, has_band_thresholds=False)
        assert plan.fired, "额度不够却没降级"
        assert STEP_BOUNDARY not in plan.steps
        assert any("无事可做" in n for n in plan.notes), plan.notes

    def test_a_band_off_run_with_enough_budget_never_fires(self):
        """**档位关着 + 额度够 ⇒ 阶梯一步都不动** ✓ ✓（连说明都不留 ✓ ✓）"""
        plan = _plan(budget=60, used=0, band_enabled=False)
        assert plan.steps == []
        assert plan.notes == []


class TestStepTwoShrinkSampling:
    """**② 采样缩到 must 项** ✓ ✓"""

    def test_step_two_shrinks_to_must_items(self):
        """⚠️ **变异复现** ✓ ✓"""
        plan = _plan(budget=60, used=50)
        assert STEP_SHRINK in plan.steps
        assert plan.sampled_codes == MUST

    def test_step_two_says_how_many_items_were_dropped(self):
        plan = _plan(budget=60, used=50)
        assert any("降级阶梯②" in n for n in plan.notes), plan.notes
        assert any("5 项 → 2 项" in n for n in plan.notes), plan.notes

    def test_step_two_is_skipped_when_already_only_must_items(self):
        """**已经只剩 must 项 ⇒ ② 无事可做** ✓ ✓（别记一条假动作 ✓ ✓）"""
        plan = _plan(budget=60, used=50, sampled_codes=MUST)
        assert STEP_SHRINK not in plan.steps
        assert plan.sampled_codes == MUST


class TestStepThreeDegraded:
    """**③ 仍超限 ⇒ 标降级** ✓ ✓"""

    def test_step_three_fires_when_even_must_items_do_not_fit(self):
        """⚠️ **变异复现** ✓ ✓"""
        # 只剩 2 次额度，而 must 项要 2 项 × 2 次 = 4 次 ⇒ 不够
        plan = _plan(budget=60, used=58)
        assert STEP_DEGRADED in plan.steps
        assert plan.degraded is True

    def test_step_three_says_the_budget_numbers(self):
        plan = _plan(budget=60, used=58)
        assert any("预算不足" in n for n in plan.notes), plan.notes

    def test_step_three_does_not_fire_when_must_items_still_fit(self):
        """**缩完够用 ⇒ 不标降级** ✓ ✓"""
        # 剩 10 次：5 项 × 2 = 10 ⇒ 缩到 2 项 × 2 = 4 ⇒ 够 ⇒ 不降级
        plan = _plan(budget=60, used=50)
        assert STEP_DEGRADED not in plan.steps
        assert plan.degraded is False


class TestLadderSwitch:
    """**总开关** ✓ ✓"""

    def test_disabled_ladder_does_nothing(self):
        """⚠️ **变异复现** ✓ ✓"""
        plan = _plan(budget=60, used=58, enabled=False)
        assert plan.steps == []
        assert plan.degraded is False
        assert plan.sampled_codes == SAMPLED
        assert plan.band_enabled is True

    def test_disabled_ladder_says_so(self):
        plan = _plan(budget=60, used=58, enabled=False)
        assert any("降级阶梯已关闭" in n for n in plan.notes), plan.notes


class TestOrchestrationUsesTheLadder:
    """编排层**真的用的是这一份** ✓ ✓"""

    def test_the_orchestration_layer_imports_the_shared_implementation(self):
        """⚠️ **变异复现** ✓ ✓ —— 把阶梯改回内联 if，这里就红 ✓ ✗"""
        from pathlib import Path

        import app.services.analysis as analysis_mod

        src = Path(analysis_mod.__file__).read_text(encoding="utf-8")
        assert "plan_degradation" in src
        assert "from app.services.degradation import plan_degradation" in src
        # **内联的那份不能还在** ✓ ✓
        assert "sampling_band_enabled = False   # ①" not in src

    def test_the_ladder_switch_is_read_from_settings(self):
        """**总开关读配置** ✓ ✓"""
        from pathlib import Path

        import app.services.analysis as analysis_mod

        src = Path(analysis_mod.__file__).read_text(encoding="utf-8")
        assert "enabled=settings.DEGRADATION_LADDER_ENABLED" in src
