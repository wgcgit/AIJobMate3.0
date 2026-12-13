# -*- coding: utf-8 -*-
"""检索查询串的兜底规则 —— `retrieval_query(capability, text)`（正确性内容批 Task B）

**钉住的三件事：**

1. **构造规则**：基本是 `capability or text`；但 capability 把要求原文里的
   具名（拉丁）token 改写丢了时，**整串回退到要求原文**。
2. **R16 场景回归**：「熟练使用 Figma 或 Sketch 进行界面设计」被结构化成
   capability「设计工具使用」（Figma/Sketch 只在 substitutes 与原文里）——
   修前检索「设计工具使用」在族内只够得着「AI辅助设计」（#826，
   泛词「设计工具」子串命中），信号全集与简历证据零重叠 ⇒ 判「简历未证明」；
   修后回退原文 ⇒ 挂到「设计协作工具」（信号含 Figma+Sketch）⇒ 翻正。
3. **不触发的要求不受影响**：capability 保留了全部具名 token（或只丢了
   web/ui 这类泛词）时，查询串仍是 capability —— 与修前逐字一致。

**为什么只动检索层**：结构化层口径（缓存 capability 丢词）修起来要 bump
`STRUCTURING_PROMPT_VERSION` ⇒ 全量缓存失效 ⇒ 真模型调用；检索层回退是
纯计算，零模型调用可复跑。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.judging import build_candidates  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402
from app.services.vocabulary import (  # noqa: E402
    TagEntry,
    VocabularyIndex,
    retrieval_query,
)


# ------------------------------------------------------------------ 构造规则


class TestRetrievalQueryRules:
    """查询串构造规则 —— 一条条钉死。"""

    def test_no_capability_falls_back_to_text(self):
        assert retrieval_query(None, "熟悉 Java 开发") == "熟悉 Java 开发"
        assert retrieval_query("", "熟悉 Java 开发") == "熟悉 Java 开发"
        assert retrieval_query("   ", "熟悉 Java 开发") == "熟悉 Java 开发"

    def test_empty_text_returns_capability(self):
        assert retrieval_query("Java开发", "") == "Java开发"
        assert retrieval_query("Java开发", None) == "Java开发"

    def test_both_empty(self):
        assert retrieval_query("", "") == ""

    def test_capability_keeps_all_named_tokens_uses_capability(self):
        """capability 保留了原文全部具名 token ⇒ 不回退，仍用 capability。"""
        assert retrieval_query("Java开发", "精通 Java 开发") == "Java开发"

    def test_capability_lost_a_named_token_falls_back_to_text(self):
        """capability 丢了具名 token ⇒ 整串回退原文（R16 的同款）。"""
        assert (
            retrieval_query("分布式锁应用", "使用 Redis 实现分布式锁")
            == "使用 Redis 实现分布式锁"
        )

    def test_capability_lost_only_generic_latin_does_not_fall_back(self):
        """只丢 web/ui/ai 这类**泛词**不算丢具名 ⇒ 不回退。

        泛词没有区分度（`query_terms` 本来就不拿它们当词项），
        为它们回退只会白改行为。
        """
        assert (
            retrieval_query("管理后台开发", "负责 Web 端管理后台的开发")
            == "管理后台开发"
        )

    def test_cjk_only_difference_does_not_fall_back(self):
        """纯中文的粒度差是提炼的正常结果 ⇒ 不回退。"""
        assert (
            retrieval_query("数据库优化", "负责数据库的设计与优化")
            == "数据库优化"
        )

    def test_r16_case_falls_back_to_full_text(self):
        """R16 原案：Figma/Sketch 被「设计工具使用」改写丢掉。"""
        assert (
            retrieval_query("设计工具使用", "熟练使用 Figma 或 Sketch 进行界面设计")
            == "熟练使用 Figma 或 Sketch 进行界面设计"
        )


# ---------------------------------------------------------- R16 对齐场景回归

def _uiux_index() -> VocabularyIndex:
    """复刻生产词表里这两个标签的形状（#826 / #769，含同义词）。"""
    return VocabularyIndex([
        TagEntry(
            id=826, name="AI辅助设计", family_id="UI/UX设计",
            desc="Midjourney、Stable Diffusion、AI生成设计素材、提效、AI设计工具",
            required_signals=["Midjourney", "Stable Diffusion",
                              "AI生成设计素材", "提效", "AI设计工具"],
            synonyms=["midjourney", "stable", "diffusion", "ai辅助"],
        ),
        TagEntry(
            id=769, name="设计协作工具", family_id="UI/UX设计",
            desc="Figma、Sketch、蓝湖、摹客、Zeplin、设计交付",
            required_signals=["Figma", "Sketch", "Figma协作", "蓝湖",
                              "摹客", "Zeplin", "设计交付", "评论反馈"],
            synonyms=["figma", "zeplin", "设计协作"],
        ),
    ])


def _r16_requirement() -> StructuredRequirement:
    """R16 的缓存原案：capability 是改写后的「设计工具使用」。"""
    return StructuredRequirement(
        req_code="R16",
        text="熟练使用 Figma 或 Sketch 进行界面设计",
        level="core", paragraph="要求段", wording="优先", count=1,
        capability="设计工具使用",
        family_id="UI/UX设计",
    )


class TestR16AlignmentRegression:
    """R16 场景：修前挂 #826 判未证明，修后必须挂到含 Figma/Sketch 信号的标签。"""

    def test_alignment_uses_the_fallback_query(self):
        from app.services.alignment import align_requirements

        index = _uiux_index()
        req = _r16_requirement()
        align_requirements([req], index)
        trace = req.search_trace
        assert isinstance(trace, dict)
        assert trace["query"] == "熟练使用 Figma 或 Sketch 进行界面设计", (
            "触发兜底时检索串应是要求原文：", trace["query"])

    def test_alignment_lands_on_the_figma_sketch_tag(self):
        from app.services.alignment import align_requirements

        index = _uiux_index()
        req = _r16_requirement()
        align_requirements([req], index)
        assert req.capability_tag_id == 769, (
            "R16 应挂到「设计协作工具」（信号含 Figma+Sketch），"
            "而不是「AI辅助设计」：", req.capability_tag_id)
        assert req.capability == "设计协作工具"
        # 信号全集必须带得上 Figma / Sketch —— 判定层靠它们命中证据
        assert "Figma" in req.signals
        assert "Sketch" in req.signals

    def test_judgment_flips_from_unproven(self):
        """挂对标签之后，同一段 Figma 证据必须能命中 ⇒ 不再是「简历未证明」。"""
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        index = _uiux_index()
        req = _r16_requirement()
        align_requirements([req], index)

        ev_figma_system = EvidenceBlock(
            ev_code="E02",
            raw_quote="建设并维护 Figma 设计系统，规范 60+ 通用组件与栅格规范，"
                      "设计稿还原度提升到 95%",
            source="工作经历",
            time_range={"start_year": 2024, "end_year": 2025,
                        "recent_3y": True, "stale_3_to_5y": False,
                        "all_before_5y": False},
            role="主导", action="", tech="Figma", scale=None, result_quant=None,
            span={"start": 0, "end": 40}, confidence="high", verified=1,
        )
        ev_skills = EvidenceBlock(
            ev_code="E03",
            raw_quote="Figma、Sketch、Photoshop、Illustrator、交互设计、"
                      "栅格系统、设计规范、用户研究",
            source="技能清单",
            time_range={}, role="", action="", tech="", scale=None,
            result_quant=None, span={"start": 0, "end": 40},
            confidence="high", verified=1,
        )
        out = judge_requirement(req, [ev_figma_system, ev_skills])
        assert out.state in ("满足", "部分满足"), (
            "R16 修后不应再判「简历未证明」：", out.state, out.reason)
        assert out.state == "满足"
        assert out.hit_signal_count >= 2, (
            "Figma 与 Sketch 两条细项都应命中：", out.hit_signal_count)


class TestSimilarRecallUsesTheSameRule:
    """相似召回的查询串与对齐检索同源 —— 兜底规则必须两边一致。"""

    def test_strict_zero_but_similar_recalls_the_named_evidence(self):
        """信号零命中时，相似召回靠回退后的查询词（redis）把证据捞进候选集。

        修前查询串是 capability「分布式锁应用」，与证据原文
        「Redis」无词面重叠 ⇒ 连相似召回都够不着。
        （⚠️ effective_signals 里 capability 自身也是一条信号，
        所以证据里不能出现「分布式锁」字样，否则严格路径先命中。）
        """
        req = StructuredRequirement(
            req_code="R08",
            text="使用 Redis 实现分布式锁",
            level="core", paragraph="要求段", wording="优先", count=1,
            capability="分布式锁应用",
            family_id="后端开发",
        )
        ev = EvidenceBlock(
            ev_code="E01",
            raw_quote="基于 Redis setnx 与过期时间实现订单幂等提交的互斥保护",
            source="工作经历",
            time_range={"start_year": 2024, "end_year": 2025,
                        "recent_3y": True, "stale_3_to_5y": False,
                        "all_before_5y": False},
            role="主导", action="", tech="Redis", scale=None, result_quant=None,
            span={"start": 0, "end": 30}, confidence="high", verified=1,
        )
        candidates = build_candidates(req, [ev])
        assert candidates.strict == [], "前提：信号严格命中应为空"
        assert "E01" in candidates.codes(), (
            "相似召回应靠 redis 词项捞到证据：", candidates.codes())


class TestNonTriggeredRequirementsUnchanged:
    """不触发兜底的要求，检索行为与修前逐字一致。"""

    def test_trace_query_is_capability_when_all_tokens_kept(self):
        from app.services.alignment import align_requirements

        index = _uiux_index()
        req = StructuredRequirement(
            req_code="R01",
            text="精通 AI 设计工具",
            level="core", paragraph="要求段", wording="优先", count=1,
            capability="AI辅助设计",
            family_id="UI/UX设计",
        )
        align_requirements([req], index)
        assert req.search_trace["query"] == "AI辅助设计", (
            "没丢具名 token 的要求仍应拿 capability 检索：",
            req.search_trace["query"])
        assert req.capability_tag_id == 826
