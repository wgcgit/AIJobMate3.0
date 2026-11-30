"""稳定性采样测试 —— 锁住 PRD §稳定性的四条规则

1. must 项与权重前三项强制三次采样取中位数，采样时同时扰动锚点顺序与证据顺序。
2. 算出的分数距最近档位线小于 3 分时，自动加采到五次。
3. 三次极差超过 8 分，标低稳定，档位改区间并提示复核。
4. 相同输入 24 小时内只允许一次正式评分（这条在接口层测）。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.stability import (  # noqa: E402
    SAMPLES_BASE,
    SAMPLES_EXTENDED,
    _median,
    run_stability,
    select_sampled_codes,
)
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(code="R01", level="core", signals=None):
    return StructuredRequirement(
        req_code=code,
        text=f"要求 {code}",
        level=level,
        paragraph="要求段",
        wording="必须",
        count=1,
        signals=signals if signals is not None else ["Java"],
        is_gate=False,
        gate_rule={},
        rubric={},
    )


def _ev(code="E01", quote="使用 Java 开发订单系统", role="主导", recent=True):
    return EvidenceBlock(
        ev_code=code,
        raw_quote=quote,
        source="工作经历",
        time_range={"start_year": 2024, "end_year": 2025, "recent_3y": recent,
                    "stale_3_to_5y": False, "all_before_5y": not recent},
        role=role,
        span={"start": 0, "end": 10},
        confidence="high",
        verified=1,
    )


def _aggregate(scores):
    """最简单的聚合：所有项的分数平均"""
    values = [v for v in scores.values() if v]
    if not values:
        return 0.0
    return sum(values) / len(values)


# ---------------------------------------------------------------- 采样项选取


class TestSampledCodeSelection:
    def test_must_items_are_always_sampled(self):
        reqs = [_req("R01", "must"), _req("R02", "core"), _req("R03", "nice")]
        codes = select_sampled_codes(reqs, [1.0, 5.0, 2.0])
        assert "R01" in codes

    def test_top_three_by_weight_are_sampled(self):
        reqs = [_req(f"R{i:02d}", "core") for i in range(1, 6)]
        weights = [1.0, 5.0, 4.0, 3.0, 2.0]
        codes = select_sampled_codes(reqs, weights)
        assert set(codes) == {"R02", "R03", "R04"}

    def test_must_and_top_three_are_merged_without_duplicates(self):
        """must 项同时也是权重前三 —— 不能重复出现"""
        reqs = [_req("R01", "must"), _req("R02", "core"), _req("R03", "core")]
        weights = [9.0, 5.0, 1.0]
        codes = select_sampled_codes(reqs, weights)
        assert len(codes) == len(set(codes))
        assert "R01" in codes

    def test_low_weight_items_are_not_sampled(self):
        reqs = [_req(f"R{i:02d}", "nice") for i in range(1, 6)]
        weights = [1.0, 2.0, 3.0, 4.0, 5.0]
        codes = select_sampled_codes(reqs, weights, top_n=3)
        assert "R01" not in codes


# ---------------------------------------------------------------- 中位数


class TestMedian:
    def test_odd_count(self):
        assert _median([1, 3, 5]) == 3

    def test_even_count(self):
        assert _median([1, 2, 3, 4]) == 2.5

    def test_empty(self):
        assert _median([]) == 0.0


# ---------------------------------------------------------------- 采样规则


class TestSampling:
    def test_base_sample_count_is_three(self):
        reqs = [_req("R01", "must")]
        report, _ = run_stability(reqs, [_ev()], aggregate_fn=_aggregate)
        assert report.samples == SAMPLES_BASE

    def test_near_band_edge_extends_to_five(self):
        """第 2 条：分数距最近档位线小于 3 分 → 加采到五次"""
        reqs = [_req("R01", "must")]
        # 总分正好 72，档位线 70 → 距档位线 2 < 3 → 加采
        report, _ = run_stability(
            reqs, [_ev()], aggregate_fn=lambda scores: 72.0,
            band_thresholds={"A": 70.0}, band_enabled=True,
        )
        assert report.samples == SAMPLES_EXTENDED
        assert "加采" in report.note

    def test_far_from_band_edge_stays_at_three(self):
        reqs = [_req("R01", "must")]
        report, _ = run_stability(
            reqs, [_ev()], aggregate_fn=lambda scores: 72.0,
            band_thresholds={"A": 95.0}, band_enabled=True,
        )
        assert report.samples == SAMPLES_BASE

    def test_band_edge_check_skipped_when_band_disabled(self):
        """锚定集未达标时不出档位，也就不该为档位线加采"""
        reqs = [_req("R01", "must")]
        report, _ = run_stability(
            reqs, [_ev()], aggregate_fn=_aggregate,
            band_thresholds={"A": 5.0}, band_enabled=False,
        )
        assert report.samples == SAMPLES_BASE

    def test_stable_case_is_not_flagged_low(self):
        reqs = [_req("R01", "must")]
        report, _ = run_stability(reqs, [_ev()], aggregate_fn=_aggregate)
        assert report.low is False
        assert report.range == pytest.approx(0.0)

    def test_low_stability_is_flagged_with_band_range(self):
        """第 3 条：极差超过 8 分 → 低稳定 + 档位改区间

        构造一个「角色与信号数冲突」的场景：
        主导证据只命中 1 条信号，参与证据命中 3 条。
        锚点顺序不同 → 选中不同的证据 → s 在 3（参与）与 4（主导）之间跳。
        """
        reqs = [_req("R01", "must", signals=["Java", "Spring", "MySQL"])]
        evs = [
            _ev("E01", "使用 Java 开发订单系统", role="主导"),
            _ev("E02", "使用 Java 和 Spring 和 MySQL 协助开发订单系统", role="参与"),
        ]

        def aggregate_fn(scores):
            # s=4（主导）→ 80 分；s=3（参与）→ 55 分
            return {4: 80.0, 3: 55.0}.get(scores.get("R01", 0), 0.0)

        report, _ = run_stability(
            reqs, evs, aggregate_fn=aggregate_fn,
            band_thresholds={"A": 75.0, "B": 50.0}, band_enabled=True,
        )
        assert report.range > 8.0, f"极差应超过 8 分，实际 {report.range}"
        assert report.low is True
        assert report.band_range is not None
        assert report.band_range == ("B", "A")
        assert "低稳定" in report.note
        assert "复核" in report.note

    def test_stable_case_is_not_flagged_low(self):
        """单一角色、单一证据时不该被判低稳定"""
        reqs = [_req("R01", "must", signals=["Java", "Spring", "MySQL"])]
        evs = [_ev("E01", "使用 Java 和 Spring 和 MySQL 开发订单系统", role="主导")]

        def aggregate_fn(scores):
            return {4: 80.0, 5: 90.0}.get(scores.get("R01", 0), 0.0)

        report, _ = run_stability(
            reqs, evs, aggregate_fn=aggregate_fn,
            band_thresholds={"A": 75.0, "B": 50.0}, band_enabled=True,
        )
        assert report.low is False
        assert report.range == pytest.approx(0.0)
        assert report.band_range is None

    def test_sampling_is_reproducible(self):
        """同一份输入采样两次，结果必须一样 —— 否则稳定性报告本身不可信"""
        reqs = [_req("R01", "must"), _req("R02", "core")]
        evs = [_ev("E01", "使用 Java 开发订单系统", role="主导"),
               _ev("E02", "使用 Java 协助开发订单系统", role="参与")]

        r1, s1 = run_stability(reqs, evs, aggregate_fn=_aggregate)
        r2, s2 = run_stability(reqs, evs, aggregate_fn=_aggregate)
        assert r1.scores == r2.scores
        assert s1 == s2

    def test_adopted_scores_use_median(self):
        """实际采用的 s 必须是各次采样的中位数"""
        reqs = [_req("R01", "must")]
        evs = [_ev("E01", "使用 Java 开发订单系统", role="主导"),
               _ev("E02", "使用 Java 协助开发订单系统", role="参与")]
        report, adopted = run_stability(reqs, evs, aggregate_fn=_aggregate)
        for code, values in report.item_scores.items():
            expected = int(round(_median(values)))
            assert adopted[code] == expected

    def test_unproven_item_scores_zero(self):
        """无证据的项采样恒为 0（未证明）"""
        reqs = [_req("R01", "must", signals=["Kubernetes"])]
        report, adopted = run_stability(reqs, [_ev()], aggregate_fn=_aggregate)
        assert adopted["R01"] == 0
