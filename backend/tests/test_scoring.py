"""scoring 模块的单元测试 —— 覆盖 PRD §验收 用例 1a/1b/1c/4/11/12/13/14 与六条修补

纯计算测试，不依赖数据库与 LLM。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.services.scoring import (  # noqa: E402
    BASE_WEIGHT,
    E_MAX,
    E_MIN,
    JudgementResult,
    aggregate,
    apply_must_floor,
    apply_user_coefficients,
    assert_level_order,
    assign_band,
    demote_level,
    evidence_coefficient,
    must_ratio,
    normalize,
    raw_weight,
    solve_floor_coefficient,
    validate_state_score,
)


# ---------------------------------------------------------------- 修补 1：权重去共线


class TestWeightDecorrelation:
    def test_nice_with_must_wording_does_not_beat_core(self):
        """PRD 用例 11：nice 项措辞含「必须」，core 项措辞含「了解」→ core 必须更大。

        原版 B*P*F*M 会让 nice(1.0*1.0*1.0*1.3=1.30) 反超 core(2.0*1.0*1.0*0.6=1.20)。
        """
        nice_w, _ = raw_weight("nice", "要求段", 1, "必须")
        core_w, _ = raw_weight("core", "要求段", 1, "了解")
        assert core_w > nice_w, f"core {core_w} 应大于 nice {nice_w}"

    def test_level_order_always_holds(self):
        """任意段落/次数/措辞组合下，层级序都成立。"""
        for paragraph in ["职责段", "要求段", "公司介绍", "福利与其他"]:
            for count in [1, 2, 5, 20]:
                for wording in ["必须", "优先", "了解"]:
                    w_must, _ = raw_weight("must", paragraph, count, wording)
                    w_core, _ = raw_weight("core", paragraph, count, wording)
                    w_nice, _ = raw_weight("nice", paragraph, count, wording)
                    w_plus, _ = raw_weight("plus", paragraph, count, wording)
                    assert w_must > w_core > w_nice > w_plus, (
                        f"{paragraph}/{count}/{wording}: "
                        f"{w_must:.4f} {w_core:.4f} {w_nice:.4f} {w_plus:.4f}"
                    )

    def test_e_is_clamped(self):
        """E 必须落在 [0.85, 1.15]。"""
        for paragraph in ["职责段", "要求段", "公司介绍", "福利与其他"]:
            for count in [1, 3, 50]:
                for wording in ["必须", "优先", "了解"]:
                    e = evidence_coefficient(paragraph, count, wording)
                    assert E_MIN <= e <= E_MAX

    def test_e_boundary_values_are_reachable(self):
        """clamp 的上下界确实会被触及，否则区间选得没意义。"""
        # 公司介绍(0.92) * 了解(0.92) * 1 = 0.8464 < 0.85 → 被抬到下界
        assert evidence_coefficient("公司介绍", 1, "了解") == pytest.approx(E_MIN)
        # 职责段(1.0) * 必须(1.08) * F(上限1.10) = 1.188 > 1.15 → 被压到上界
        assert evidence_coefficient("职责段", 50, "必须") == pytest.approx(E_MAX)

    def test_assert_level_order_raises_on_violation(self):
        with pytest.raises(ValueError, match="层级序被破坏"):
            assert_level_order([("core", 1.0), ("nice", 2.0)])

    def test_assert_level_order_passes_on_valid(self):
        assert_level_order([("must", 3.0), ("core", 2.0), ("nice", 1.0)])

    def test_demote_level(self):
        assert demote_level("must") == "core"
        assert demote_level("core") == "nice"
        assert demote_level("nice") == "plus"
        assert demote_level("plus") == "plus"   # 已是最底层，不再降


# ---------------------------------------------------------------- 修补 2：must 地板


class TestMustFloor:
    def test_coefficient_solves_equation_exactly(self):
        """k = 1.5M/O 一步精确达标。"""
        M, O = 16.2, 50.0
        k = solve_floor_coefficient(M, O)
        assert k is not None
        assert M / (M + k * O) == pytest.approx(0.40, abs=1e-12)

    def test_old_fixed_coefficient_0_75_would_fail(self):
        """原版写死 0.75 一次压缩不够——这是修补 2 的动机。"""
        M, O = 16.2, 50.0
        assert M / (M + 0.75 * O) < 0.40          # 老办法达不到
        k = solve_floor_coefficient(M, O)
        assert M / (M + k * O) == pytest.approx(0.40, abs=1e-12)   # 新办法达标

    def test_floor_not_triggered_when_already_above(self):
        M, O = 40.0, 50.0
        assert M / (M + O) >= 0.40
        assert solve_floor_coefficient(M, O) is None

    def test_floor_noop_on_boundary_conditions(self):
        """O=0（全是 must）或 M=0（无 must）时不触发。"""
        assert solve_floor_coefficient(10.0, 0.0) is None
        assert solve_floor_coefficient(0.0, 10.0) is None

    def test_apply_floor_raises_must_ratio_to_exactly_floor(self):
        levels = ["must"] * 5 + ["nice"] * 50
        weights = [3.9] * 5 + [0.8] * 50
        normed, k, anomaly = apply_must_floor(levels, weights)
        assert k is not None
        assert must_ratio(levels, normed) == pytest.approx(0.40, abs=1e-12)
        assert anomaly is False

    def test_floor_anomaly_flag_when_k_below_quarter(self):
        """k < 0.25 说明单个 must 项压倒全部其余要求，属结构化异常。"""
        levels = ["must"] + ["nice"] * 100
        weights = [3.0] + [1.0] * 100
        _, k, anomaly = apply_must_floor(levels, weights)
        assert k is not None and k < 0.25
        assert anomaly is True

    def test_floor_preserves_must_items(self):
        """压缩只作用于非 must 项，must 项权重占比提升。"""
        levels = ["must"] * 3 + ["core"] * 10
        weights = [3.0] * 3 + [2.0] * 10
        normed, _, _ = apply_must_floor(levels, weights)
        assert sum(w for lv, w in zip(levels, normed) if lv == "must") == pytest.approx(0.40, abs=1e-12)


# ---------------------------------------------------------------- 用户系数


class TestUserCoefficients:
    def test_coefficient_only_applies_to_non_gate_non_must(self):
        """PRD 用例 7：门槛项与 must 项不可调。

        系数以 req_code 为键 —— 用户调的是某一条要求，不是一整个层级。
        """
        levels = ["must", "core", "nice"]
        weights = [3.0, 2.0, 1.0]
        is_gate = [True, True, False]
        codes = ["R01", "R02", "R03"]
        out = apply_user_coefficients(
            levels, weights, {"R02": 1.5, "R03": 1.5}, is_gate, req_codes=codes
        )
        assert out[0] == 3.0    # must 不动
        assert out[1] == 2.0    # 门槛项不动
        assert out[2] == 1.5    # 普通项生效

    def test_coefficient_is_scoped_to_its_own_item(self):
        """同一个层级里，调一条不动另一条。"""
        levels = ["core", "core"]
        weights = [2.0, 2.0]
        is_gate = [False, False]
        codes = ["R01", "R02"]
        out = apply_user_coefficients(
            levels, weights, {"R01": 0.5}, is_gate, req_codes=codes
        )
        assert out[0] == 1.0
        assert out[1] == 2.0

    def test_floor_reapplied_after_user_adjustment(self):
        """PRD 用例 13：非 must 项全调到 1.5 后，must 占比仍须精确为 0.40。"""
        levels = ["must"] * 5 + ["nice"] * 50
        weights = [3.9] * 5 + [0.8] * 50
        is_gate = [False] * 55
        codes = [f"R{i:02d}" for i in range(55)]

        adjusted = apply_user_coefficients(
            levels, weights, {c: 1.5 for c in codes[5:]}, is_gate, req_codes=codes
        )
        normed, k, _ = apply_must_floor(levels, adjusted)
        assert k is not None
        assert must_ratio(levels, normed) == pytest.approx(0.40, abs=1e-12)


# ---------------------------------------------------------------- 聚合


def _result(code, level, weight, state, score=None, gate_state=None, is_gate=False):
    return JudgementResult(
        req_code=code, level=level, weight=weight, state=state,
        score=score, gate_state=gate_state, is_gate=is_gate,
    )


class TestAggregate:
    def test_coverage_below_floor_gives_no_score(self):
        """PRD 用例 3：简历只有姓名联系方式 → 覆盖度低于 0.60，只出矩阵不出分。"""
        results = [_result("R01", "must", 5.0, "简历未证明", None)]
        res = aggregate(results, [5.0], ["must"])
        assert res.coverage == pytest.approx(0.0)
        assert res.coverage_insufficient is True
        assert res.score is None

    def test_score_formula(self):
        """S = 100 × Σ w_i·(s_i−1)/4 / Σ_{i∈J} w_i"""
        results = [
            _result("R01", "must", 3.0, "满足", 5),
            _result("R02", "core", 2.0, "满足", 3),
            _result("R03", "nice", 1.0, "简历未证明", None),
        ]
        weights = [3.0, 2.0, 1.0]
        res = aggregate(results, weights, ["must", "core", "nice"])
        # J = {R01, R02}, 权重 5；分子 = 3*(4/4) + 2*(2/4) = 3 + 1 = 4
        assert res.coverage == pytest.approx(5.0 / 6.0)
        assert res.score == pytest.approx(100 * 4 / 5)
        assert res.coverage_insufficient is False

    def test_score_one_contributes_zero_but_counts_in_denominator(self):
        """s=1 计入 J 但贡献 0；未证明完全不进 J。"""
        results = [
            _result("R01", "core", 2.0, "部分满足", 1),
            _result("R02", "nice", 1.0, "简历未证明", None),
        ]
        res = aggregate(results, [2.0, 1.0], ["core", "nice"])
        assert res.coverage == pytest.approx(2.0 / 3.0)
        assert res.score == pytest.approx(0.0)

    def test_unmentioned_gate_counts_in_denominator_not_numerator(self):
        """门槛「未提及」的项计入全量分母，但不进入分子。"""
        results = [
            _result("R01", "core", 4.0, "满足", 5),
            _result("R02", "must", 2.0, "简历未证明", None, gate_state="未提及", is_gate=True),
        ]
        res = aggregate(results, [4.0, 2.0], ["core", "must"])
        assert res.coverage == pytest.approx(4.0 / 6.0)   # 分母含未提及项
        assert res.gate_conclusion == "未提及"

    def test_unmentioned_gate_with_a_satisfied_state_does_not_enter_the_numerator(self):
        """**真出问题的组合**：`state="满足"` + `gate_state="未提及"`。

        上一条用例用的是 `state="简历未证明"` ——
        那种情形本来就被「未证明不进 J」排掉了，**恰好绕开了这个洞**。
        真正的问题是：门槛项自己判「未提及」
        （简历里没找到任何相关证据、无法确认是否满足），
        却因为状态是「满足」而进了 S 的分子 ——
        报告顶部说「1 项硬性条件未提及」，
        底下这条却以「满足 4 分」出现在证据矩阵里，**同一页两处自相矛盾**。

        PRD §聚合与护栏第 1 条：「门槛『未提及』的项计入全量分母
        （要求确实未被证明），但不进入分子。」
        """
        results = [
            _result("R01", "core", 4.0, "满足", 5),
            _result("R02", "must", 2.0, "满足", 4, gate_state="未提及", is_gate=True),
        ]
        res = aggregate(results, [4.0, 2.0], ["core", "must"])

        assert "R02" not in res.judged_codes
        # **分母是全量权重（PRD:249），分母不许动** —— R02 的权重还在分母里
        assert res.coverage == pytest.approx(4.0 / 6.0)
        # 分子里没有 R02 → S 与「R02 根本不存在」时一样
        without = aggregate([_result("R01", "core", 4.0, "满足", 5)], [4.0], ["core"])
        assert res.score == pytest.approx(without.score)
        # 门槛结论仍然是「未提及」（不是不可投）
        assert res.gate_conclusion == "未提及"

    def test_a_mentioned_gate_still_enters_the_numerator(self):
        """**不许连坐**：门槛「通过」的项照旧进分子。"""
        results = [
            _result("R01", "core", 4.0, "满足", 5),
            _result("R02", "must", 2.0, "满足", 4, gate_state="通过", is_gate=True),
        ]
        res = aggregate(results, [4.0, 2.0], ["core", "must"])
        assert "R02" in res.judged_codes
        assert res.coverage == pytest.approx(1.0)


class TestGateThreeStates:
    def test_only_failed_gate_triggers_block(self):
        """PRD 用例 1a：明确否定 → 不可投。"""
        results = [_result("R01", "must", 3.0, "部分满足", 2, gate_state="不通过", is_gate=True)]
        res = aggregate(results, [3.0], ["must"])
        assert res.gate_conclusion == "不可投"

    def test_unmentioned_gate_does_not_block(self):
        """PRD 用例 1b：简历不提 → 不置顶不可投。"""
        results = [_result("R01", "must", 3.0, "简历未证明", None, gate_state="未提及", is_gate=True)]
        res = aggregate(results, [3.0], ["must"])
        assert res.gate_conclusion == "未提及"
        assert res.gate_conclusion != "不可投"

    def test_passed_gate(self):
        results = [_result("R01", "must", 3.0, "满足", 5, gate_state="通过", is_gate=True)]
        res = aggregate(results, [3.0], ["must"])
        assert res.gate_conclusion == "可投"

    def test_gate_counts(self):
        results = [
            _result("R01", "must", 1.0, "满足", 5, gate_state="通过", is_gate=True),
            _result("R02", "must", 1.0, "部分满足", 2, gate_state="不通过", is_gate=True),
            _result("R03", "must", 1.0, "简历未证明", None, gate_state="未提及", is_gate=True),
        ]
        res = aggregate(results, [1.0, 1.0, 1.0], ["must"] * 3)
        assert res.gate_counts == {"通过": 1, "不通过": 1, "未提及": 1}
        assert res.gate_conclusion == "不可投"


# ---------------------------------------------------------------- 校验器


class TestStateScoreValidator:
    def test_valid_pairs(self):
        validate_state_score("满足", 3)
        validate_state_score("满足", 4)
        validate_state_score("满足", 5)
        validate_state_score("部分满足", 1)
        validate_state_score("部分满足", 2)
        validate_state_score("简历未证明", None)

    def test_invalid_pairs_raise(self):
        with pytest.raises(ValueError):
            validate_state_score("满足", 2)
        with pytest.raises(ValueError):
            validate_state_score("部分满足", 3)
        with pytest.raises(ValueError):
            validate_state_score("简历未证明", 3)

    def test_score_zero_rejected(self):
        with pytest.raises(ValueError):
            validate_state_score("部分满足", 0)


# ---------------------------------------------------------------- 分档


class TestBand:
    def test_band_disabled_returns_none(self):
        """锚定集未达标时开关关闭，只出分数与覆盖度。"""
        assert assign_band(75.0, {"优秀": 80, "良好": 60, "一般": 40}, enabled=False) is None

    def test_band_enabled(self):
        assert assign_band(85.0, {"优秀": 80, "良好": 60, "一般": 40}, enabled=True) == "优秀"
        assert assign_band(65.0, {"优秀": 80, "良好": 60, "一般": 40}, enabled=True) == "良好"

    def test_band_none_when_no_score(self):
        assert assign_band(None, {"优秀": 80}, enabled=True) is None


# ---------------------------------------------------------------- 归一化


class TestNormalize:
    def test_sums_to_one(self):
        assert sum(normalize([1.0, 2.0, 3.0])) == pytest.approx(1.0)

    def test_zero_input(self):
        assert sum(normalize([0.0, 0.0])) == pytest.approx(1.0)

    def test_empty_input(self):
        assert normalize([]) == []


# ---------------------------------------------------------------- 复现 V2.0 的致命反例


class TestV20InversionIsFixed:
    """V2.0 最致命的反例：硬要求全丢的候选人拿 83.3%「较好」，
    硬要求全拿下的候选人拿 16.7%「匹配度低」。重要性完全反转。

    V3.1 用「判定单位=要求项 + must 权重地板 + 覆盖度护栏」消除这个反转。
    """

    def _scenario(self, n_nice=10):
        """5 个 must + n_nice 个 nice。must 权重 3.9，nice 权重 0.8。"""
        results = (
            [_result(f"R{i:02d}", "must", 3.9, "简历未证明", None) for i in range(5)]
            + [_result(f"N{i:02d}", "nice", 0.8, "满足", 5) for i in range(n_nice)]
        )
        weights = [3.9] * 5 + [0.8] * n_nice
        levels = ["must"] * 5 + ["nice"] * n_nice
        return results, weights, levels

    def test_hard_requirements_all_missing_no_longer_scores_high(self):
        """硬要求全丢 → 覆盖度不足 → 不出分。绝不能出现 V2.0 的 83.3%。"""
        results, weights, levels = self._scenario(n_nice=10)
        res = aggregate(results, weights, levels)
        assert res.coverage < settings.COVERAGE_FLOOR
        assert res.coverage_insufficient is True
        assert res.score is None          # 不出分，而不是给一个虚高的分数

    def test_hard_requirements_all_met_gets_a_score_and_beats_the_other(self):
        """硬要求全拿下 → 覆盖度足够 → 出分，且分数远高于「硬要求全丢」那一位。

        对照 V2.0：全丢 83.3%、全拿 16.7%。V3.1 把它扳回来。
        """
        # 候选甲：硬要求全丢，软要求全中
        a_res, a_w, a_lv = self._scenario(n_nice=10)
        a = aggregate(a_res, a_w, a_lv)

        # 候选乙：硬要求全中，软要求全丢
        b_res = (
            [_result(f"R{i:02d}", "must", 3.9, "满足", 5) for i in range(5)]
            + [_result(f"N{i:02d}", "nice", 0.8, "简历未证明", None) for i in range(10)]
        )
        b = aggregate(b_res, a_w, a_lv)

        assert a.score is None              # 甲不出分
        assert b.score is not None           # 乙出分
        assert b.score > 80
        assert b.coverage > a.coverage

    def test_inversion_scenario_with_many_nice_items_is_bounded_and_flagged(self):
        """5 must + 25 nice 这个极端 JD 下，**护栏翻到 0.40 之后两人都出分**
        ⇒ 那「倒挂」还剩多少？这里把话讲清楚 ✓ ✓

        事实一：**当软要求的总权重压过硬要求时，「证明全部硬要求」的候选人
        覆盖度并不必然更高** —— 本例中 25 个 nice 总权重 20.0 > 5 个 must
        总权重 19.5 ⇒ 「全丢硬要求、全中软要求」的一方覆盖度反而是 50.6%。

        事实二：护栏 0.40（2026-12-15 签字）之下不再挡这一对 ⇒ 两人都出分。
        ⚠️ **这时倒挂确实存在，但幅度被覆盖度本身限死**：
        「全丢硬要求」方 S_raw=100、覆盖度 50.6% ⇒ 100×0.5063 = 50.63；
        「全中硬要求」方 S_raw=100、覆盖度 49.4% ⇒ 49.37 ⇒ **差 1.3 分**。
        ⇒ 不是「83.3% 较好」那种误导性结论（那是 V2.0 的老毛病）✓ ✓。

        事实三：**这两人都会落进低覆盖提示区间**（0.40 ≤ C < 0.60）⇒
        报告里必须带「证据覆盖不足，评分仅供参考」⇒ 用户不会被这个 1.3 分误导 ✓ ✓。
        且**硬性条件由门槛三态管**（「不通过」⇒ 顶部置顶不可投），不靠分数管 ✓ ✓。
        """
        results, weights, levels = self._scenario(n_nice=25)
        res = aggregate(results, weights, levels)
        # 覆盖度进了「低覆盖提示区间」⇒ 出分 + 提示
        assert res.coverage >= settings.COVERAGE_FLOOR
        assert res.coverage < settings.COVERAGE_ADVISORY_CEILING
        assert res.coverage_insufficient is False
        assert res.score is not None

        b_res = (
            [_result(f"R{i:02d}", "must", 3.9, "满足", 5) for i in range(5)]
            + [_result(f"N{i:02d}", "nice", 0.8, "简历未证明", None) for i in range(25)]
        )
        b = aggregate(b_res, weights, levels)
        assert b.score is not None

        # ⚠️ 倒挂确实在，但被覆盖度差限死 ⇒ **不超过 2 分** ✓ ✓
        # （100×0.5063 − 100×0.4937 = 1.26）
        assert 0 < (res.score - b.score) < 2.0, (
            f"倒挂幅度失控：{res.score} vs {b.score}"
        )

    def test_inversion_scenario_with_few_nice_items_still_yields_no_score(self):
        """覆盖度真的低于护栏（0.40）时，**仍然不出分** ✓ ✓

        5 must + 10 nice：只中软要求 ⇒ 覆盖度 29.1% < 0.40 ⇒ 不出分 ✓ ✓
        ⇒ 「护栏翻了」不等于「护栏没了」✓ ✓
        """
        results, weights, levels = self._scenario(n_nice=10)
        res = aggregate(results, weights, levels)
        assert res.coverage < settings.COVERAGE_FLOOR
        assert res.coverage_insufficient is True
        assert res.score is None

    def test_must_floor_protects_when_nice_items_dominate(self):
        """软要求数量压倒性多于硬要求时，must 地板把 must 占比拉回 0.40。

        这是修补 2 存在的意义：防止「加分项太多」把硬性要求的权重稀释掉。
        """
        levels = ["must"] * 2 + ["nice"] * 30
        weights = [3.9] * 2 + [0.8] * 30

        # 未施加地板前，must 占比被稀释到远低于 0.40
        assert must_ratio(levels, weights) < settings.MUST_WEIGHT_FLOOR

        normed, k, anomaly = apply_must_floor(levels, weights)
        assert k is not None
        assert must_ratio(levels, normed) == pytest.approx(settings.MUST_WEIGHT_FLOOR, abs=1e-12)
        assert anomaly is False
