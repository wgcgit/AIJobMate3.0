"""五档锚定表 —— 纯计算的判定内核

**这里测的东西是 PRD §三态判定的规范本身。**

锚定表规定「判定落到哪一档」，不许在区间里自由取值。
模型的判断力体现在「哪些证据算数、命中了哪些信号」，
落到哪一档由本模块说了算 —— 所以这张表必须被逐档锁住。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.anchors import (  # noqa: E402
    AcceptedEvidence,
    AnchorFacts,
    apply_anchor_table,
    compute_anchors,
    select_best,
)
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(rubric=None, signals=None):
    return StructuredRequirement(
        req_code="R01",
        text="熟悉 Java 开发",
        level="core",
        paragraph="要求段",
        wording="优先",
        count=1,
        signals=signals if signals is not None else ["Java", "Spring", "MySQL"],
        rubric=rubric or {},
    )


def _ev(code="E01", quote="使用 Java 与 Spring Cloud 开发订单系统",
        role="主导", recent=True, quant=None, scale=None, tr=None):
    if tr is None:
        tr = {"start_year": 2024, "end_year": 2025, "recent_3y": recent,
              "stale_3_to_5y": False, "all_before_5y": not recent}
    return EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range=tr, role=role, action="", tech="",
        scale=scale, result_quant=quant, span={"start": 0, "end": 10},
        confidence="high", verified=1,
    )


class TestUnionSignalCount:
    """命中信号数是并集，不是最大值。"""

    def test_two_evidence_one_signal_each_counts_two(self):
        """一条证据命中 1 个信号、另一条命中 1 个 → 并集是 2，不是 1。

        取最大值会算成 1，把满足判成部分满足 —— 白扣一档。
        """
        a = AcceptedEvidence(_ev("E01", quote="使用 Java 开发"), ["Java"])
        b = AcceptedEvidence(_ev("E02", quote="用 Spring Boot 做服务"), ["Spring"])
        facts = compute_anchors(_req(), [a, b], "主导")
        assert facts.hit_signal_count == 2
        assert facts.hit_signals == ["Java", "Spring"]

    def test_same_signal_in_two_evidence_counts_once(self):
        a = AcceptedEvidence(_ev("E01", quote="使用 Java"), ["Java"])
        b = AcceptedEvidence(_ev("E02", quote="Java 开发"), ["Java"])
        facts = compute_anchors(_req(), [a, b], "主导")
        assert facts.hit_signal_count == 1

    def test_empty_accepted_is_zero(self):
        facts = compute_anchors(_req(), [], "参与")
        assert facts.hit_signal_count == 0


class TestApplyAnchorTable:
    """逐档验证。每一档都要能被唯一地构造出来。"""

    def test_s5_dominant_recent_with_quant(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True, has_quant=True)
        assert apply_anchor_table(facts) == ("满足", 5)

    def test_s5_dominant_recent_with_scale(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True, scale_ok=True)
        assert apply_anchor_table(facts) == ("满足", 5)

    def test_s4_dominant_recent_without_quant(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("满足", 4)

    def test_s3_participant_recent(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="参与",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("满足", 3)

    def test_s2_single_signal(self):
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s2_bystander_with_recent_contact(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="旁观",
                            is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s2_stale_usage(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=False, has_time_info=True, any_3_to_5=True)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_s1_all_stale(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="主导",
                            is_recent=False, has_time_info=True, is_stale=True)
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_s1_no_recent_contact(self):
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=False, has_time_info=True)
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_unknown_time_is_not_penalised(self):
        """没有时间信息时，时效锚点整体不适用 —— 不按「不近期」扣到 1。

        学历、证书、项目片段常常不带年份。
        把「不知道」当成「很久以前」会平白扣分：
        2015 年拿的学位证不因为「没写年份」就不算数。
        """
        facts = AnchorFacts(hit_signals=["Java"], role="主导",
                            is_recent=False, has_time_info=False)
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_bystander_is_never_satisfied(self):
        facts = AnchorFacts(hit_signals=["Java", "Spring"], role="旁观",
                            is_recent=True, has_time_info=True)
        state, _score = apply_anchor_table(facts)
        assert state == "部分满足"

    def test_state_score_one_to_one_mapping(self):
        """state 与 score 一一对应（PRD §三态判定）。"""
        for role in ("主导", "参与", "旁观"):
            for n in range(0, 4):
                for recent in (True, False):
                    facts = AnchorFacts(
                        hit_signals=[f"s{i}" for i in range(n)],
                        role=role, is_recent=recent, has_time_info=True,
                    )
                    state, score = apply_anchor_table(facts)
                    allowed = {"满足": {3, 4, 5}, "部分满足": {1, 2}}
                    assert score in allowed[state], (role, n, recent, state, score)


class TestSelectBest:
    """最优证据的挑选 —— 顺序敏感是有意的。"""

    def test_default_order_picks_highest_role(self):
        a = AcceptedEvidence(_ev("E01", role="旁观"), ["Java"])
        b = AcceptedEvidence(_ev("E02", role="主导"), ["Java"])
        assert select_best([a, b]).evidence.ev_code == "E02"

    def test_perturbed_order_can_pick_another(self):
        """扰动锚点顺序会挑到不同的证据 —— 稳定性采样靠这个测出顺序敏感。

        默认顺序 role 优先 → 选主导（哪怕信号少）；
        扰动成 signals 优先 → 选信号多的那条（角色退居其次）。
        """
        a = AcceptedEvidence(_ev("E01", role="主导"), ["Java"])
        b = AcceptedEvidence(_ev("E02", role="参与"), ["Java", "Spring", "MySQL"])
        assert select_best([a, b]).evidence.ev_code == "E01"
        best = select_best([a, b], anchor_order=("signals", "role", "recent"))
        assert best is not None
        assert best.evidence.ev_code == "E02"

    def test_empty_returns_none(self):
        assert select_best([]) is None
