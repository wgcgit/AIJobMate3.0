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
    COUNTING_GROUPS_KEY,
    AcceptedEvidence,
    AnchorFacts,
    apply_anchor_table,
    compute_anchors,
    count_hit_signals,
    extract_counting_groups,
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


class TestPrdSignalCounting:
    """命中数的计数单位 = 词表的 `required_signals`（PRD §三态判定）。

    PRD 的字面口径：「命中 required_signals ≥ 2 条」。
    信号全集里混着两类东西：

    - **细项**（`required_signals`）—— 各自算一项
    - **身份写法**（标签名 + 同义词）—— 说的是同一个能力，**合成一项**

    不分组的话，同一个 MySQL 能力（「MySQL建表 / 索引优化 / SQL编写 …」
    加「MySQL数据库开发 / mysql / sql / mysql数据库」）会被数成六七项独立命中，
    于是一条要求「命中 6 项」就判成「满足」—— 满足的门槛被自己架空了。

        命中数 = |命中 ∩ 细项| + (1 if 命中 ∩ 身份写法 else 0)
    """

    GROUPS = {
        "aspects": ["MySQL建表", "索引优化"],
        "identity": ["MySQL数据库开发", "mysql", "mysql数据库"],
    }

    def test_multiple_spellings_of_one_capability_count_as_one(self):
        """同一个能力的 4 种写法 → 只算 1 项身份。

        旧口径数成 4 项 —— 于是「命中 ≥2」这条满足线被同一个能力顶穿。
        """
        hits = ["MySQL数据库开发", "mysql", "mysql数据库"]
        assert count_hit_signals(hits, self.GROUPS) == 1

    def test_one_aspect_plus_identity_counts_two(self):
        """一个细项 + 一个身份写法 = 2 项 —— 刚好够「满足」。"""
        hits = ["MySQL建表", "mysql", "mysql数据库"]
        assert count_hit_signals(hits, self.GROUPS) == 2

    def test_two_distinct_aspects_count_two(self):
        """两个不同细项 → 2 项（身份写法一项都不命中就不加）。"""
        hits = ["MySQL建表", "索引优化"]
        assert count_hit_signals(hits, self.GROUPS) == 2

    def test_aspects_and_identity_are_counted_independently(self):
        """两个细项 + 三种身份写法 = 3 项，不是 5 项。"""
        hits = ["MySQL建表", "索引优化", "MySQL数据库开发", "mysql", "mysql数据库"]
        assert count_hit_signals(hits, self.GROUPS) == 3

    def test_old_counting_without_groups_is_kept(self):
        """**读不到分组时退回旧口径**（命中数 = |命中|）。

        老数据、没对齐过的要求都没有分组 ——
        退回旧口径，不许崩，更不许静默算成 0。
        """
        assert count_hit_signals(["a", "b", "c"], None) == 3
        assert count_hit_signals(["a", "b", "c"], {}) == 3

    def test_groups_are_read_out_of_the_search_trace(self):
        """分组随要求带下来（`search_trace`），判定层不查库。"""
        req = StructuredRequirement(
            req_code="R01", text="熟悉 MySQL", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["MySQL建表", "mysql"], rubric={},
            search_trace={COUNTING_GROUPS_KEY: self.GROUPS},
        )
        groups = extract_counting_groups(req)
        assert groups is not None
        assert groups["aspects"] == ["MySQL建表", "索引优化"]
        assert groups["identity"] == ["MySQL数据库开发", "mysql", "mysql数据库"]

    def test_missing_groups_are_reported_as_missing(self):
        """没有分组 → None（不是空分组）—— 空分组会让命中数静默变 0。"""
        req = StructuredRequirement(
            req_code="R01", text="熟悉 MySQL", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["MySQL建表"], rubric={},
        )
        assert extract_counting_groups(req) is None

    def test_compute_anchors_counts_with_the_groups(self):
        """`compute_anchors` 用分组口径数命中 —— 两条路径都走它。"""
        req = StructuredRequirement(
            req_code="R01", text="熟悉 MySQL", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["MySQL建表", "mysql"], rubric={},
            search_trace={COUNTING_GROUPS_KEY: self.GROUPS},
        )
        a = AcceptedEvidence(_ev("E01", quote="使用 MySQL 建表"), ["MySQL建表"])
        b = AcceptedEvidence(_ev("E02", quote="用 mysql 做运维"), ["mysql"])
        facts = compute_anchors(req, [a, b], "主导")
        # 旧口径是 2（两项命中）；新口径是 1 项细项 + 1 项身份 = 2。
        assert facts.hit_signal_count == 2
        # 三种身份写法一起命中时**只算 1 项身份**：
        # 命中了 3 个信号（旧口径 3），实际只是 1 个细项 + 1 个身份 = 2。
        c = AcceptedEvidence(_ev("E03", quote="mysql数据库"), ["mysql数据库"])
        d = AcceptedEvidence(_ev("E04", quote="MySQL数据库开发"), ["MySQL数据库开发"])
        facts2 = compute_anchors(req, [a, c, d], "主导")
        assert len(facts2.hit_signals) == 3
        assert facts2.hit_signal_count == 2


class TestAlignmentProducesTheGroups:
    """**分组由对齐阶段产生** —— 判定层不许自己查库。

    查库就等于判定层自己认一遍词表：词表一改，两边长出两套口径，
    「降级」就变成了「换了一套口径」。
    """

    @staticmethod
    def _index():
        from app.services.vocabulary import TagEntry, VocabularyIndex

        # **同名的两份词条** —— 「SQL性能优化」在两个族里各有一份，
        # 名字相同但 `required_signals` 不同。
        # 按名字找会取错那一份（Task 12 的口径复核就是这么发现的）。
        return VocabularyIndex([
            TagEntry(id=1, name="SQL性能优化", family_id="后端开发",
                     required_signals=["SQL编写", "执行计划分析"],
                     synonyms=["sql性能"]),
            TagEntry(id=2, name="SQL性能优化", family_id="数据分析",
                     required_signals=["慢查询优化", "SQL编写"],
                     synonyms=["sql性能", "慢查询"]),
        ])

    def test_groups_follow_the_aligned_tag_id(self):
        """分组取的是**挂靠到的那一条**（按 tag_id），不是同名的另一条。"""
        from app.services.alignment import align_requirements

        req = StructuredRequirement(
            req_code="R01", text="具备慢查询治理经验", level="core",
            paragraph="要求段", wording="优先", count=1,
            capability="SQL性能优化", family_id="数据分析", rubric={},
        )
        align_requirements([req], self._index())
        assert req.capability_tag_id == 2
        groups = extract_counting_groups(req)
        assert groups is not None
        assert groups["aspects"] == ["慢查询优化", "SQL编写"]
        assert "执行计划分析" not in groups["aspects"]
        # 身份写法 = 标签名 + 同义词，合成一项
        assert groups["identity"] == ["SQL性能优化", "sql性能", "慢查询"]

    def test_unaligned_requirement_has_aspects_but_no_identity(self):
        """挂靠不上 → 派生信号各自算一项，**没有身份组**。"""
        from app.services.alignment import align_requirements

        req = StructuredRequirement(
            req_code="R16", text="本科及以上学历，计算机相关专业", level="core",
            paragraph="要求段", wording="优先", count=1,
            capability="本科学历", rubric={},
        )
        result = align_requirements([req], self._index())
        assert req.req_code in result.unaligned
        groups = extract_counting_groups(req)
        assert groups is not None
        assert groups["identity"] == []
        assert groups["aspects"]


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
