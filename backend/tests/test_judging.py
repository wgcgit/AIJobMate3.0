"""判定层测试 —— 锁住 PRD §三态判定的五档锚定表与门槛三态

这些是 V3.1 相对 V2.0 最实质的改进，也是最容易在实现中走样的地方，
所以每条锚定规则都要有对应断言。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.judging import (  # noqa: E402
    BANNED_PHRASES,
    SIMILAR_RECALL_K,
    build_candidates,
    build_missing,
    compose_reason,
    effective_signals,
    evidence_haystack,
    judge_requirement,
    match_evidence,
)
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(
    code="R01", text="熟悉 Java 开发", level="core",
    signals=None, is_gate=False, gate_rule=None, rubric=None,
    capability=None,
):
    return StructuredRequirement(
        req_code=code,
        text=text,
        level=level,
        paragraph="要求段",
        wording="优先",
        count=1,
        signals=signals if signals is not None else ["Java", "Spring", "MySQL"],
        is_gate=is_gate,
        gate_rule=gate_rule,
        rubric=rubric or {},
        capability=capability,
    )


def _ev(
    code="E01", quote="使用 Java 与 Spring Cloud 开发订单系统",
    role="主导", recent=True, quant=None, scale=None, action="", tech="",
    tr=None,
):
    if tr is None:
        # 旗值从显式 end_year 推导（Task A 语义：all_before_5y = end < now-5=2021）
        # —— 不再用「not recent」间接推导（end 2025 与「5 年前」无关）。
        tr = {"start_year": 2024, "end_year": 2025, "recent_3y": recent,
              "stale_3_to_5y": False, "all_before_5y": False}
    return EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range=tr, role=role, action=action, tech=tech,
        scale=scale, result_quant=quant, span={"start": 0, "end": 10},
        confidence="high", verified=1,
    )


# ---------------------------------------------------------------- 状态判定


class TestState:
    def test_no_evidence_is_unproven(self):
        out = judge_requirement(_req(), [])
        assert out.state == "简历未证明"
        assert out.score is None
        assert out.cited_ev == []

    def test_one_signal_is_partial(self):
        """命中 1 条信号 → 部分满足。"""
        ev = _ev(quote="使用 Java 开发订单系统")
        out = judge_requirement(_req(), [ev])
        assert out.state == "部分满足"

    def test_two_signals_recent_is_satisfied(self):
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统")
        out = judge_requirement(_req(), [ev])
        assert out.state == "满足"

    def test_two_signals_but_stale_is_partial(self):
        """命中 ≥2 但 3–5 年前 → 部分满足。"""
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统",
                 tr={"start_year": 2020, "end_year": 2022, "recent_3y": False,
                     "stale_3_to_5y": True, "all_before_5y": False})
        out = judge_requirement(_req(), [ev])
        assert out.state == "部分满足"

    def test_two_signals_but_bystander_is_partial(self):
        """命中 ≥2 但角色=旁观 → 部分满足。"""
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统", role="旁观")
        out = judge_requirement(_req(), [ev])
        assert out.state == "部分满足"


# ---------------------------------------------------------------- 五档锚定


class TestFiveAnchorTable:
    """逐档验证锚定表。每一档都要能被唯一地构造出来。"""

    def test_s5_dominant_recent_with_quant(self):
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统",
                 role="主导", quant="QPS 从 500 提升到 3000")
        out = judge_requirement(_req(), [ev])
        assert out.state == "满足"
        assert out.score == 5

    def test_s5_dominant_recent_with_scale(self):
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统",
                 role="主导", scale={"value": "支撑日活百万级用户", "unit": "指标"})
        out = judge_requirement(_req(rubric={"min_scale": "百万"}), [ev])
        assert out.score == 5

    def test_s4_dominant_recent_without_quant(self):
        """主导 + 近 3 年 + 命中 ≥2，但无量化成果 → 4 分。"""
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统", role="主导")
        out = judge_requirement(_req(), [ev])
        assert out.state == "满足"
        assert out.score == 4

    def test_s3_participant_recent(self):
        """参与（非主导）+ 命中 ≥2 + 近 3 年 → 3 分。"""
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统", role="参与")
        out = judge_requirement(_req(), [ev])
        assert out.state == "满足"
        assert out.score == 3

    def test_s2_single_signal(self):
        """命中 1 条信号 → 2 分（有接触但证据不足）。"""
        ev = _ev(quote="使用 Java 开发订单系统", role="主导")
        out = judge_requirement(_req(), [ev])
        assert out.state == "部分满足"
        assert out.score == 2

    def test_s2_bystander_with_recent_contact(self):
        """命中 ≥2 但旁观且近 3 年内 → 2 分。"""
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统", role="旁观")
        out = judge_requirement(_req(), [ev])
        assert out.state == "部分满足"
        assert out.score == 2

    def test_s2_stale_usage(self):
        """命中 ≥2 但 3–5 年前 → 2 分。"""
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统", role="主导",
                 tr={"start_year": 2020, "end_year": 2022, "recent_3y": False,
                     "stale_3_to_5y": True, "all_before_5y": False})
        out = judge_requirement(_req(), [ev])
        assert out.state == "部分满足"
        assert out.score == 2

    def test_s1_no_recent_contact(self):
        """命中 ≤1 且无近期接触 → 1 分。"""
        # 夹具从显式 end_year 推导：2016 < now-5=2021 ⇒ all_before_5y=True
        # （Task A 修边界后该推导不变，旧行为下亦然）。
        ev = _ev(quote="使用 Java 开发订单系统", role="主导",
                 tr={"start_year": 2015, "end_year": 2016, "recent_3y": False,
                     "stale_3_to_5y": False, "all_before_5y": True})
        out = judge_requirement(_req(), [ev])
        assert out.state == "部分满足"
        assert out.score == 1

    def test_s1_all_evidence_before_five_years(self):
        """全部证据来自 5 年前 → 1 分。"""
        # 夹具从显式 end_year 推导：2016 < now-5=2021 ⇒ all_before_5y=True
        # （Task A 修边界后该推导不变，旧行为下亦然）。
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统", role="主导",
                 tr={"start_year": 2015, "end_year": 2016, "recent_3y": False,
                     "stale_3_to_5y": False, "all_before_5y": True})
        out = judge_requirement(_req(), [ev])
        assert out.score == 1

    def test_score_never_outside_1_to_5(self):
        for role in ("主导", "参与", "旁观"):
            for quote in ("Java", "Java 与 Spring", "Java 与 Spring 与 MySQL"):
                out = judge_requirement(_req(), [_ev(quote=quote, role=role)])
                assert out.score is None or 1 <= out.score <= 5

    def test_state_score_correspondence_is_valid(self):
        """state 与 score 必须一一对应（PRD 落库校验器强制）。"""
        from app.services.scoring import validate_state_score
        for role in ("主导", "参与", "旁观"):
            for quote in ("Java", "Java 与 Spring", "Java 与 Spring 与 MySQL"):
                out = judge_requirement(_req(), [_ev(quote=quote, role=role)])
                validate_state_score(out.state, out.score)


# ---------------------------------------------------------------- 门槛三态


class TestGateThreeStates:
    """PRD §聚合与护栏第 3 条：只有「不通过」触发不可投。"""

    def _gate_req(self, required=None, negative=None, min_scale=None):
        return _req(
            is_gate=True,
            gate_rule={
                "required_signals": required if required is not None else ["本科学历"],
                "negative_signals": negative or [],
                "min_scale": min_scale,
                "bypassable": True,
            },
            signals=["本科学历", "学士"],
        )

    def test_gate_unmentioned_when_no_evidence(self):
        req = self._gate_req()
        out = judge_requirement(req, [])
        assert out.gate_state == "未提及"
        assert out.state == "简历未证明"

    def test_gate_passed_when_signal_hit(self):
        req = self._gate_req()
        ev = _ev(quote="本科学历，计算机科学与技术专业")
        out = judge_requirement(req, [ev])
        assert out.gate_state == "通过"

    def test_gate_failed_on_negative_signal(self):
        """命中 negative_signals → 不通过。

        negative_signals 是「简历里出现即构成冲突」的表述。
        门槛要求「全日制本科」时，冲突表述是「非全日制」「自考」这类词。
        """
        req = self._gate_req(negative=["非全日制", "自考本科"])
        ev = _ev(quote="本科为自考非全日制本科")
        out = judge_requirement(req, [ev])
        assert out.gate_state == "不通过"

    def test_negated_signal_does_not_false_trigger(self):
        """反向保护：要求词本身出现在否定表述里时，不得误判为不通过。

        「全日制本科」出现在「非全日制本科」中 —— 这段简历说的是「非全日制」，
        不是冲突，而是对「全日制」要求的**否定**，应当判不通过的是
        「非全日制」这条信号，而不是「全日制本科」。
        """
        req = self._gate_req(negative=["全日制本科"])
        ev = _ev(quote="本科为自考非全日制本科")
        out = judge_requirement(req, [ev])
        assert out.gate_state != "不通过"

    def test_gate_failed_on_quant_below_floor(self):
        """量化值低于硬性下限 → 不通过。"""
        req = self._gate_req(required=["管理规模"], min_scale="10人")
        ev = _ev(quote="带领 3 人小组完成订单系统重构", quant="管理 3 人团队")
        out = judge_requirement(req, [ev])
        assert out.gate_state == "不通过"

    def test_unmentioned_gate_does_not_block(self):
        """PRD 用例 1b：简历不提 → 不置顶不可投。"""
        req = self._gate_req()
        out = judge_requirement(req, [])
        assert out.gate_state == "未提及"
        assert out.gate_state != "不通过"

    def test_non_gate_requirement_has_no_gate_state(self):
        req = _req(is_gate=False)
        out = judge_requirement(req, [_ev()])
        assert out.gate_state is None

    def test_gate_reason_is_populated(self):
        req = self._gate_req()
        out = judge_requirement(req, [])
        assert out.gate_reason


# ---------------------------------------------------------------- 匹配逻辑


class TestMatching:
    def test_match_by_signal(self):
        req = _req(signals=["Java", "Spring"])
        ev = _ev(quote="使用 Java 与 Spring 开发")
        matched = match_evidence(req, [ev])
        assert len(matched) == 1
        assert matched[0].signal_count == 2

    def test_no_match_returns_empty(self):
        req = _req(signals=["Rust", "Zig"])
        matched = match_requirement = match_evidence(req, [_ev()])
        assert matched == []

    def test_match_by_capability_name(self):
        """能力名出现在证据里也算命中。"""
        req = _req(signals=[], capability="Java开发")
        ev = _ev(quote="独立完成 Java开发相关模块")
        matched = match_evidence(req, [ev])
        assert len(matched) == 1

    def test_matched_cites_evidence_codes(self):
        req = _req()
        ev = _ev(code="E07", quote="使用 Java 与 Spring 开发")
        out = judge_requirement(req, [ev])
        assert out.cited_ev == ["E07"]

    def test_cited_ev_capped_at_five(self):
        req = _req()
        evs = [_ev(code=f"E{i:02d}", quote="使用 Java 与 Spring 开发") for i in range(8)]
        out = judge_requirement(req, evs)
        assert len(out.cited_ev) <= 5


class TestUnionSignalCount:
    """命中信号数是并集，不是最大值。

    口径变更的回归点：并集口径**没有改动任何既有断言** ——
    现有断言里只有一条用了多条证据，且每条都命中 2 个信号。
    也就是说这个变更当时完全没有测试覆盖，所以必须补。
    """

    def test_two_evidence_one_signal_each_is_satisfied(self):
        """两条证据各命中 1 个不同信号 → 命中 2 项 → 满足。

        取最大值会算成 1，把满足判成部分满足 —— 白扣一档。

        带量化成果是为了落到 s=5：主导 + 命中 2 项 + 近 3 年 + 有量化
        —— 缺量化只有 s=4（见 `apply_anchor_table` 的五档表）。
        """
        req = _req(signals=["Java", "Spring"])
        a = _ev(code="E01", quote="使用 Java 开发订单系统",
                quant="QPS 从 500 提升到 3000")
        b = _ev(code="E02", quote="用 Spring Boot 搭建服务")
        out = judge_requirement(req, [a, b])
        assert out.hit_signal_count == 2
        assert out.state == "满足"
        assert out.score == 5

    def test_same_signal_twice_is_still_one(self):
        req = _req(signals=["Java"])
        a = _ev(code="E01", quote="使用 Java 开发订单系统")
        b = _ev(code="E02", quote="Java 相关经验")
        out = judge_requirement(req, [a, b])
        assert out.hit_signal_count == 1


class TestSignalMatching:
    """信号匹配的口径：判定层必须跟检索层一致。

    检索层（`vocabulary._score_pool`）用词项级匹配 `signal_matches`，
    判定层如果只做整串包含，就会自相矛盾：
    「这条要求挂靠到了『Java后端开发』标签」（检索说找得到）
    vs「简历中未找到相关描述」（判定说找不到）。
    """

    def test_compound_signal_matches_by_term(self):
        """词表信号比简历里写的更长时，词项命中也算命中。"""
        req = _req(signals=["Java开发"])
        ev = _ev(quote="使用 Java 与 Spring Boot 搭建核心下单链路")
        matched = match_evidence(req, [ev])
        assert len(matched) == 1, "信号『Java开发』应命中词项 java"
        assert matched[0].signal_count == 1

    def test_ascii_signal_still_respects_word_boundary(self):
        """放松到词项级之后，词边界不能跟着失效。

        `ai` 不能命中 `email` —— 否则「命中信号数」虚高，s 档整体上浮，
        而用户看不出任何异常。
        """
        req = _req(signals=["ai"])
        ev = _ev(quote="负责 email 系统的开发")
        assert match_evidence(req, [ev]) == []

    def test_unrelated_signal_still_does_not_match(self):
        req = _req(signals=["Rust"])
        ev = _ev(quote="使用 Java 与 Spring 开发")
        assert match_evidence(req, [ev]) == []


class TestUnknownTimeIsNotStale:
    """证据没写时间 → 不知道新旧，不按「不近期」扣分。

    学历、证书、职称、项目片段常常不带年份。
    把「不知道」当成「很久以前」，会让 2015 年拿的学位证
    因为「简历上没写年份」而被判成最差的一档。
    """

    def test_evidence_without_time_is_not_penalized(self):
        """命中 1 项信号、证据无时间信息 → 2 分，不是 1 分。"""
        req = _req(signals=["本科"])
        ev = _ev(quote="本科毕业于某大学", tr=None)
        out = judge_requirement(req, [ev])
        assert out.score == 2, f"无时间信息不该判成 1 分，实际 {out.score}"

    def test_evidence_with_old_time_is_still_penalized(self):
        """有时间信息且确实陈旧 → 仍判 1 分。"""
        req = _req(signals=["Java"])
        ev = _ev(
            quote="使用 Java 开发订单系统",
            tr={"start_year": 2015, "end_year": 2018,
                "recent_3y": False, "stale_3_to_5y": False, "all_before_5y": True},
        )
        out = judge_requirement(req, [ev])
        assert out.score == 1, f"五年前的证据应判 1 分，实际 {out.score}"

    def test_evidence_without_time_can_reach_满足(self):
        """命中 ≥2 且角色主导、无时间信息 → 可以判满足。"""
        req = _req(signals=["本科", "学士"])
        ev = _ev(quote="本科毕业于某大学，获学士学位", tr=None)
        out = judge_requirement(req, [ev])
        assert out.state == "满足", f"实际 {out.state}（{out.reason}）"


# ---------------------------------------------------------------- 文案规范


class TestCopy:
    """PRD §文案规范：禁止「你不具备」「缺失该能力」这类表述。

    **禁词清单住在生产代码里**（`judging.BANNED_PHRASES`）——
    模型路径把外部模型的自由文本直接放进报告，清单若只在测试里守着，
    模型路径就没人管。这里 import 生产那份，不另抄一份。
    """

    BANNED = BANNED_PHRASES

    def test_banned_list_is_the_production_one(self):
        """这份清单必须就是生产代码那一份（同一个对象）。

        **不许在测试里再抄一份。** 抄两份就会漂 ——
        守卫用的那份与测试断言的那份一旦不同步，
        「测试全绿但守卫没生效」这种事就查不出来了。
        """
        from app.services.judging import BANNED_PHRASES as production

        assert self.BANNED is production

    def test_banned_list_is_not_empty(self):
        """清单不能被悄悄清空 —— 空清单的守卫是空守卫。"""
        assert self.BANNED, "禁词清单空了 —— 守卫就形同虚设"
        assert all(w and w.strip() == w for w in self.BANNED)

    def test_unproven_copy_is_neutral(self):
        out = judge_requirement(_req(), [])
        for w in self.BANNED:
            assert w not in out.reason
            assert w not in out.missing
        assert "检索范围" in out.reason

    def test_partial_copy_says_what_is_missing(self):
        ev = _ev(quote="使用 Java 开发")
        out = judge_requirement(_req(), [ev])
        assert "缺少" in out.missing

    def test_satisfied_copy_cites_evidence(self):
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统")
        out = judge_requirement(_req(), [ev])
        assert "证据" in out.reason


class TestZeroHitsButRetrievedEvidence:
    """「命中 0 项，但检索到了经历」的文案 —— Task 12-A。

    模型把候选证据全否了，但**检索是找到了东西的**。
    写「只命中 0 项信号，证据不足」，用户读到的是「系统没找到」；
    事实是「找到了，都没算数」。文案与事实打架，用户只会觉得系统坏了。
    """

    NOTE = "检索范围内找到 2 条相关经历，但都不足以证明本条要求"

    def test_reason_does_not_say_only_zero_signals(self):
        out = compose_reason("部分满足", 2, "", 0, rejected_count=2)
        assert "只命中 0 项信号" not in out
        assert "证据不足" not in out
        assert self.NOTE in out

    def test_missing_does_not_say_the_second_signal(self):
        """「缺少第二个证据信号」是在说「已经有一个、缺第二个」——
        事实是「一个都没算数」。"""
        out = build_missing(_req(), "部分满足", 2, 0, "", rejected_count=2)
        assert "缺少第二个证据信号" not in out
        assert out

    def test_unproven_and_partial_share_one_sentence(self):
        """**同一句话只有一份** —— 抄两份就会漂。

        「简历未证明」分支与「命中 0 项但检索有结果」分支说的是同一件事，
        两处逐字相同才说明是共用了一份实现。
        """
        unproven = compose_reason("简历未证明", None, "", 0, rejected_count=2)
        partial = compose_reason("部分满足", 2, "", 0, rejected_count=2)
        assert self.NOTE in unproven
        assert self.NOTE in partial

    def test_no_note_when_nothing_was_retrieved(self):
        """检索为空 → 没有「检索范围内找到 N 条」这句（确实没找到）。"""
        out = compose_reason("简历未证明", None, "", 0, rejected_count=0)
        assert "检索范围内找到" not in out
        assert out == "简历中未找到相关描述，可展开查看检索范围"

    def test_accepted_and_rejected_are_not_mixed_up(self):
        """M1 —— **数字与措辞不许自相矛盾**。

        旧口径：N 数的是候选集总数（混着被采纳的证据），
        措辞却是「但都不足以证明」——
        「采纳 1 条、否了 2 条」会写成「找到 3 条，但都不足以证明」。
        """
        out = compose_reason("部分满足", 1, "", 0,
                             rejected_count=2, accepted_count=1)
        assert "都不足以证明" not in out
        assert "检索范围内找到 3 条相关经历" in out
        assert "其余 2 条不足以证明本条要求" in out

    def test_the_two_paths_still_share_one_sentence(self):
        """**同一句话只有一份** —— 抄两份就会漂。"""
        unproven = compose_reason("简历未证明", None, "", 0, rejected_count=2)
        partial = compose_reason("部分满足", 2, "", 0, rejected_count=2)
        assert self.NOTE in unproven
        assert self.NOTE in partial

    def test_pure_path_with_empty_retrieval_is_still_unproven(self):
        """**纯计算路径一个字都不许动** —— 检索为空仍然是「简历未证明 / None」。"""
        out = judge_requirement(_req(), [])
        assert out.state == "简历未证明"
        assert out.score is None
        assert out.reason == "简历中未找到相关描述，可展开查看检索范围"
        assert out.missing == "简历中未找到相关描述"


class TestPurePathZeroHitsCopy:
    """I-5 —— 纯计算路径「命中 0 项」的文案与缺失点写反了。

    场景：一条门槛要求，简历写「参与高并发架构的容量规划」——
    证据命中的是**门槛信号**（在 `effective_signals` 里，
    但既不在 aspects 也不在 identity）→ 命中数 n=0。

    纯计算路径此前落回 `_build_reason` 的「命中 ≤1 项」那一支：
    理由「有相关经历，但只命中 0 项信号，证据不足」——
    读来像「系统什么都没找到」；
    缺失点「缺少第二个证据信号」—— 事实是一个都没算数，与事实相反。

    模型路径同一情形走 `_rejected_note`
    （「检索范围内找到 N 条相关经历，但都不足以证明本条要求」）——
    **同一个逻辑结果，两种文案**，而纯计算路径是 V3.1 已上线路径。
    """

    @staticmethod
    def _req_zero_hit():
        return StructuredRequirement(
            req_code="R01", text="具备高并发架构的容量规划经验",
            level="must", paragraph="要求段", wording="必须", count=1,
            signals=[], is_gate=True,
            gate_rule={"required_signals": ["高并发架构的容量规划"],
                       "negative_signals": []},
            capability="分布式系统设计", rubric={},
            # 门槛信号既不是细项也不是身份写法 → 命中数 0
            search_trace={"counting_groups": {"aspects": ["接口开发"],
                                              "identity": ["分布式系统设计"]}},
        )

    @staticmethod
    def _ev_gate_hit():
        return _ev(quote="参与高并发架构的容量规划")

    def test_the_case_is_really_zero_hits(self):
        """前提：这条确实是「检索到了、但一项都没算数」。"""
        out = judge_requirement(self._req_zero_hit(), [self._ev_gate_hit()])
        assert out.hit_signal_count == 0
        assert out.state == "部分满足"
        assert out.score == 1

    def test_the_reason_says_the_evidence_was_found_but_did_not_count(self):
        out = judge_requirement(self._req_zero_hit(), [self._ev_gate_hit()])
        assert "只命中 0 项信号" not in out.reason
        assert "证据不足" not in out.reason
        assert "检索范围内找到 1 条相关经历" in out.reason
        assert "都不足以证明本条要求" in out.reason

    def test_the_missing_point_is_not_the_second_signal(self):
        """「缺少第二个证据信号」是在说「已经有一个、缺第二个」——
        事实是「一个都没算数」。"""
        out = judge_requirement(self._req_zero_hit(), [self._ev_gate_hit()])
        assert "缺少第二个证据信号" not in out.missing
        assert out.missing == "缺少能直接证明本条要求的相关描述"

    def test_the_pure_path_uses_the_same_sentence_as_the_model_path(self):
        """**同一句话只有一份** —— 两条路径共用 `_rejected_note`。

        纯计算路径此前落不到这一支（`compose_reason` 的 n==0 分支
        要求 `rejected_count or accepted_count` 非零，纯计算路径不传），
        于是同一件事长出两种说法。
        """
        pure = judge_requirement(self._req_zero_hit(), [self._ev_gate_hit()])
        model = compose_reason("部分满足", 1, "", 0, rejected_count=1)
        assert pure.reason == model

    def test_one_hit_keeps_its_own_copy(self):
        """**不许连坐** —— 命中 1 项还是「只命中 1 项信号，证据不足」。"""
        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java 开发", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["Java"], rubric={},
            search_trace={"counting_groups": {"aspects": ["Java"],
                                              "identity": []}},
        )
        out = judge_requirement(req, [_ev(quote="使用 Java 开发订单系统")])
        assert out.hit_signal_count == 1
        assert "只命中 1 项信号" in out.reason
        assert out.missing == "缺少第二个证据信号"


# ---------------------------------------------------------------- 候选集

class TestCandidateSet:
    """候选集 = 严格命中 ∪ 词面相似 Top-K。

    **为什么要有相似召回**
    判定层的信号匹配是**词项级**的（见 `TestSignalMatching`）：
    信号 `Java开发` 里的词项 `java` 落在简历里就能被严格匹配捞到。
    相似召回真正要救的缺口是：**信号词项与证据毫无重叠，
    但要求（能力名，没有能力名时是要求原文）与证据有字面重叠**。
    """

    def test_strict_hit_goes_to_strict(self):
        req = _req(signals=["Java"])
        ev = _ev(quote="使用 Java 开发订单系统")
        cands = build_candidates(req, [ev])
        assert [m.evidence.ev_code for m in cands.strict] == ["E01"]
        assert cands.similar == []

    def test_similar_recall_when_strict_misses(self):
        """严格命中为空时，相似召回把「差一点」的证据捞回来。

        信号「Docker」与证据毫无词项重叠 → 严格匹配不上；
        但要求原文说「Kubernetes 集群运维」，证据里写了 Kubernetes → 召回来。
        """
        req = _req(signals=["Docker"], text="熟悉 Kubernetes 集群运维")
        ev = _ev(quote="搭建了 Kubernetes 集群")
        cands = build_candidates(req, [ev])
        assert cands.strict == []
        assert len(cands.similar) == 1
        assert cands.similar[0].evidence.ev_code == "E01"

    def test_similar_recall_does_not_duplicate_strict(self):
        """已经在严格命中里的证据不重复出现在相似召回里。

        两条证据都严格命中（都写了 Java）→ 相似召回必须一条都不收。
        去掉 strict_codes 排除的话，两条都会因词项重叠被召回 —— 本用例钉住这个排除。
        """
        req = _req(signals=["Docker", "Java"])
        a = _ev(code="E01", quote="使用 Docker 与 Java 部署服务")
        b = _ev(code="E02", quote="使用 Java 开发订单系统")
        cands = build_candidates(req, [a, b])
        assert {m.evidence.ev_code for m in cands.strict} == {"E01", "E02"}
        assert cands.similar == []

    def test_similar_recall_is_capped(self):
        """召回条数封顶 —— 不相关经历不能一股脑塞给模型。"""
        req = _req(signals=["Docker"], text="熟悉 Java 后端开发")
        evs = [_ev(code=f"E{i:02d}", quote=f"使用 Java 搭服务 {i}") for i in range(1, 9)]
        cands = build_candidates(req, evs)
        assert len(cands.similar) == SIMILAR_RECALL_K

    def test_unrelated_evidence_is_not_recalled(self):
        """毫不相干的证据不该被捞进来 —— 相似召回要有底线。"""
        req = _req(signals=["Kubernetes"])
        ev = _ev(quote="负责公司前台页面的 CSS 样式调整")
        cands = build_candidates(req, [ev])
        assert cands.strict == []
        assert cands.similar == []

    def test_capability_substring_leaves_the_candidate_set_entirely(self):
        """**候选集收缩** —— 兜底删掉后的用户可见变更，必须钉住。

        能力名「Go」、证据原文「使用 Golang 重构网关」：
        改前靠「能力名裸子串」兜底进 `strict`；删掉后 `strict` 空了，
        而 `similar` 也捞不回来 —— `covered_ratio` 同样按词边界判，
        「golang」里没有独立的「go」词项。

        于是这条证据**整条从送给模型的候选集里消失**。
        用户展开检索轨迹会少一条 —— 这是用户可见的变更，
        没有回归防护就会在下一次「优化一下匹配」时被悄悄改回来。

        所以这里断的是**候选集**（不是 `match_evidence`）：
        `strict` 与 `similar` 都必须是空。
        """
        req = _req(signals=[], capability="Go")
        ev = _ev(quote="使用 Golang 重构网关")
        cands = build_candidates(req, [ev])
        assert cands.strict == []
        assert cands.similar == []
        assert cands.codes() == []

    def test_all_keeps_strict_before_similar(self):
        """strict 在前、similar 在后 —— 模型先看到搜到的，再看到召回的。"""
        req = _req(signals=["Docker"])
        a = _ev(code="E01", quote="使用 Docker 与 Java 部署服务")   # 严格命中（Docker）
        b = _ev(code="E02", quote="使用 Java 开发订单系统")          # 信号对不上，靠原文词项召回
        cands = build_candidates(req, [a, b])
        assert [m.evidence.ev_code for m in cands.strict] == ["E01"]
        assert [m.evidence.ev_code for m in cands.similar] == ["E02"]
        assert cands.codes() == ["E01", "E02"]


class TestEffectiveSignals:
    """信号全集只有一份 —— 两条路径必须用同一份。"""

    def test_includes_requirement_signals(self):
        req = _req(signals=["Java", "Spring"])
        assert effective_signals(req) == ["Java", "Spring"]

    def test_includes_gate_required_signals(self):
        """门槛的正向信号也要算数 —— 否则门槛恒为「未提及」。"""
        req = _req(signals=["Java"], is_gate=True,
                   gate_rule={"required_signals": ["本科及以上学历"]})
        assert "本科及以上学历" in effective_signals(req)

    def test_no_duplicates(self):
        req = _req(signals=["Java", "Spring"], is_gate=True,
                   gate_rule={"required_signals": ["Java", "本科"]})
        sigs = effective_signals(req)
        assert len(sigs) == len(set(sigs))

    def test_the_capability_is_not_duplicated_when_it_is_already_a_signal(self):
        """能力名已经在信号集里时**不许再追加一份**（台账 #11）。

        多一份同样的信号，命中数就可能被数成两项 ——
        这条去重动的是 PRD 冻结的纯计算路径，得钉住。
        """
        req = _req(signals=["Java", "Spring"], capability="Java")
        assert effective_signals(req) == ["Java", "Spring"]

    def test_the_first_occurrence_wins_and_the_order_is_kept(self):
        """去重是「保留第一次出现」，顺序不动（台账 #11）。"""
        req = _req(signals=["Java", "Spring", "Java"], is_gate=True,
                   gate_rule={"required_signals": ["Spring", "本科"]})
        assert effective_signals(req) == ["Java", "Spring", "本科"]


# ---------------------------------------------------------------- 不变量


class TestHitSignalsStayInsideUniverse:
    """**不变量：纯计算路径的命中集 ⊆ 有效信号全集。**

    这条不变量被破过两次，两次都是兜底分支干的：

    - 「能力名整串命中」用裸子串（`capability in haystack`），
      绕开了 `signal_matches` 的词边界 —— `Go` 命中 `Golang`、
      `Java` 命中 `JavaScript`。模型路径用 `signal_matches`，
      判不出这种命中，于是纯计算路径比模型路径更松。
    - 「要求原文整串命中」产出 `requirement.text[:20]` ——
      这个词**根本不在** `effective_signals` 里。模型路径永远产不出它。

    两条兜底都已删除。现在命中集恒为全集的子集，两条路径可比。
    """

    def test_three_evidence_with_different_signals(self):
        """三条信号各不相同的证据 —— 每一项命中都必须在全集里。"""
        req = _req(signals=["Java", "Spring", "MySQL"])
        evs = [
            _ev(code="E01", quote="使用 Java 开发订单系统"),
            _ev(code="E02", quote="用 Spring Boot 搭建服务"),
            _ev(code="E03", quote="基于 MySQL 存储订单数据"),
        ]
        universe = set(effective_signals(req))
        matched = match_evidence(req, evs)
        assert len(matched) == 3
        seen = set()
        for m in matched:
            assert m.hit_signals, "每条证据都该命中至少一项"
            for sig in m.hit_signals:
                assert sig in universe, f"命中集越界：{sig!r} ∉ {universe}"
                seen.add(sig)
        assert seen == {"Java", "Spring", "MySQL"}

    def test_capability_substring_does_not_create_a_hit(self):
        """能力名走词边界，不走裸子串 —— `Go` 命中不了 `Golang`。

        裸子串下 `Go` 是 `Golang` 的子串 → 命中。
        词边界下 `Golang` 里没有独立的 `Go` → 不命中。
        模型路径用的就是词边界那条规则，两条路径必须一致。
        """
        req = _req(signals=[], capability="Go")
        ev = _ev(quote="使用 Golang 重构网关")
        assert match_evidence(req, [ev]) == []

    def test_capability_still_hits_when_word_boundary_allows(self):
        """反过来：能力名**按词边界**能对上时，照样命中。

        删掉的是「绕开词边界的裸子串」，不是能力名本身。
        能力名在 `effective_signals` 里，由 `signal_matches` 匹配。
        """
        req = _req(signals=[], capability="Java开发")
        ev = _ev(quote="独立完成 Java开发相关模块")
        matched = match_evidence(req, [ev])
        assert len(matched) == 1
        assert matched[0].hit_signals == ["Java开发"]

    def test_requirement_text_fallback_is_gone(self):
        """要求原文整串出现在证据里，**不再**兜底成一次命中。

        改前产出 `requirement.text[:20]` —— 一个不在信号全集里的词。
        模型路径产不出这种信号，纯计算路径也不该产出。
        """
        req = _req(signals=["Redis"], text="熟悉Java开发")
        ev = _ev(quote="熟悉Java开发经验，负责订单系统")
        assert match_evidence(req, [ev]) == []

    def test_hit_set_is_a_subset_after_text_fallback_removal(self):
        """兜底删掉后，命中集恒为全集的子集。

        **断言必须落在非空的命中集上** —— 原来那版在 `matched == []` 时
        断言循环一次都不执行，是条空断言：全绿时对回归没有咬合力。

        所以这里补一段**正例**：用三信号数据（`{Java, Spring, MySQL}`）
        让命中集非空，再逐项断言 ∈ `effective_signals(req)`。
        不变量在「有命中」时也成立，才是真的被钉住。
        """
        req = _req(signals=["Redis"], text="熟悉Java开发",
                   capability="Go")
        ev = _ev(quote="熟悉Java开发经验，使用 Golang 重构网关")
        universe = set(effective_signals(req))
        matched = match_evidence(req, [ev])
        # 这条要求**一个信号都不该命中**：文本兜底（原文整串）与
        # 能力名兜底（`Go` ⊂ `Golang`）两条都已删掉。
        # 断言落在**非空**的期望上 —— 原来的 `for` 循环在空集时一次都不跑。
        assert matched == []
        for m in matched:
            for sig in m.hit_signals:
                assert sig in universe

        # 正例：命中集非空时，子集不变量同样成立。
        req2 = _req(signals=["Java", "Spring", "MySQL"])
        evs2 = [
            _ev(code="E01", quote="使用 Java 开发订单系统"),
            _ev(code="E02", quote="用 Spring Boot 搭建服务"),
            _ev(code="E03", quote="基于 MySQL 存储订单数据"),
        ]
        universe2 = set(effective_signals(req2))
        matched2 = match_evidence(req2, evs2)
        assert len(matched2) == 3, "正例：三条证据都该有命中"
        seen = set()
        for m in matched2:
            assert m.hit_signals, "正例：每条证据都该命中至少一项"
            for sig in m.hit_signals:
                assert sig in universe2, f"命中集越界：{sig!r} ∉ {universe2}"
                seen.add(sig)
        assert seen == {"Java", "Spring", "MySQL"}


class TestEvidenceHaystack:
    """信号匹配的对象只有一份 —— 两条路径必须调同一个函数。

    纯计算路径算在「原文 + 动作 + 技术」上；模型路径若只拿 `raw_quote` 验证，
    就会漏掉 `tech` 里的信号 —— 那不是判断差异，是口径差异，
    模型路径的命中数会系统性偏少，分数系统性偏低。
    """

    def test_joins_quote_action_and_tech(self):
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统",
                 action="设计并实现下单链路", tech="Java, Spring Cloud, MySQL")
        hay = evidence_haystack(ev)
        assert "使用 Java 与 Spring Cloud 开发订单系统" in hay
        assert "设计并实现下单链路" in hay
        assert "Java, Spring Cloud, MySQL" in hay

    def test_skips_empty_parts(self):
        """空的 action / tech 不能留下多余的分隔空格。"""
        ev = _ev(quote="使用 Java 开发订单系统", action="", tech="")
        assert evidence_haystack(ev) == "使用 Java 开发订单系统"

    def test_tech_only_signal_counts_as_a_hit(self):
        """只出现在 `tech` 里的信号也算命中 —— 纯计算路径认它。"""
        ev = _ev(quote="使用 Java 与 Spring Cloud 开发订单系统",
                 tech="Java, Spring Cloud, MySQL")
        matched = match_evidence(_req(), [ev])
        assert len(matched) == 1
        assert "MySQL" in matched[0].hit_signals
