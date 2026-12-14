"""刻度重校变体旗（SCALE_RECAL_VARIANT）的单测 —— 钉住两件事 ✓ ✓

1. **旗 = None 与现制逐位一致**（回滚路径的硬保证）；
2. **旗 = X 时变体按公式生效**（乘子 / J 口径 / 曲线 / 覆盖合成三层）。

出处：`exp/scale_recal_experiment.py`（2026-12-14 离线穷举；门槛 1 判决
「可达上限 0.720 < 0.75」的达标路径）。

⚠️ **生产默认已翻**（2026-12-15 签字）：`SCALE_RECAL_VARIANT` 默认
`coverage_product`（γ=0）⇒ 基线**已动**（对外一致率 0.529 → 0.875、
对外假杀 10 → 0、真伤 0、假升 3，见 `exp/packs/组合验收与档位开关建议_20261215.md`
与 `exp/packs/立项卡G_A5A6实装_20261215.md`）✓ ✓
⇒ **回滚 = 改回 None**（本文件第 1 条钉住的那条路径）✓ ✓
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.scoring import (  # noqa: E402
    SCALE_RECAL_PRESETS,
    JudgementResult,
    aggregate,
    resolve_scale_recal,
)


# ---------------------------------------------------------------- 夹具


def _rows():
    """一组有代表性的判定结果：must/core/nice/plus × 满足/部分/未证明/门槛。"""
    return [
        # 5 条已判定（s=5/4/3/2/1），权重手动给（模拟归一化+地板后的生产权重）
        JudgementResult(req_code="R1", level="must", weight=0.30,
                        state="满足", score=5),
        JudgementResult(req_code="R2", level="core", weight=0.25,
                        state="满足", score=4),
        JudgementResult(req_code="R3", level="core", weight=0.15,
                        state="部分满足", score=3),
        JudgementResult(req_code="R4", level="nice", weight=0.10,
                        state="部分满足", score=2),
        # s=1：现制进 J、贡献 0；s1_excl 变体把它逐出 J
        JudgementResult(req_code="R5", level="nice", weight=0.10,
                        state="部分满足", score=1),
        # 未证明：不进 J，只压覆盖度
        JudgementResult(req_code="R6", level="plus", weight=0.10,
                        state="简历未证明", score=None),
    ]


def _levels():
    return ["must", "core", "core", "nice", "nice", "plus"]


def _weights():
    return [0.30, 0.25, 0.15, 0.10, 0.10, 0.10]


# ---------------------------------------------------------------- ① 旗 = None 逐位一致


class TestFlagNoneBitIdentical:
    def test_none_matches_current_formula_exactly(self):
        """旗缺省/None ⇒ 与现制公式**逐位相同**（手算对照，同序求和）✓✓。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        # 现制：J = R1..R5（R6 未证明）；与 aggregate 同序累加 ⇒ 逐位可比
        acc = 0.30 * 1.0 + 0.25 * 0.75 + 0.15 * 0.50 + 0.10 * 0.25 + 0.10 * 0.0
        denom = 0.30 + 0.25 + 0.15 + 0.10 + 0.10
        expected_score = 100.0 * acc / denom
        a_default = aggregate(rows, weights, levels)
        a_none = aggregate(rows, weights, levels, scale_recal_variant=None)
        assert a_none.score == expected_score          # 严格相等（逐位）
        assert a_default.score == a_none.score
        assert a_none.coverage == pytest.approx(0.90)
        assert a_none.score == pytest.approx(65.27777777777777)

    def test_none_is_untouched_by_flag_machinery(self):
        """None ⇒ 权重、J、贡献曲线、覆盖合成都走原路径（对象级对照）。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        a = aggregate(rows, weights, levels, scale_recal_variant=None)
        assert a.gate_conclusion == "可投"
        assert a.judged_codes == ["R1", "R2", "R3", "R4", "R5"]
        assert a.coverage_insufficient is False


# ---------------------------------------------------------------- ② 旗 = X 变体生效


class TestCoverageBlendPresets:
    def test_blend_075_formula(self):
        """coverage_blend_075：S_final = S × (0.75 + 0.25·C)。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        base = aggregate(rows, weights, levels)  # S=72.22…，C=0.90
        v = aggregate(rows, weights, levels, scale_recal_variant="coverage_blend_075")
        assert v.coverage == base.coverage  # γ 族不动覆盖度
        assert v.score == pytest.approx(base.score * (0.75 + 0.25 * 0.90))

    def test_blend_010_formula(self):
        """coverage_blend_010：S_final = S × (0.10 + 0.90·C)。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        base = aggregate(rows, weights, levels)
        v = aggregate(rows, weights, levels, scale_recal_variant="coverage_blend_010")
        assert v.score == pytest.approx(base.score * (0.10 + 0.90 * 0.90))

    def test_product_formula(self):
        """coverage_product：S_final = S × C（γ=0）。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        base = aggregate(rows, weights, levels)
        v = aggregate(rows, weights, levels, scale_recal_variant="coverage_product")
        assert v.score == pytest.approx(base.score * 0.90)


class TestGuardrailUnchanged:
    def test_coverage_floor_still_applies_under_flag(self):
        """覆盖度 < 0.40 ⇒ 依旧不出分（变体旗不动护栏）✓✓。

        护栏 2026-12-15 由 0.60 签字翻到 **0.40**（选项丙）⇒ 这里跟着改，
        但**「变体旗不动护栏」这条纪律不变** ✓ ✓（变体只改刻度，不改谁被挡）。
        """
        rows, weights, levels = _rows(), _weights(), _levels()
        # 把已判定项的权重压小 ⇒ 覆盖度跌破 0.40
        small = [0.15, 0.05, 0.05, 0.03, 0.02, 0.70]
        for name in ("coverage_blend_075", "coverage_product",
                     "coverage_blend_010"):
            v = aggregate(rows, small, levels, scale_recal_variant=name)
            assert v.score is None
            assert v.coverage_insufficient is True
            assert v.coverage == pytest.approx(0.30)


class TestWeightAndJudgedLayers:
    def test_level_multiplier_changes_coverage_and_score(self):
        """k1/k2 乘子层：must×2 抬 must 份额 ⇒ 覆盖度与分都按变体权重重算。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        # 手工按变体权重重算（与离线穷举 recompute 同一顺序）：
        # must(R1)×2 ⇒ 0.60；其余不变 ⇒ total = 1.20；J 权重 = 0.30+0.25+0.15+0.10+0.10
        vw = [0.60, 0.25, 0.15, 0.10, 0.10, 0.10]
        total = sum(vw)                       # 1.20
        jw = 0.60 + 0.25 + 0.15 + 0.10 + 0.10  # 1.20（R6 未证明）
        cov = jw / total                      # 1.0
        s = 100.0 * (0.60 * 1.0 + 0.25 * 0.75 + 0.15 * 0.50
                     + 0.10 * 0.25 + 0.10 * 0.0) / jw
        spec = {"k1": 2.0, "k2": 1.0, "gamma": 1.0}
        from app.services.scoring import aggregate as agg
        # 直接走 aggregate 的乘子层需要注册预设；这里用 monkeypatch 注册临时预设
        import app.services.scoring as sc
        sc.SCALE_RECAL_PRESETS["_test_k1"] = spec
        try:
            v = agg(rows, weights, levels, scale_recal_variant="_test_k1")
        finally:
            del sc.SCALE_RECAL_PRESETS["_test_k1"]
        assert v.coverage == pytest.approx(cov)
        assert v.score == pytest.approx(s)

    def test_s1_excl_removes_s1_from_judged(self):
        """s1_excl 层：s=1 逐出 J ⇒ 覆盖度与分子分母一起动。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        import app.services.scoring as sc
        sc.SCALE_RECAL_PRESETS["_test_s1x"] = {"s1_excl": True, "gamma": 1.0}
        try:
            v = aggregate(rows, weights, levels, scale_recal_variant="_test_s1x")
        finally:
            del sc.SCALE_RECAL_PRESETS["_test_s1x"]
        # R5（s=1，w=0.10）出 J ⇒ J 权重 0.80，覆盖度 0.80
        assert v.coverage == pytest.approx(0.80)
        assert v.judged_codes == ["R1", "R2", "R3", "R4"]
        assert v.score == pytest.approx(
            100.0 * (0.30 * 1.0 + 0.25 * 0.75 + 0.15 * 0.50 + 0.10 * 0.25) / 0.80)

    def test_contribution_curve_override(self):
        """曲线层：c2=0.125 ⇒ s=2 项的贡献减半。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        import app.services.scoring as sc
        sc.SCALE_RECAL_PRESETS["_test_curve"] = {"c2": 0.125, "gamma": 1.0}
        try:
            v = aggregate(rows, weights, levels, scale_recal_variant="_test_curve")
        finally:
            del sc.SCALE_RECAL_PRESETS["_test_curve"]
        expected = 100.0 * (0.30 * 1.0 + 0.25 * 0.75 + 0.15 * 0.50
                            + 0.10 * 0.125 + 0.10 * 0.0) / 0.90
        assert v.score == pytest.approx(expected)


# ---------------------------------------------------------------- ③ 旗名安全


class TestFlagNameSafety:
    def test_unknown_variant_raises(self):
        """未知旗名 ⇒ 直接抛错（不静默回退现制）✓✓。"""
        rows, weights, levels = _rows(), _weights(), _levels()
        with pytest.raises(ValueError):
            aggregate(rows, weights, levels, scale_recal_variant="no_such_variant")

    def test_registered_presets_resolve(self):
        for name in SCALE_RECAL_PRESETS:
            assert resolve_scale_recal(name) is not None
        assert resolve_scale_recal(None) is None
