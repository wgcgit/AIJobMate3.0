"""逐项判定的模型层 —— 解析与结构校验

**这里测的是「模型说了什么之后，系统信什么」。**

模型是外部输入：它可能给坏 JSON、可能引用不存在的证据、
可能报一个原文里根本没有的信号。

**本文件只测结构校验。** 信号能不能映射回规范写法、
能不能在证据原文里对上、模型判的与纯计算判的对不对账 ——
那是下一层（用 `vocabulary.signal_matches`）的事，不在本层。
"""

import json
import os
import re
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.judging import (  # noqa: E402
    CandidateSet,
    MatchedEvidence,
    effective_signals,
    evidence_haystack,
    match_evidence,
    matcher_hit_signals,
)
from app.services.llm import CallMeter, LLMClient, LLMTimeout  # noqa: E402
from app.services.model_judging import (  # noqa: E402
    DROP_REASON_NOT_IN_EVIDENCE,
    DROP_REASON_NOT_IN_UNIVERSE,
    JUDGE_SCHEMA_HINT,
    JUDGING_PROMPT_VERSION,
    JUDGING_SYSTEM,
    ModelEvidence,
    ModelJudgement,
    build_judge_prompt,
    judge_many_with_model,
    judge_requirement_with_model,
    map_signals,
    parse_judge_response,
    reconcile,
    validate_citations,
)
from app.services.structuring import StructuredRequirement  # noqa: E402


class TestJudgingSystem:
    """系统提示词本身也要被守住 —— 它不是提示词的一部分，是全部。"""

    def test_system_states_the_evidence_first_order(self):
        """「先写证据、再写推理、最后落结论」必须写在 system 里。

        `llm.py:384-387` 把 system、schema_hint、user 拼成**一条** user 消息 ——
        没有真正的 system role。顺序规则若只挂在 user 提示词的尾巴上，
        一旦组装方式变了（或者尾巴被删），顺序就没人管了。
        """
        assert "先写证据" in JUDGING_SYSTEM
        assert "再写推理" in JUDGING_SYSTEM
        assert "最后落结论" in JUDGING_SYSTEM

    def test_schema_hint_keeps_its_key_order(self):
        """后面的任务按 `"verdict" in schema_hint` 分派 —— 键名与顺序不能动。"""
        assert '"verdict"' in JUDGE_SCHEMA_HINT
        assert JUDGE_SCHEMA_HINT.index('"evidence"') < JUDGE_SCHEMA_HINT.index('"reasoning"')
        assert JUDGE_SCHEMA_HINT.index('"reasoning"') < JUDGE_SCHEMA_HINT.index('"verdict"')
        assert JUDGE_SCHEMA_HINT.index('"verdict"') < JUDGE_SCHEMA_HINT.index('"score"')

    def test_signal_rule_matches_signal_matches_semantics(self):
        """信号规则不能比校验器更严。

        `vocabulary.signal_matches` 有词项级路径：证据的词项可以落在
        信号里面（「Java后端开发」的 `java` 落在信号「Java语言」里）。
        提示词若只准「逐字出现」，模型就会少报 ——
        两条路径命中数不同，「换了一套口径」。
        """
        from app.services.vocabulary import signal_matches

        # 契约本身：这两个信号都该命中
        assert signal_matches("Java后端开发", "Java")
        assert signal_matches("Java后端开发", "Java语言")

        # 提示词必须把「不必逐字出现」讲清楚
        assert "不必逐字出现" in JUDGING_SYSTEM
        assert "Java后端开发" in JUDGING_SYSTEM

    def test_signal_rule_states_the_ascii_word_boundary(self):
        """英文信号要按**词边界**匹配 —— 提示词必须说清楚。

        `vocabulary.contains_signal` 对纯 ASCII 的信号要求词边界：
        `signal_matches("SpringBoot", "Spring")` 是 False
        （`Spring` 的字母紧挨着 `Boot`）。
        提示词若只说「按组成词对就行」，模型会以为「SpringBoot」里有「Spring」——
        那是一条校验器不接受的读法，模型就会多报。
        多报无害（下游会丢掉对不上的信号），但提示词不该邀请一种
        校验器直接拒绝的读法。
        """
        from app.services.vocabulary import signal_matches

        # 契约本身：英文的词边界是硬的
        assert signal_matches("SpringBoot", "Spring") is False

        # 提示词必须把这条讲出来
        assert "词边界" in JUDGING_SYSTEM
        assert "SpringBoot" in JUDGING_SYSTEM


class TestParseJudgeResponse:

    def test_valid_response(self):
        raw = {
            "evidence": [
                {"ev_code": "E03", "counts": True,
                 "hit_signals": ["Java"], "why": "主导过"},
            ],
            "reasoning": "简历里主导过 Java 开发",
            "verdict": "满足",
            "score": 5,
        }
        m = parse_judge_response(raw)
        assert isinstance(m, ModelJudgement)
        assert isinstance(m.evidence[0], ModelEvidence)
        assert m.verdict == "满足"
        assert m.score == 5
        assert m.reasoning == "简历里主导过 Java 开发"
        assert len(m.evidence) == 1
        assert m.evidence[0].ev_code == "E03"
        assert m.evidence[0].counts is True

    def test_not_a_dict_raises(self):
        with pytest.raises(ValueError):
            parse_judge_response(["不是对象"])

    def test_missing_evidence_array_raises(self):
        with pytest.raises(ValueError):
            parse_judge_response({"reasoning": "x", "verdict": "满足", "score": 4})

    def test_illegal_verdict_raises(self):
        """状态非法 → 抛。

        状态只有三个取值，模型给了第四个，
        说明它的输出整体不可信 —— 抛出去走兜底，
        比猜一个默认值好：猜出来的默认值会被当成模型的判断。
        """
        with pytest.raises(ValueError):
            parse_judge_response({
                "evidence": [], "reasoning": "x",
                "verdict": "完全满足", "score": 5,
            })

    def test_non_numeric_score_raises(self):
        with pytest.raises(ValueError):
            parse_judge_response({
                "evidence": [], "reasoning": "x",
                "verdict": "满足", "score": "很高",
            })

    def test_float_score_is_truncated_not_rejected(self):
        """5.7 → 5，不抛。

        同一个数，JSON 里写成数字 5.7 能读、写成字符串 "5.5" 却抛，
        说不通 —— 而且抛了就等于整条判定退回纯计算，
        模型写的那段推理白费了。丢掉的小数会在对账那一步显出来。
        """
        m = parse_judge_response({
            "evidence": [], "reasoning": "x",
            "verdict": "满足", "score": 5.7,
        })
        assert m.score == 5

    def test_numeric_string_score_is_truncated_not_rejected(self):
        m = parse_judge_response({
            "evidence": [], "reasoning": "x",
            "verdict": "满足", "score": "5.5",
        })
        assert m.score == 5

    def test_bool_score_raises(self):
        """`True` 当成 1 分没有意义 —— 抛。

        注意 bool 是 int 的子类，所以 `isinstance(True, int)` 为真，
        不显式挡掉的话 True 会悄悄变成 1 分。
        """
        with pytest.raises(ValueError):
            parse_judge_response({
                "evidence": [], "reasoning": "x",
                "verdict": "满足", "score": True,
            })

    def test_out_of_range_score_is_kept_for_reconcile(self):
        """分数超出 1–5 不抛 —— 记进对账差异，由锚定表裁决。

        抛了就等于整条判定退回纯计算，模型写的那段推理也白费了。
        """
        m = parse_judge_response({
            "evidence": [], "reasoning": "x",
            "verdict": "满足", "score": 7,
        })
        assert m.score == 7

    def test_state_score_mismatch_is_kept_for_reconcile(self):
        """满足↔{3,4,5}、部分满足↔{1,2}。不匹配不抛，记进差异。"""
        m = parse_judge_response({
            "evidence": [], "reasoning": "x",
            "verdict": "满足", "score": 2,
        })
        assert m.verdict == "满足"
        assert m.score == 2

    def test_evidence_items_without_code_are_skipped(self):
        m = parse_judge_response({
            "evidence": [
                {"counts": True, "hit_signals": []},
                {"ev_code": "E01", "counts": False, "hit_signals": [], "why": ""},
            ],
            "reasoning": "x", "verdict": "简历未证明", "score": None,
        })
        assert len(m.evidence) == 1
        assert m.evidence[0].ev_code == "E01"

    def test_missing_hit_signals_becomes_empty_list(self):
        m = parse_judge_response({
            "evidence": [{"ev_code": "E01", "counts": True}],
            "reasoning": "x", "verdict": "满足", "score": 4,
        })
        assert m.evidence[0].hit_signals == []

    def test_unproven_allows_null_score(self):
        m = parse_judge_response({
            "evidence": [], "reasoning": "没找到",
            "verdict": "简历未证明", "score": None,
        })
        assert m.verdict == "简历未证明"
        assert m.score is None


class TestParseCounts:
    """`counts` 必须按模型的本意读，不能按 `bool()` 的巧合。

    `bool("false")` 是 `True` —— 模型明明说了这条证据**不算**，
    系统却把它算成算数。那正好与提示词自己的「宁可少认，不可乱认」相反。
    """

    def _counts(self, value):
        raw = {
            "evidence": [{"ev_code": "E01", "counts": value}],
            "reasoning": "x", "verdict": "满足", "score": 4,
        }
        return parse_judge_response(raw).evidence[0].counts

    def test_json_bool_false_is_false(self):
        assert self._counts(False) is False

    def test_json_bool_true_is_true(self):
        assert self._counts(True) is True

    def test_string_false_is_false(self):
        """字符串 "false" 不是真 —— 这是上一个版本漏掉的那一类。"""
        assert self._counts("false") is False

    def test_string_zero_is_false(self):
        assert self._counts("0") is False

    def test_string_empty_is_false(self):
        assert self._counts("") is False

    def test_string_true_is_true(self):
        assert self._counts("true") is True

    def test_string_one_is_true(self):
        assert self._counts("1") is True

    def test_string_yes_is_true(self):
        assert self._counts("yes") is True

    def test_string_chinese_shi_is_true(self):
        assert self._counts("是") is True

    def test_string_true_with_noise_is_true(self):
        """去空白、忽略大小写。"""
        assert self._counts("  TRUE  ") is True

    def test_number_one_is_true(self):
        assert self._counts(1) is True

    def test_number_zero_is_false(self):
        assert self._counts(0) is False

    def test_null_is_false(self):
        assert self._counts(None) is False

    def test_missing_key_is_false(self):
        raw = {
            "evidence": [{"ev_code": "E01"}],
            "reasoning": "x", "verdict": "满足", "score": 4,
        }
        m = parse_judge_response(raw)
        assert m.evidence[0].counts is False

    def test_never_a_non_bool_becomes_true_unless_it_says_true(self):
        """只有明确说「是」的才算真。"""
        for value in ("false", "0", "", None, 0, "no", "否", "off"):
            assert self._counts(value) is False, value


class TestBuildJudgePrompt:
    """提示词里给模型的信号，必须与纯计算路径同一份。"""

    @staticmethod
    def _signal_section(prompt):
        """只取「需要被证明的信号」那一段的第一行非空内容。

        **必须限定在这一段里比。** 在整个提示词里找信号词是空的守卫：
        夹具的要求原文、能力名、门槛规则三处都恰好含那些词，
        把 `effective_signals` 换回 `requirement.signals` 测试照样绿。
        """
        tail = prompt.split("【需要被证明的信号】", 1)[1]
        for line in tail.splitlines():
            if line.strip():
                return line.strip()
        return ""

    def test_prompt_lists_the_whole_signal_universe(self):
        """门槛信号与能力名也要列进去。

        校验那一步映射回的是 `effective_signals(requirement)`。
        提示词若只列 `requirement.signals`，模型就看不到门槛信号与能力名 ——
        模型路径能命中的信号比纯计算路径少，
        「模型判的」和「降级判的」命中数就会不同：那不是降级，是换了一套口径。

        **只比「需要被证明的信号」那一段，且比集合。**
        夹具的要求原文刻意不含门槛信号与能力名 ——
        这样即使有人改回整段提示词里找词，也满足不了这个断言。
        """
        from app.services.judging import effective_signals
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R03",
            # 原文里刻意不含「本科及以上」「高并发架构」——
            # 也与能力名不同名，否则整段搜词就能误判通过
            text="熟悉分布式系统的一致性设计",
            level="P1",
            paragraph="要求段",
            wording="熟悉分布式系统的一致性设计",
            is_gate=True,
            gate_rule={"required_signals": ["本科及以上"]},
            capability="高并发架构",
            signals=["Java"],
        )
        prompt = build_judge_prompt(req, [])

        expected = set(effective_signals(req))
        assert expected == {"Java", "本科及以上", "高并发架构"}

        section = self._signal_section(prompt)
        listed = {s for s in section.split("、") if s and s != "（无）"}
        assert listed == expected, (
            f"信号段只列了 {listed}，应为 {expected} —— "
            f"提示词与纯计算路径不是同一份信号了"
        )

    def test_naive_whole_prompt_search_would_have_been_a_false_pass(self):
        """为什么守卫必须限定在信号段 —— 这个夹具就是证据。

        门槛规则那一行里也有「本科及以上」，原文里也有「Java」——
        在**整个提示词**里找信号词会全部命中，
        把 `effective_signals` 换回 `requirement.signals` 测试照样绿。
        所以断言必须只解析「需要被证明的信号」那一段，并比集合。
        """
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R03",
            text="熟悉分布式系统的一致性设计，熟悉 Java",
            level="P1",
            paragraph="要求段",
            wording="熟悉分布式系统的一致性设计，熟悉 Java",
            is_gate=True,
            gate_rule={"required_signals": ["本科及以上"]},
            capability="高并发架构",
            signals=["Java"],
        )
        prompt = build_judge_prompt(req, [])
        # 整段搜词会命中 —— 所以整段搜词是无效的守卫
        assert "本科及以上" in prompt
        assert "Java" in prompt
        # 真正有效的守卫：只看信号段，比集合
        section = self._signal_section(prompt)
        listed = {s for s in section.split("、") if s and s != "（无）"}
        assert listed == {"Java", "本科及以上", "高并发架构"}

    def test_prompt_says_candidates_are_the_whole_scope(self):
        """模型只能在候选集里挑 —— 提示词必须把这句话说明白。"""
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
        )
        prompt = build_judge_prompt(req, [])
        assert "候选证据" in prompt
        assert "范围之外" in prompt

    def test_prompt_renders_candidates(self):
        """候选证据的编号与原文必须真的进到提示词里。

        `MatchedEvidence.evidence` 或 `EvidenceBlock.raw_quote`
        改个名字，整条模型路径就废了 —— 而这套断言不响，测试照样绿。
        """
        from app.services.evidence import EvidenceBlock
        from app.services.judging import MatchedEvidence
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
        )
        ev = EvidenceBlock(
            ev_code="E07",
            raw_quote="主导过基于 Java 的交易系统重构",
            role="主导",
            time_range={"start_year": 2021, "end_year": 2023},
            result_quant="QPS 提升 3 倍",
        )
        matched = MatchedEvidence(
            evidence=ev, hit_signals=["Java"], signal_count=1,
            is_recent=True, is_stale=False,
        )
        prompt = build_judge_prompt(req, [matched])
        assert "E07" in prompt
        assert "主导过基于 Java 的交易系统重构" in prompt
        # **要断言渲染出来的角色，而不是裸的「主导」。**
        # 夹具的原文「主导过基于 Java 的交易系统重构」里本来就有「主导」二字，
        # 断言 `"主导" in prompt` 早已被原文满足 —— 那是空跑：
        # 把 `EvidenceBlock.role` 改个名或干脆不渲染，测试照样绿。
        # 角色在提示词里渲染成「角色 主导」，那就断这一串。
        assert "角色 主导" in prompt
        assert "2021" in prompt and "2023" in prompt
        assert "有量化成果" in prompt

    def test_role_is_rendered_as_a_field(self):
        """角色字段必须真的被渲染，且要能区别于原文里的字。

        夹具原文里含「主导」，所以这里用一个原文里没有的角色词 ——
        断言它出现在提示词里，就证明是 `role` 字段被渲染了，
        而不是碰巧蹭到原文。
        """
        from app.services.evidence import EvidenceBlock
        from app.services.judging import MatchedEvidence
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
        )
        ev = EvidenceBlock(
            ev_code="E08",
            raw_quote="重构过基于 Java 的交易系统",
            role="负责人",
        )
        matched = MatchedEvidence(
            evidence=ev, hit_signals=["Java"], signal_count=1,
            is_recent=True, is_stale=False,
        )
        prompt = build_judge_prompt(req, [matched])
        assert "角色 负责人" in prompt
        # 原文里根本没有「负责人」三个字，所以这条断言不依赖原文
        assert "负责人" not in ev.raw_quote

    def test_missing_role_falls_back_to_a_default(self):
        """角色缺失时给一个默认值，模型不能看到空的角色栏。"""
        from app.services.evidence import EvidenceBlock
        from app.services.judging import MatchedEvidence
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
        )
        ev = EvidenceBlock(ev_code="E09", raw_quote="做过 Java 相关开发")
        matched = MatchedEvidence(
            evidence=ev, hit_signals=["Java"], signal_count=1,
            is_recent=True, is_stale=False,
        )
        prompt = build_judge_prompt(req, [matched])
        assert "角色 参与" in prompt

    def test_prompt_pins_the_evidence_first_order(self):
        """先写证据、再写推理、最后落结论 —— 顺序规则不能被删掉。"""
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
        )
        prompt = build_judge_prompt(req, [])
        assert "先写证据" in prompt

    def test_rubric_and_gate_rule_are_not_python_reprs(self):
        """判据与门槛规则不能直接吐 Python 的 dict repr。

        单引号、`None`、`True` 混在一段中文提示词里既不像人话，
        也在暗示模型「按 Python 字面量理解」。
        """
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
            is_gate=True,
            gate_rule={"required_signals": ["本科及以上"], "bypassable": False},
            rubric={"min_years": 3, "scale": "日活百万级"},
        )
        prompt = build_judge_prompt(req, [])
        assert "{'min_years'" not in prompt
        assert "'required_signals'" not in prompt
        assert "None" not in prompt
        assert "True" not in prompt
        assert "日活百万级" in prompt
        assert "本科及以上" in prompt

    def test_string_rubric_is_not_silently_dropped(self):
        """判据是字符串时，字符串本身必须进到提示词里。

        `structuring.py:323` 写的是 `rubric=item.get("rubric") or {}` ——
        结构化模型若返回的是字符串，那条判据就原样传过来。
        早先的 `_render_mapping` 把非字典一律渲染成「（无）」，
        于是提示词上写着「判据：（无）」，判据被静默丢掉：
        模型看不到任何内容，也没收到任何报错。
        """
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
            rubric="有三年以上 Java 商业系统开发经验",
        )
        prompt = build_judge_prompt(req, [])
        assert "有三年以上 Java 商业系统开发经验" in prompt
        assert "判据：（无）" not in prompt

    def test_empty_rubric_line_is_omitted(self):
        """真的没有判据时，判据那一行整行都不出。"""
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R01", text="熟悉 Java", level="P1",
            paragraph="要求段", wording="熟悉 Java",
            rubric={},
        )
        prompt = build_judge_prompt(req, [])
        # 空 dict 是 falsy，`build_judge_prompt` 整行都不出
        assert "判据" not in prompt


# ---------------------------------------------------------------- 校验与对账


def _req(signals=None):
    return StructuredRequirement(
        req_code="R01", text="熟悉 Java 开发", level="core",
        paragraph="要求段", wording="优先", count=1,
        signals=signals if signals is not None else ["Java", "Spring", "MySQL"],
        rubric={},
    )


def _cand(code="E01", quote="使用 Java 与 Spring Cloud 开发订单系统", role="主导",
          quant=None, action="", tech=""):
    ev = EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range={"start_year": 2024, "end_year": 2025, "recent_3y": True,
                    "stale_3_to_5y": False, "all_before_5y": False},
        role=role, action=action, tech=tech, scale=None, result_quant=quant,
        span={"start": 0, "end": 10}, confidence="high", verified=1,
    )
    # ⚠️ **命中信号要跟生产一致** ✓ ✓ ——
    # 生产里候选集的命中信号是 `match_evidence` 算出来的
    # （`judging.matcher_hit_signals`）✓ ✓；
    # 夹具以前写死空列表 ⇒ 口径 ③ 之后（命中数按候选集算）
    # 数出来的命中数永远是 0 ⇒ 测的就不是生产口径了 ✓ ✗。
    hits = matcher_hit_signals(_req(), ev)
    return MatchedEvidence(
        evidence=ev, hit_signals=hits, signal_count=len(hits),
        is_recent=True, is_stale=False,
    )


def _model(items, verdict="满足", score=5, reasoning="x"):
    return ModelJudgement(
        evidence=[ModelEvidence(ev_code=c, counts=ok, hit_signals=list(h), why=w)
                  for c, ok, h, w in items],
        reasoning=reasoning, verdict=verdict, score=score,
    )


class TestMapSignals:
    """信号映射 —— 模型可以用自己的话说，但系统只认规范信号。"""

    def test_exact_signal_maps(self):
        kept, dropped = map_signals(["Java"], ["Java", "Spring"], "使用 Java 开发")
        assert kept == ["Java"]
        assert dropped == []

    def test_own_wording_maps_to_canonical(self):
        """模型报 "Java"，要求信号是 "Java开发" → 映射到 "Java开发"。

        直接丢弃会把命中数算成 0，把满足判成未证明 —— 比纯计算还严。
        """
        kept, _dropped = map_signals(["Java"], ["Java开发"], "使用 Java 开发")
        assert kept == ["Java开发"]

    def test_unknown_signal_is_dropped(self):
        """模型报了个要求里没有的信号 → 丢掉（模型编的）。"""
        kept, dropped = map_signals(["Rust"], ["Java", "Spring"], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Rust"]

    def test_signal_not_in_quote_is_dropped(self):
        """信号映射得上，但原文里没有 → 丢掉（模型眼花了）。"""
        kept, dropped = map_signals(["Spring Cloud"], ["Spring Cloud"], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Spring Cloud"]

    def test_empty_requirement_signals_drops_everything(self):
        kept, dropped = map_signals(["Java"], [], "使用 Java 开发")
        assert kept == []
        assert dropped == ["Java"]

    def test_one_reported_signal_maps_to_one_canonical(self):
        """报一次不能映射到两个规范信号 —— 命中数会虚高。"""
        kept, _dropped = map_signals(
            ["Java"], ["Java开发", "Java语言"], "使用 Java 开发")
        assert len(kept) == 1


class TestValidateCitations:
    """第 1、2 关。"""

    def test_unknown_code_is_dropped(self):
        m = _model([("E99", True, ["Java"], "编的")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []
        assert rejected[0]["ev_code"] == "E99"

    def test_known_code_is_accepted(self):
        m = _model([("E01", True, ["Java", "Spring"], "做过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["Java", "Spring"]
        assert rejected == []

    def test_counts_false_is_rejected(self):
        m = _model([("E01", False, [], "技能栏列过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []
        assert rejected[0]["ev_code"] == "E01"
        assert "技能栏列过" in rejected[0]["why"]

    def test_hallucinated_signal_is_dropped_but_evidence_kept(self):
        """信号编造 → 丢掉那个信号，**证据本身保留**。

        证据可能是真的，只是模型眼花了。
        """
        m = _model([("E01", True, ["Java", "Rust"], "做过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["Java"]
        assert dropped[0]["signal"] == "Rust"

    def test_signal_not_in_requirement_list_is_dropped(self):
        m = _model([("E01", True, ["Redis"], "做过")])
        accepted, _rejected, dropped = validate_citations(m, [_cand()], _req())
        assert accepted[0].hit_signals == []
        assert dropped[0]["signal"] == "Redis"

    def test_evidence_omitted_by_model_is_not_accepted(self):
        """模型没提到的证据，不算数 —— 不能默认接受。"""
        m = _model([])
        accepted, _rejected, _dropped = validate_citations(m, [_cand()], _req())
        assert accepted == []


class TestReconcile:
    """对账 —— 不一致时采信锚定表。"""

    def test_agreement(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 5), "满足", 5)
        assert d["agreed"] is True
        assert d["note"] == ""

    def test_disagreement_records_difference(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 4), "满足", 5)
        assert d["agreed"] is False
        assert d["canonical_score"] == 5
        assert "锚定表" in d["note"]

    def test_state_score_mismatch_flagged_invalid(self):
        """满足却给了 2 分 → 记为无效，不抛。"""
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 2), "满足", 5)
        assert d["model_score_valid"] is False
        assert d["agreed"] is False

    def test_score_out_of_range_flagged_invalid(self):
        d = reconcile(_model([("E01", True, ["Java"], "")], "满足", 7), "满足", 5)
        assert d["model_score_valid"] is False


class TestTwoPathsAgree:
    """两条路径的命中数必须可比 —— 口径只有一份。

    抽取阶段模型会把简历里出现过的技术整理进 `tech`
    （原文「用 Java 与 Spring Cloud 开发订单系统」，
    `tech` 可能是「Java, Spring Cloud, MySQL」）。
    模型路径若只拿 `raw_quote` 验证，「MySQL」在纯计算路径算命中、
    在模型路径算没命中 —— 命中数系统性偏少，分数系统性偏低。
    """

    @staticmethod
    def _ev_with_tech():
        return EvidenceBlock(
            ev_code="E01", raw_quote="使用 Java 与 Spring Cloud 开发订单系统",
            source="工作经历", role="主导", action="", tech="Java, Spring Cloud, MySQL",
            time_range={"start_year": 2024, "end_year": 2025, "recent_3y": True,
                        "stale_3_to_5y": False, "all_before_5y": False},
            span={"start": 0, "end": 10}, confidence="high", verified=1,
        )

    def test_tech_only_signal_hits_in_both_paths(self):
        ev = self._ev_with_tech()
        req = _req()

        # 前提：这个信号只在 tech 里，原文里没有 —— 否则这条断言是空的
        assert "MySQL" not in ev.raw_quote
        assert "MySQL" in ev.tech

        # 纯计算路径
        matched = match_evidence(req, [ev])
        assert len(matched) == 1
        pure_hits = matched[0].hit_signals
        assert "MySQL" in pure_hits

        # 模型路径：拿同一条证据、同一份信号去映射
        kept, dropped = map_signals(
            list(pure_hits), effective_signals(req), evidence_haystack(ev))
        assert kept == pure_hits
        assert dropped == []

    def test_model_path_validates_against_the_whole_haystack(self):
        """模型报的技术信号，只要在 tech 里就该被认。"""
        ev = self._ev_with_tech()
        kept, dropped = map_signals(
            ["MySQL"], effective_signals(_req()), evidence_haystack(ev))
        assert kept == ["MySQL"]
        assert dropped == []

    def test_quote_only_validation_would_have_dropped_it(self):
        """守卫：只拿原文验证就会丢掉 MySQL —— 这正是要防的偏差。"""
        ev = self._ev_with_tech()
        kept, dropped = map_signals(["MySQL"], effective_signals(_req()), ev.raw_quote)
        assert kept == []
        assert dropped == ["MySQL"]


class TestPromptShowsActionAndTech:
    """提示词必须把动作与技术给模型看 —— 不能考它没看过的东西。"""

    def test_candidate_line_shows_action_and_tech(self):
        ev = EvidenceBlock(
            ev_code="E01", raw_quote="使用 Java 开发订单系统",
            role="主导", action="设计并实现下单链路", tech="Java, Spring Cloud",
        )
        matched = MatchedEvidence(
            evidence=ev, hit_signals=[], signal_count=0,
            is_recent=True, is_stale=False,
        )
        prompt = build_judge_prompt(_req(), [matched])
        assert "动作 设计并实现下单链路" in prompt
        assert "技术 Java, Spring Cloud" in prompt

    def test_empty_action_and_tech_are_omitted(self):
        """空的字段不出现在提示词里 —— 模型看到的栏位不能是空的。"""
        prompt = build_judge_prompt(_req(), [_cand()])
        assert "动作 " not in prompt
        assert "技术 " not in prompt


# ---------------------------------------------------------------- 评审修复轮


class TestPromptVersion:
    """**提示词正文改了，版本号必须一起 bump。**

    版本号是落库追溯用的 —— 不 bump 就查不出哪批快照用的是哪版提示词。
    v2 → v3：信号规则从「原文能对上」改为「原文／动作／技术能对上」。
    v3 → v4：`reasoning` 只写证据与推断，不再要求模型写结论
    （结论由系统给出，模型再写一遍就会与锚定表打架）。
    v4 → v5：三条新约束 —— ① `hit_signals` 要列全，但同一能力的多种写法
    只列最贴切的一种；② 证据只差一点也算命中（在 `why` 里说清差在哪）；
    ③ `counts` 全 false 时 `verdict` 不得是「满足」。

    **以后每次改提示词正文，都要同时 bump 这里的期望值。**
    """

    EXPECTED_VERSION = "v5"

    def test_version_is_bumped(self):
        assert JUDGING_PROMPT_VERSION == self.EXPECTED_VERSION


class TestPromptMatchesValidationObject:
    """提示词说的匹配对象，必须与校验时用的对象是同一份。

    校验对象早已改成 `evidence_haystack`（原文 + 动作 + 技术），
    提示词却还写着「这条证据原文能对上」——
    照着提示词走的合规模型会**漏报只在技术里出现的信号**
    （原文写「搭建数据链路」、技术是 `MySQL`，信号是 `MySQL`），
    模型路径就系统性地比纯计算路径更严。
    """

    def test_system_prompt_names_action_and_tech(self):
        assert "原文／动作／技术" in JUDGING_SYSTEM

    def test_system_prompt_does_not_say_quote_only(self):
        """旧的措辞「这条证据原文能对上」必须已经改掉。"""
        assert "这条证据原文能对上" not in JUDGING_SYSTEM

    def test_system_prompt_example_covers_tech_field(self):
        """例子要体现「技术里也能对上」—— 不然模型只会照着原文找。"""
        assert "技术" in JUDGING_SYSTEM
        assert "MySQL" in JUDGING_SYSTEM


class TestValidateCitationsUsesWholeEvidence:
    """**`validate_citations` 必须拿整条证据去验证，不只是 `raw_quote`。**

    这条接线此前**没有任何测试保护**：所有夹具的 `action`/`tech` 都是空串，
    把验证对象改回 `raw_quote` 也全绿 —— 口径的地基处于无保护状态。

    下面这条用例走**全程**（`validate_citations`），证据的 `tech="MySQL"`、
    原文里没有 `MySQL`，模型报 `hit_signals=["MySQL"]` —— 必须被认。
    """

    def test_signal_only_in_tech_is_accepted(self):
        cand = _cand(quote="搭建数据链路，服务日活千万级", tech="MySQL")
        assert "MySQL" not in cand.evidence.raw_quote

        m = _model([("E01", True, ["MySQL"], "技术栈里有 MySQL")])
        accepted, rejected, dropped = validate_citations(m, [cand], _req())

        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["MySQL"]
        assert rejected == []
        assert dropped == []

    def test_quote_only_validation_would_have_dropped_it(self):
        """守卫：只拿 `raw_quote` 验证就会丢掉 MySQL —— 这正是要防的偏差。"""
        cand = _cand(quote="搭建数据链路，服务日活千万级", tech="MySQL")
        kept, dropped = map_signals(
            ["MySQL"], effective_signals(_req()), cand.evidence.raw_quote)
        assert kept == []
        assert dropped == ["MySQL"]


class TestKeptIsDeduplicated:
    """`kept` 去重 —— 一个规范信号只占一个命中位。

    模型报两个词、它们都映射到同一个规范信号时，`kept` 只有一项。
    否则命中数会虚高：一个证据报两个词就顶两条证据的分量。
    """

    def test_two_words_mapping_to_one_canonical_signal(self):
        """模型报「Java」与「Java语言」，要求信号是「Java语言」。

        两个词映射到同一个规范信号 → `kept` 只有一项。
        """
        kept, dropped = map_signals(
            ["Java", "Java语言"], ["Java语言"], "使用 Java 语言开发订单系统")
        assert kept == ["Java语言"]
        assert dropped == []

    def test_duplicate_reported_word_keeps_one(self):
        """同一个词报两次也只算一项。"""
        kept, _dropped = map_signals(
            ["Java", "Java"], ["Java"], "使用 Java 开发订单系统")
        assert kept == ["Java"]


class TestDroppedReasonIsDistinguishable:
    """丢信号的原因要分得清：**模型编的** vs **模型眼花了**。

    用户看到这两件事是不同的：
    「模型报了一个不在信号全集里的词」= 模型在编；
    「信号在全集里，但这条证据对不上」= 信号是真的，只是模型看漏了。
    """

    def test_invented_signal_is_reported_as_invented(self):
        """报的词在信号全集里根本没有 → 「模型编的」。"""
        m = _model([("E01", True, ["Rust"], "用过 Rust")])
        _accepted, _rejected, dropped = validate_citations(m, [_cand()], _req())
        assert dropped[0]["signal"] == "Rust"
        assert dropped[0]["reason"] == DROP_REASON_NOT_IN_UNIVERSE

    def test_missed_signal_is_reported_as_missed(self):
        """信号在全集里，但这条证据对不上 → 「模型眼花了」。"""
        # 「MySQL」在要求的信号列表里，但这条证据里没有它
        m = _model([("E01", True, ["MySQL"], "用过 MySQL")])
        _accepted, _rejected, dropped = validate_citations(m, [_cand()], _req())
        assert dropped[0]["signal"] == "MySQL"
        assert dropped[0]["reason"] == DROP_REASON_NOT_IN_EVIDENCE

    def test_the_two_reasons_are_different_strings(self):
        assert DROP_REASON_NOT_IN_UNIVERSE != DROP_REASON_NOT_IN_EVIDENCE

    def test_dropping_a_signal_keeps_the_evidence_and_the_reasoning(self):
        """丢信号**不丢证据**，也不丢模型的整段推理（Task 4 定的口径）。"""
        m = _model([("E01", True, ["Java", "Rust"], "做过")])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["Java"]
        assert rejected == []
        assert len(dropped) == 1
        assert m.reasoning == "x"


class TestDuplicateEvidenceReference:
    """模型把同一条证据报两次 → **只产出一条** `AcceptedEvidence`。

    重复的那条记进「被否决」，原因写明「模型重复引用了这条证据」。
    不去重的话，两条 `AcceptedEvidence` 会把同一条证据算两遍。
    """

    def test_duplicate_ev_code_yields_one_accepted(self):
        m = _model([("E01", True, ["Java"], "做过"), ("E01", True, ["Java"], "又做过")])
        accepted, rejected, _dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert accepted[0].hit_signals == ["Java"]
        assert len(rejected) == 1
        assert rejected[0]["ev_code"] == "E01"
        assert rejected[0]["reason"] == "模型重复引用了这条证据"

    def test_duplicate_rejected_entry_keeps_its_hit_signals(self):
        """重复那条报的信号要留痕 —— 否则它在检索轨迹里彻底消失。

        重复那条既没进 `accepted` 也没进 `dropped`：它带的 `hit_signals`
        原本无处可落。对账时若模型反复报同一条证据带上不同信号，
        没有这个字段就看不出「模型到底认了什么」。
        """
        m = _model([
            ("E01", True, ["Java"], "做过"),
            ("E01", True, ["Java", "Spring"], "又做过，这次还提了 Spring"),
        ])
        accepted, rejected, dropped = validate_citations(m, [_cand()], _req())
        assert len(accepted) == 1
        assert rejected[0]["reason"] == "模型重复引用了这条证据"
        # 重复那条报的信号原样留着
        assert rejected[0]["hit_signals"] == ["Java", "Spring"]
        # 它**没有**混进 accepted 的命中集（去重不变）
        assert accepted[0].hit_signals == ["Java"]
        # 它也不是「被丢掉的信号」（那是另一种原因）
        assert dropped == []

    def test_duplicate_does_not_inflate_the_signal_count(self):
        """重复引用不能让命中数虚高。"""
        from app.services.anchors import compute_anchors

        m = _model([("E01", True, ["Java"], "做过"), ("E01", True, ["Java"], "又做过")])
        accepted, _rejected, _dropped = validate_citations(m, [_cand()], _req())
        facts = compute_anchors(_req(), accepted, "主导")
        assert facts.hit_signal_count == 1


class TestCrossPathConsistency:
    """同一份要求 + 同一份证据，两条路径的口径必须一致。

    评审复现用例：`capability="Go"` + 原文「使用 Golang 重构网关」。
    改前纯计算路径走「能力名裸子串兜底」→ 命中 `Go`；
    模型路径走 `signal_matches` → `Go` 不是 `Golang` 里的独立词项 → 不命中。
    **模型路径比纯计算路径更严** —— 这正是要消除的分叉。

    删掉兜底后，两条路径都必须是空。
    """

    @staticmethod
    def _go_req():
        return StructuredRequirement(
            req_code="R01", text="使用 Go 重构网关", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=[], capability="Go", rubric={},
        )

    def test_both_paths_are_empty_for_go_in_golang(self):
        req = self._go_req()
        cand = _cand(quote="使用 Golang 重构网关")

        # 纯计算路径
        matched = match_evidence(req, [cand.evidence])
        assert matched == []
        for m in matched:
            assert m.hit_signals == []

        # 模型路径：模型报了「Go」，但「Golang」里没有独立的「Go」词项
        m = _model([("E01", True, ["Go"], "用 Golang 重构了网关")])
        accepted, _rejected, dropped = validate_citations(m, [cand], req)
        kept = [s for a in accepted for s in a.hit_signals]
        assert kept == []
        assert dropped[0]["signal"] == "Go"

        # ------------------------------------------------------------------
        # 第二轮补：上面的断言必须**不落在空集上**。
        #
        # `for m in matched:` 在 `matched == []` 时一次都不执行 ——
        # 全绿时对回归没有咬合力。下面三段把同一组不变量钉在
        # **非空**的命中集上，并补上另一条兜底（要求原文整串）的用例，
        # 让这条用例对**两条**兜底都敏感。
        # ------------------------------------------------------------------

        # (1) 另一条兜底：要求原文整串出现在证据里。
        #     改前靠它捞出一次命中（且那个信号不在信号全集里），
        #     删掉后两条路径都必须是空。
        text_req = StructuredRequirement(
            req_code="R02", text="熟悉Java开发", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["Redis"], capability=None, rubric={},
        )
        text_cand = _cand(quote="熟悉Java开发经验，负责订单系统")
        assert match_evidence(text_req, [text_cand.evidence]) == []
        text_model = _model([("E01", True, ["熟悉Java开发"], "做过后端")])
        t_accepted, _t_rejected, t_dropped = validate_citations(
            text_model, [text_cand], text_req)
        assert [s for a in t_accepted for s in a.hit_signals] == []
        assert t_dropped and t_dropped[0]["signal"] == "熟悉Java开发"

        # (2) 正例：命中集**非空**时，子集不变量同样成立（纯计算路径）。
        pos_req = StructuredRequirement(
            req_code="R03", text="熟悉 Java 开发", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["Java", "Spring", "MySQL"], capability=None, rubric={},
        )
        pos_cand = _cand(quote="使用 Java 开发订单系统")
        pos_matched = match_evidence(pos_req, [pos_cand.evidence])
        assert pos_matched, "正例：命中集不该是空的"
        universe = set(effective_signals(pos_req))
        assert universe == {"Java", "Spring", "MySQL"}
        for mm in pos_matched:
            assert mm.hit_signals, "正例：每条证据都该命中至少一项"
            for sig in mm.hit_signals:
                assert sig in universe, f"命中集越界：{sig!r} ∉ {universe}"

        # (3) 正例：模型路径的命中集同样是非空且落在全集内。
        pos_model = _model([
            ("E01", True, list(pos_matched[0].hit_signals), "用 Java 做过"),
        ])
        p_accepted, _p_rejected, _p_dropped = validate_citations(
            pos_model, [pos_cand], pos_req)
        p_kept = [s for a in p_accepted for s in a.hit_signals]
        assert p_kept, "正例：模型路径的命中集不该是空的"
        for sig in p_kept:
            assert sig in universe, f"命中集越界：{sig!r} ∉ {universe}"

    def test_both_paths_agree_when_the_word_is_really_there(self):
        """反向：词真的在证据里时，两条路径都必须非空且一致。"""
        req = self._go_req()
        cand = _cand(quote="使用 Go 语言重构网关")

        matched = match_evidence(req, [cand.evidence])
        assert len(matched) == 1
        pure_hits = matched[0].hit_signals
        assert pure_hits

        m = _model([("E01", True, list(pure_hits), "用 Go 重构了网关")])
        accepted, _rejected, _dropped = validate_citations(m, [cand], req)
        kept = [s for a in accepted for s in a.hit_signals]
        assert kept == pure_hits


# ---------------------------------------------------------------- 模型路径判定


class _StubLLM:
    """按脚本返回固定输出，或者直接抛异常。"""

    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = 0
        self.meter = CallMeter(budget=60, warn_at=45)

    def chat_json(self, system, user, schema_hint="", temperature=0.0, timeout=None):
        self.calls += 1
        self.meter.record(None)
        if self.error:
            raise self.error
        return self.payload


class TestJudgeRequirementWithModel:
    """模型路径的判定结果 —— 分数仍由锚定表说了算。

    **注意**：锚定表给 5 分需要「主导 + 命中≥2 + 近3年 + **有量化或规模达标**」。
    所以这里候选证据带 `result_quant` —— 没有量化的话锚定表只给 4 分。
    """

    def _cands(self):
        return CandidateSet(strict=[_cand(quant="P99 从 800ms 降到 120ms")],
                            similar=[])

    def _evs(self):
        return [_cand(quant="P99 从 800ms 降到 120ms").evidence]

    def test_anchor_table_decides_score(self):
        """模型说 4 分，锚定表算 5 分 → 采信 5。

        锚定表是 PRD 的规范，模型的分数只是对照。
        """
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "简历里主导过 Java 与 Spring Cloud 开发订单系统",
            "verdict": "满足", "score": 4,
        }
        out = judge_requirement_with_model(
            _req(), self._cands(), self._evs(), _StubLLM(payload))
        assert out.state == "满足"
        assert out.score == 5

    def test_state_also_comes_from_the_anchor_table(self):
        """**状态**同样由锚定表说了算 —— 不是模型。

        模型说「简历未证明」，但它自己认下的那条证据命中 2 项信号、
        角色主导、近 3 年、有量化 —— 锚定表算「满足 5 分」。
        采信锚定表：状态与分数都从模型手里拿回来。
        """
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "模型自己说没证明",
            "verdict": "简历未证明", "score": None,
        }
        out = judge_requirement_with_model(
            _req(), self._cands(), self._evs(), _StubLLM(payload))
        assert out.state == "满足"
        assert out.score == 5
        trace = out.search_trace or {}
        assert trace["model_verdict"] == "简历未证明"
        assert trace["canonical_state"] == "满足"
        assert trace["agreed"] is False

    def test_reason_contains_model_reasoning(self):
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "简历里主导过 Java 与 Spring Cloud 开发订单系统",
            "verdict": "满足", "score": 5,
        }
        out = judge_requirement_with_model(
            _req(), self._cands(), self._evs(), _StubLLM(payload))
        assert "主导过" in out.reason
        assert "证据" in out.reason

    def test_all_rejected_is_unproven(self):
        """**Task 12-A 改了这条行为** —— 这里守的是新口径。

        旧口径：模型全否 → 写死「简历未证明 / None」。
        新口径：候选集**非空**时，模型全否 ≠ 检索为空 ——
        PRD §三态判定的「简历未证明」是「完成等价检索后**仍无任何对应证据**」。
        检索找到了 1 条候选证据，那就是「找到了，都没算数」，
        交给锚定表按「命中 0 项」算 → 部分满足 / 2 分。

        真正的「简历未证明」是**候选集为空** —— 见
        `TestUnprovenWhenRetrievalIsEmpty`。
        """
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": False,
                 "hit_signals": [], "why": "技能栏列过，没看到实际做过"},
            ],
            "reasoning": "没有能证明本条的经历",
            "verdict": "简历未证明", "score": None,
        }
        out = judge_requirement_with_model(
            _req(), self._cands(), self._evs(), _StubLLM(payload))
        # ⚠️ **口径 ③ 之后：档位按候选集算** ✓ ✓ ——
        # 模型全否**不再**把命中数压成 0 ⇒ 命中 2 项 ⇒ 满足/4 ✓ ✓
        # （模型的意见只留痕，不改分数 ✓ ✓）。
        assert out.state == "满足"
        assert out.score in (3, 4, 5)
        # **文案不许说「只命中 0 项信号」** —— 那是「系统没找到」的说法，
        # 而事实是「找到了，都没算数」。
        assert "只命中 0 项信号" not in out.reason

    def test_llm_error_propagates(self):
        """模型调用失败 → 抛出去，由调用方兜底。

        这里静默降级的话，「模型判错了」和「模型没调成」
        在报告里长得一模一样。
        """
        llm = _StubLLM(error=RuntimeError("超时"))
        with pytest.raises(RuntimeError):
            judge_requirement_with_model(_req(), self._cands(), self._evs(), llm)

    def test_bad_json_propagates(self):
        llm = _StubLLM(payload={"garbage": True})
        with pytest.raises(ValueError):
            judge_requirement_with_model(_req(), self._cands(), self._evs(), llm)

    def test_cited_ev_is_the_candidate_set(self):
        """⚠️ **口径 ③ 之后：引用跟分数走** ✓ ✓ ——
        分数吃的是**候选集**，引用也得是**候选集**
        —— 否则报告里「命中了 E02」与分数的依据对不上 ✓ ✗。
        （模型采纳了哪几条 ⇒ 记在轨迹里 ✓ ✓，不进引用 ✓ ✓。）
        """
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True, "hit_signals": ["Java"], "why": ""},
                {"ev_code": "E02", "counts": False, "hit_signals": [], "why": ""},
            ],
            "reasoning": "x", "verdict": "满足", "score": 4,
        }
        cands = CandidateSet(strict=[_cand("E01"), _cand("E02")], similar=[])
        evs = [c.evidence for c in cands.strict]
        out = judge_requirement_with_model(_req(), cands, evs, _StubLLM(payload))
        assert out.cited_ev == ["E01", "E02"]
        # **模型采纳的与被否的，轨迹里分得清** ✓ ✓
        trace = out.search_trace or {}
        assert trace["accepted"] == ["E01"]

    def test_search_trace_records_model_decision(self):
        """模型否决了什么、差异是什么，都要能在轨迹里看到。

        **模型要报满两项信号**（`Java` + `Spring`）——
        锚定表给 5 分要「命中 ≥2」，只报一项就落到 2 分了，
        那时这个用例就测不到「模型说 3 分、锚定表说 5 分」这档差异。
        """
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": ""},
                {"ev_code": "E02", "counts": False, "hit_signals": [],
                 "why": "技能栏列过"},
            ],
            "reasoning": "x", "verdict": "满足", "score": 3,
        }
        cands = CandidateSet(
            strict=[_cand("E01", quant="P99 从 800ms 降到 120ms"), _cand("E02")],
            similar=[])
        evs = [c.evidence for c in cands.strict]
        out = judge_requirement_with_model(_req(), cands, evs, _StubLLM(payload))
        trace = out.search_trace or {}
        assert trace["model_verdict"] == "满足"
        assert trace["model_score"] == 3
        assert trace["canonical_score"] == 5
        assert trace["agreed"] is False
        # 模型否决了哪条、采信了哪条，都要看得见
        assert trace["accepted"] == ["E01"]
        assert [r["ev_code"] for r in trace["rejected"]] == ["E02"]

    def test_gate_judged_from_all_evidences(self):
        """门槛要扫**全部**证据，不是候选集。

        「自考本科（非全日制）」那段话本身就是「不通过」的证据，
        而它压根没进候选集 —— 只扫候选集会让门槛判成「未提及」，
        用户就会以为这条硬性条件没问题。
        """
        req = _req()
        req.is_gate = True
        req.gate_rule = {
            "required_signals": ["本科及以上学历"],
            "negative_signals": ["自考本科"],
            "min_scale": None,
            "bypassable": True,
        }
        conflict = EvidenceBlock(
            ev_code="E09",
            raw_quote="自考本科（非全日制），计算机科学与技术专业",
            source="教育经历",
            # 夹具从显式 end_year 推导（Task A 语义）：2020 < now-5=2021
            # ⇒ all_before_5y=True、stale_3_to_5y=False（原夹具旗值与年份矛盾，
            #   本用例只断门槛，旗值不影响断言 —— 但夹具不许说谎）。
            time_range={"start_year": 2016, "end_year": 2020,
                        "recent_3y": False, "stale_3_to_5y": False,
                        "all_before_5y": True},
            role="主导", action="自考本科", tech="",
            scale=None, result_quant=None,
            span={"start": 0, "end": 10}, confidence="high", verified=1,
        )
        payload = {
            "evidence": [], "reasoning": "没有正面证据",
            "verdict": "简历未证明", "score": None,
        }
        out = judge_requirement_with_model(
            req, CandidateSet(), [conflict], _StubLLM(payload))
        assert out.gate_state == "不通过"
        assert "自考本科" in (out.gate_reason or "")


# ---------------------------------------------------------------- 评审修复轮


class TestUnprovenMissingIsIdenticalAcrossPaths:
    """I1 —— **「简历未证明」的 `missing` 两条路径必须逐字相等。**

    评审实测：模型路径 `accepted` 为空 → 状态「简历未证明」→
    `build_missing` 落到兜底分支 `return ""`；
    纯计算路径走 `_unproven_outcome`，写的是「简历中未找到相关描述」。

    后果：同一个逻辑结果（未证明），**模型调通了报告里没有「缺失」行，
    模型没调成就有**。这正是「模型判错了」与「模型没调成」必须长得不一样
    这件事的反面。

    **修的是 `build_missing` 那一侧**，不是 `_unproven_outcome` ——
    纯计算路径的文案是 PRD 定的，一个字都不许动。
    """

    @staticmethod
    def _pure():
        from app.services.judging import judge_requirement

        # 证据里没有任何要求信号 → 纯计算路径判「简历未证明」
        ev = _cand(quote="负责跨部门协调与团队管理").evidence
        out = judge_requirement(_req(), [ev])
        assert out.state == "简历未证明"
        return out

    def test_pure_path_missing_is_the_prd_wording(self):
        """前提：纯计算路径的文案确实是这一句。"""
        assert self._pure().missing == "简历中未找到相关描述"

    def test_model_path_missing_equals_pure_path_missing(self):
        """模型路径未证明 → `missing` 与纯计算路径**逐字相等**。

        **Task 12-A 之后，模型路径的「未证明」只有一个入口：检索为空。**
        候选集非空而模型全否 → 交给锚定表按「命中 0 项」算（部分满足 / 2 分），
        不再是「简历未证明」—— 那是 PRD 的字面口径：
        「简历未证明 = 完成等价检索后仍无任何对应证据」。

        所以这里用**空候选集**：模型引用了一条候选集之外的证据
        （会被引用校验挡掉），检索范围内一条都没找到 → 真的「未证明」。
        """
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": False,
                 "hit_signals": [], "why": "只写了职责，没看到技术动作"},
            ],
            "reasoning": "没有能证明本条的经历",
            "verdict": "简历未证明", "score": None,
        }
        out = judge_requirement_with_model(
            _req(), CandidateSet(strict=[], similar=[]),
            [], _StubLLM(payload))

        assert out.state == "简历未证明"
        pure = self._pure()
        assert out.missing == pure.missing == "简历中未找到相关描述"

    def test_pure_path_reason_is_untouched(self):
        """纯计算路径的 `reason` 一个字都不许动。"""
        pure = self._pure()
        assert pure.reason == "简历中未找到相关描述，可展开查看检索范围"


class TestReasoningPromptDoesNotAskForConclusions:
    """I2-a —— **提示词不许让模型在 `reasoning` 里写结论。**

    旧提示词要求模型说「所以这条要求满足到什么程度」，
    而模型那段原文被拼在系统摘要**前面**且不加标签。
    于是模型说「简历未证明」而锚定表判「满足 5 分」时，
    用户在同一段里读到两句打架的话。

    结论由系统给出，模型只负责给证据与推断。
    """

    @staticmethod
    def _prompt():
        return build_judge_prompt(_req(), [])

    def test_prompt_forbids_writing_the_conclusion(self):
        """提示词必须明确说「不要写结论」。"""
        assert "不要写结论" in self._prompt()

    def test_prompt_no_longer_asks_for_the_degree(self):
        """旧措辞「满足到什么程度」必须已经改掉。"""
        assert "满足到什么程度" not in self._prompt()

    def test_prompt_still_asks_for_evidence_and_inference(self):
        """证据与推断还是要的 —— 只去掉结论那一段。"""
        prompt = self._prompt()
        assert "证据" in prompt
        assert "推断" in prompt


class TestModelReasoningIsGuarded:
    """I2-b —— **模型的自由文本不能直接进用户可见的报告。**

    PRD §文案规范禁止「你不具备 / 缺失该能力 / 能力不足 / 未达到要求 / 不可投」。
    禁词清单原来只在 `tests/test_judging.py::TestCopy::BANNED` 里守着
    **纯计算路径**，而模型路径把外部模型的文字直接放进报告，
    **没有任何禁词保护**。

    模块 docstring 自己写着「模型偶尔胡说 → 系统不能跟着胡说」。
    """

    @staticmethod
    def _ok_payload(reasoning):
        return {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": reasoning,
            "verdict": "满足", "score": 5,
        }

    @staticmethod
    def _run(payload):
        cand = _cand(quant="P99 从 800ms 降到 120ms")
        return judge_requirement_with_model(
            _req(), CandidateSet(strict=[cand], similar=[]),
            [cand.evidence], _StubLLM(payload))

    def test_banned_phrase_never_reaches_the_report(self):
        """模型说了禁词 → 报告里不出现这个词。"""
        from app.services.judging import BANNED_PHRASES

        for word in BANNED_PHRASES:
            out = self._run(self._ok_payload(f"你{word}这个要求"))
            assert word not in out.reason, word

    def test_every_prd_banned_word_is_blocked(self):
        """PRD §文案规范点名的每一个词，守卫都要拦得住。

        **这里的词是 PRD 规范的镜像，不是守卫生效的那份清单。**
        守卫生效用的是生产代码那一份（`judging.BANNED_PHRASES`），
        本条断言盯的是「PRD 点名的词一个都不能漏」——
        生产那份若漏了一个词，这里就红。
        """
        from app.services.judging import sanitize_model_reasoning

        prd_banned = [
            "你不具备", "缺失该能力", "能力不足", "未达到要求", "不可投",
        ]
        for word in prd_banned:
            text, blocked = sanitize_model_reasoning(f"你{word}这个要求")
            assert text == "", word
            assert word in blocked, word

    def test_withheld_reasoning_is_recorded_in_the_trace(self):
        """被拦下的原文要记进检索轨迹 —— 否则就查不到了。"""
        out = self._run(self._ok_payload("你不具备 Java 开发能力"))
        trace = out.search_trace or {}
        assert trace["model_reasoning_withheld"] is True
        assert "你不具备" in trace["model_reasoning_blocked_terms"]
        assert "你不具备" in trace["model_reasoning_raw"]

    def test_withheld_reasoning_keeps_the_system_summary(self):
        """拦下之后报告里只剩系统摘要 —— 那份永远符合 PRD 文案规范。"""
        out = self._run(self._ok_payload("你不具备 Java 开发能力"))
        assert "证据" in out.reason          # 系统摘要还在
        assert "你不具备" not in out.reason   # 模型那段没了
        assert "模型推理：" not in out.reason  # 标签也不该出现

    def test_clean_reasoning_shows_up_as_usual(self):
        """不含禁词时，模型的推理照常出现在报告里。"""
        out = self._run(self._ok_payload("简历里主导过 Java 与 Spring Cloud 开发订单系统"))
        assert "主导过 Java" in out.reason
        assert "模型推理：" in out.reason
        trace = out.search_trace or {}
        # 守卫的键一直在，值是 False —— 下游读 `trace["model_reasoning_withheld"]`
        # 不必先判断键在不在。
        assert trace["model_reasoning_withheld"] is False
        assert trace["model_reasoning_blocked_terms"] == []
        assert "model_reasoning_raw" not in trace


class TestModelReasoningHasALabel:
    """I2-c —— **模型那段要加标签「模型推理：」。**

    没有标签时用户分不清哪句是模型说的、哪句是系统判的。
    **纯计算路径不传 `model_reasoning`，那一路的 `reason` 一字不变。**
    """

    @staticmethod
    def _run():
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "简历里主导过 Java 与 Spring Cloud 开发订单系统",
            "verdict": "满足", "score": 5,
        }
        cand = _cand(quant="P99 从 800ms 降到 120ms")
        return judge_requirement_with_model(
            _req(), CandidateSet(strict=[cand], similar=[]),
            [cand.evidence], _StubLLM(payload))

    def test_model_segment_carries_the_label(self):
        out = self._run()
        assert out.reason.startswith("模型推理：")
        assert "模型推理：简历里主导过 Java 与 Spring Cloud 开发订单系统" in out.reason

    def test_system_summary_is_unchanged(self):
        """系统摘要不加标签、不改一个字。"""
        out = self._run()
        assert out.reason.endswith("有明确证据支持：主导且有量化成果，命中 2 项信号")

    def test_pure_path_reason_has_no_label(self):
        """纯计算路径的 `reason` 一字不变（没有「模型推理：」）。"""
        from app.services.judging import judge_requirement

        ev = _cand(quote="使用 Java 与 Spring Cloud 开发订单系统").evidence
        out = judge_requirement(_req(), [ev])
        assert "模型推理" not in out.reason
        assert out.reason.startswith("有明确证据支持：")


class TestPureHitCountIsRecorded:
    """I3 —— **轨迹里要能比「模型命中数」与「纯计算命中数」。**

    模型路径的命中数吃的是**匹配器**在模型采纳的证据上算出来的信号
    （修法 ① 之后：模型只判「证据算不算数」，不判「够不够」）。
    轨迹里若没有纯计算的命中数，**「为什么两条路径差一档」在轨迹里解释不了**。

    口径用**并集** —— 与 `compute_anchors` 的 `hit_signal_count` 一致。
    """

    def test_model_and_pure_hit_counts_are_both_in_the_trace(self):
        """模型报 1 项、匹配器能命中 2 项 → 轨迹里两个数都在。"""
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java"], "why": "用过 Java"},
            ],
            "reasoning": "只有 Java 算数",
            "verdict": "部分满足", "score": 2,
        }
        cand = _cand(quote="使用 Java 与 Spring Cloud 开发订单系统")
        out = judge_requirement_with_model(
            _req(), CandidateSet(strict=[cand], similar=[]),
            [cand.evidence], _StubLLM(payload))

        trace = out.search_trace or {}
        # 前提：模型确实只报了一项，匹配器确实能命中两项
        assert trace["model_hit_signal_count"] == 1
        assert trace["pure_hit_count"] == 2
        # ⚠️ **落档吃的是匹配器算的那个数** ✓ ✓（修法 ①）
        assert trace["hit_signal_count"] == 2
        assert out.hit_signal_count == 2
        # **模型少报的那一项要在轨迹里看得见** ✓ ✓ ——
        # 「模型说 1 项、规则说 2 项」是排查的第一手材料。
        assert trace["counted_hit_signals"] == ["Java", "Spring"]


class TestAcceptedDetailIsRecorded:
    """M1 —— **轨迹要记「被采纳证据命中了哪几项信号」。**

    `trace["accepted"]` 只有 `ev_code` 列表 ——
    被采纳证据的 `hit_signals` 与模型的 `why` 全丢了，
    而**被否决**的证据反倒保留了 `why` + `reason`。
    命中数直接决定档位，用户却看不到是哪几项信号撑起来的。

    `accepted` 那个键的形状不动（Task 8/9 可能按它读），细节另开一个键。
    """

    @staticmethod
    def _run():
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过下单链路"},
                {"ev_code": "E02", "counts": False,
                 "hit_signals": [], "why": "技能栏列过"},
            ],
            "reasoning": "只有 E01 算数",
            "verdict": "满足", "score": 5,
        }
        cands = CandidateSet(
            strict=[_cand("E01", quant="P99 从 800ms 降到 120ms"), _cand("E02")],
            similar=[])
        evs = [c.evidence for c in cands.strict]
        return judge_requirement_with_model(_req(), cands, evs, _StubLLM(payload))

    def test_accepted_key_shape_is_unchanged(self):
        """`accepted` 仍是 `ev_code` 列表 —— 形状不能动。"""
        trace = self._run().search_trace or {}
        assert trace["accepted"] == ["E01"]

    def test_accepted_detail_records_signals_and_why(self):
        trace = self._run().search_trace or {}
        detail = trace["accepted_detail"]
        assert len(detail) == 1
        assert detail[0]["ev_code"] == "E01"
        assert detail[0]["hit_signals"] == ["Java", "Spring"]
        assert detail[0]["why"] == "主导过下单链路"

    def test_accepted_detail_covers_every_accepted_evidence(self):
        """两条都被采纳 → 两条都要有明细。"""
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java"], "why": "做过 Java"},
                {"ev_code": "E02", "counts": True,
                 "hit_signals": ["Spring"], "why": "做过 Spring"},
            ],
            "reasoning": "两条都算数",
            "verdict": "满足", "score": 5,
        }
        cands = CandidateSet(
            strict=[_cand("E01", quant="P99 从 800ms 降到 120ms"),
                    _cand("E02", quote="使用 Spring Cloud 做网关")],
            similar=[])
        evs = [c.evidence for c in cands.strict]
        out = judge_requirement_with_model(_req(), cands, evs, _StubLLM(payload))
        detail = (out.search_trace or {})["accepted_detail"]
        assert [d["ev_code"] for d in detail] == ["E01", "E02"]


class TestTraceKeysArePinned:
    """M2 —— **`dropped_signals` 与 `judging_note` 这两个键要有用例钉住。**

    这两个键是 spec 要求的轨迹内容，但此前没有任何用例守着 ——
    将来有人 `trace.update` 写错键名，用例全绿。
    """

    def test_dropped_signals_are_recorded_with_the_reason(self):
        """模型报一个不在信号全集里的词 → 轨迹里看得见，且原因说得清。"""
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Rust"], "why": "用过 Rust"},
            ],
            "reasoning": "Java 与 Rust 都算数",
            "verdict": "满足", "score": 5,
        }
        cand = _cand(quant="P99 从 800ms 降到 120ms")
        out = judge_requirement_with_model(
            _req(), CandidateSet(strict=[cand], similar=[]),
            [cand.evidence], _StubLLM(payload))

        dropped = (out.search_trace or {})["dropped_signals"]
        assert dropped, "轨迹里必须记下被丢掉的信号"
        entry = [d for d in dropped if d["signal"] == "Rust"]
        assert entry, f"被丢掉的信号里没有 Rust：{dropped}"
        assert entry[0]["reason"] == DROP_REASON_NOT_IN_UNIVERSE

    def test_judging_note_records_the_disagreement(self):
        """模型与锚定表不一致 → 轨迹里写明「已采信锚定表」。"""
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "x", "verdict": "满足", "score": 3,
        }
        cand = _cand(quant="P99 从 800ms 降到 120ms")
        out = judge_requirement_with_model(
            _req(), CandidateSet(strict=[cand], similar=[]),
            [cand.evidence], _StubLLM(payload))

        trace = out.search_trace or {}
        assert trace["agreed"] is False
        assert "已采信锚定表" in trace["judging_note"]

    def test_judging_note_is_absent_when_they_agree(self):
        """一致时不该有 `judging_note` —— 否则「有差异」这个信号失真。"""
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "x", "verdict": "满足", "score": 5,
        }
        cand = _cand(quant="P99 从 800ms 降到 120ms")
        out = judge_requirement_with_model(
            _req(), CandidateSet(strict=[cand], similar=[]),
            [cand.evidence], _StubLLM(payload))

        trace = out.search_trace or {}
        assert trace["agreed"] is True
        assert "judging_note" not in trace


class TestRealFailureTypesPropagate:
    """M3 —— **失败用例要用的异常类型是真实客户端会抛的类型。**

    真实 `LLMClient.chat_json` 抛的是 `LLMBudgetExceeded` / `LLMTimeout`
    （`llm.py` 里定义，**都不是 `RuntimeError` 的子类**），以及 SDK 原生异常。
    「真实失败类型会原样抛出去」这件事此前没被钉住。
    """

    def test_llm_timeout_propagates(self):
        llm = _StubLLM(error=LLMTimeout("模型超时"))
        with pytest.raises(LLMTimeout):
            judge_requirement_with_model(_req(), self._cands(), self._evs(), llm)

    def test_llm_timeout_is_not_a_runtime_error(self):
        """前提：`LLMTimeout` 不是 `RuntimeError` 的子类 —— 否则旧用例是假绿。"""
        assert not issubclass(LLMTimeout, RuntimeError)

    def test_llm_budget_exceeded_propagates(self):
        from app.services.llm import LLMBudgetExceeded

        llm = _StubLLM(error=LLMBudgetExceeded("超预算"))
        with pytest.raises(LLMBudgetExceeded):
            judge_requirement_with_model(_req(), self._cands(), self._evs(), llm)

    @staticmethod
    def _cands():
        return CandidateSet(strict=[_cand(quant="P99 从 800ms 降到 120ms")],
                            similar=[])

    @staticmethod
    def _evs():
        return [_cand(quant="P99 从 800ms 降到 120ms").evidence]


# ---------------------------------------------------------------- 并行执行器
#
# Task 7 的两条硬约束：
#
# 1. **逐项判定每项一次调用，不合并。** 21 条要求就是 21 次调用。
#    并发只是让它们同时跑 —— 把多条要求塞进一次调用是降级，不许。
# 2. **单条失败不拖垮整次评分** —— 失败的那条退回纯计算，
#    失败说明单独返回，由调用方决定要不要标 degraded。
#
# **用真的 `LLMClient` 跑**（只把 OpenAI 客户端打桩）——
# 假 LLM 自己实现计量，于是「并发下计数会不会丢」根本测不到生产代码那一层。


class _StubUsage:
    prompt_tokens = 3
    completion_tokens = 2


class _StubMessage:
    def __init__(self, content):
        self.content = content


class _StubChoice:
    def __init__(self, content):
        self.message = _StubMessage(content)


class _StubResponse:
    def __init__(self, content):
        self.choices = [_StubChoice(content)]
        self.usage = _StubUsage()


class _StubEmbeddings:
    """**判定路径不许走 embedding。** 走了就炸 —— 这是断言，不是模拟。"""

    def __init__(self):
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        raise AssertionError("判定路径不许走 embedding")


_REQ_CODE_RE = re.compile(r"编号：(R\d+)")


def _req_code_of(content: str) -> str:
    match = _REQ_CODE_RE.search(content)
    return match.group(1) if match else ""


class _StubCompletions:
    """按提示词里的要求编号返回 JSON；对指定编号抛异常。

    记下每次调用看到的要求编号与提示词里的编号个数 ——
    「一次调用只判一条要求」这件事要能从这里查出来。
    """

    def __init__(self, payload_for, fail_codes=(), delay=0.02):
        self.payload_for = payload_for
        self.fail_codes = set(fail_codes)
        self.delay = delay
        self.lock = threading.Lock()
        self.calls = 0
        self.active = 0
        self.peak = 0
        self.seen_codes = []
        self.req_counts = []
        self.embeddings = _StubEmbeddings()

    def create(self, **kwargs):
        content = kwargs["messages"][0]["content"]
        code = _req_code_of(content)
        with self.lock:
            self.calls += 1
            self.active += 1
            self.peak = max(self.peak, self.active)
            self.seen_codes.append(code)
            self.req_counts.append(content.count("编号："))
        try:
            time.sleep(self.delay)
            if code in self.fail_codes:
                raise RuntimeError("这一条挂了")
            payload = json.dumps(self.payload_for(code), ensure_ascii=False)
            return _StubResponse(payload)
        finally:
            with self.lock:
                self.active -= 1


def _make_llm(monkeypatch, payload_for, fail_codes=(), delay=0.02, meter=None):
    """造一个真的 `LLMClient`，只把 OpenAI 客户端换成桩。"""
    comp = _StubCompletions(payload_for, fail_codes, delay)

    class _StubOpenAI:
        def __init__(self, **kwargs):
            self.chat = type("_Chat", (), {"completions": comp})()
            self.embeddings = comp.embeddings

    monkeypatch.setattr("app.services.llm.OpenAI", _StubOpenAI)
    client = LLMClient(meter=meter or CallMeter(budget=200, warn_at=150))
    return client, comp


class _NonAtomicMeter(CallMeter):
    """**故意非原子**的计量器 —— 检查在锁外，自增也在锁外。

    用来做变异检查：同一条断言（`meter.calls == N`）在这把计量器下
    必须失败 —— 否则那条断言对「检查与计数是否在同一个临界区」毫无敏感性。

    两种坏处都会露出来：
    - **丢计数**：`self.calls = current + 1` 是读-改-写，N 个线程同时读到
      同一个旧值 → 最终计数远小于 N。
    - **超发**：预算检查在锁外 → N 个线程同时看到「还有余额」→
      放行数超过预算。
    """

    def __init__(self, *args, barrier=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.barrier = barrier

    def try_call(self) -> bool:
        if self.barrier is not None:
            self.barrier.wait(timeout=10)
        current = self.calls          # 锁外读
        time.sleep(0.02)              # 撑开「检查→计数」的窗口
        if current >= self.budget:
            self._refused = True
            return False
        self.calls = current + 1      # 锁外写 → 丢更新
        return True


def _reqs(n=6):
    return [
        StructuredRequirement(
            req_code=f"R{i:02d}", text="熟悉 Java 开发", level="core",
            paragraph="要求段", wording="优先", count=1,
            signals=["Java", "Spring"], rubric={},
        )
        for i in range(1, n + 1)
    ]


def _java_evs():
    return [_cand("E01", quote="使用 Java 与 Spring Cloud 开发订单系统").evidence]


def _java_payload(code):
    """模型对每条要求都认下 E01 的两项信号。"""
    return {
        "evidence": [
            {"ev_code": "E01", "counts": True,
             "hit_signals": ["Java", "Spring"], "why": "主导过"},
        ],
        "reasoning": "简历里主导过 Java 与 Spring Cloud 开发订单系统",
        "verdict": "满足", "score": 5,
    }


class TestJudgeManyWithModel:
    """并行执行器 —— 逐项判定，每项一次调用，并发跑。"""

    def test_all_items_judged(self, monkeypatch):
        llm, _comp = _make_llm(monkeypatch, _java_payload)
        outs, failures = judge_many_with_model(_reqs(), _java_evs(), llm)
        assert len(outs) == 6
        assert failures == []

    def test_order_is_preserved(self, monkeypatch):
        """并发跑完，**结果顺序必须与要求顺序一致**。

        顺序错乱会让报告里的条目与检索轨迹对不上号。
        """
        llm, _comp = _make_llm(monkeypatch, _java_payload)
        outs, _failures = judge_many_with_model(_reqs(4), _java_evs(), llm)
        assert [o.req_code for o in outs] == ["R01", "R02", "R03", "R04"]

    def test_one_call_per_requirement(self, monkeypatch):
        """**逐项判定每项一次调用，不合并。**

        PRD §性能与成本明写「逐项判定每项一次调用，不合并」——
        「不许合并逐项判定调用来降级」是全局约束。

        两条断言：
        - 调用次数 == 要求条数（多了就是重复调，少了就是合并了）
        - **每次调用只看一条要求**（提示词里只出现一个「编号：」）
        """
        llm, comp = _make_llm(monkeypatch, _java_payload)
        reqs = _reqs(6)
        judge_many_with_model(reqs, _java_evs(), llm)

        assert comp.calls == 6, "调用次数必须与要求条数一致"
        assert llm.meter.calls == 6, "计量器记的次数也必须一致"
        assert sorted(comp.seen_codes) == ["R01", "R02", "R03", "R04", "R05", "R06"]
        assert set(comp.req_counts) == {1}, "一次调用里出现了多条要求 —— 那就是合并了"

    def test_calls_run_in_parallel(self, monkeypatch):
        """延迟取决于最慢的单次调用，不是调用总数。"""
        llm, comp = _make_llm(monkeypatch, _java_payload, delay=0.05)
        judge_many_with_model(_reqs(8), _java_evs(), llm, max_workers=8)
        assert comp.peak > 1, "没有并发 —— 逐项判定是串行跑的"

    def test_progress_is_reported(self, monkeypatch):
        llm, _comp = _make_llm(monkeypatch, _java_payload)
        seen = []
        judge_many_with_model(
            _reqs(4), _java_evs(), llm,
            on_progress=lambda d, t: seen.append((d, t)))
        assert seen
        assert seen[-1] == (4, 4)

    def test_progress_runs_on_the_main_thread(self, monkeypatch):
        """进度回调必须留在主线程 —— API 层那层要写数据库。"""
        llm, _comp = _make_llm(monkeypatch, _java_payload)
        main = threading.current_thread()
        seen_threads = []
        judge_many_with_model(
            _reqs(4), _java_evs(), llm,
            on_progress=lambda d, t: seen_threads.append(threading.current_thread()))
        assert seen_threads
        assert all(t is main for t in seen_threads)

    def test_one_failure_falls_back_to_pure(self, monkeypatch):
        """一条失败 → 那条退回纯计算，其余照常。"""
        llm, _comp = _make_llm(monkeypatch, _java_payload, fail_codes={"R02"})
        outs, failures = judge_many_with_model(_reqs(), _java_evs(), llm)

        assert len(outs) == 6
        assert len(failures) == 1
        assert failures[0]["req_code"] == "R02"

        by_code = {o.req_code: o for o in outs}
        # 失败的那条走的是纯计算：轨迹里没有模型的裁决
        failed = by_code["R02"]
        assert not (failed.search_trace or {}).get("model_verdict")
        # 其余照常走模型路径
        assert (by_code["R01"].search_trace or {})["model_verdict"] == "满足"

    def test_failure_entry_is_readable(self, monkeypatch):
        """失败说明要带**要求编号**与**异常原因**，且不能是整个 traceback。

        Task 9 会把它写进报告的 notes —— 用户要看到「哪几条是降级判的、
        为什么降级」。

        **失败说明是结构化的**（Task 9 / A1）：
        `{"req_code": ..., "error": ...}` —— 调用方要按 req_code 取
        受影响的条目，切字符串里的「：」是脆的。
        """
        llm, _comp = _make_llm(monkeypatch, _java_payload, fail_codes={"R02"})
        _outs, failures = judge_many_with_model(_reqs(), _java_evs(), llm)

        assert len(failures) == 1
        entry = failures[0]
        assert set(entry) == {"req_code", "error"}
        assert entry["req_code"] == "R02"
        assert "这一条挂了" in entry["error"], "失败说明里要有异常原因"
        assert "Traceback" not in entry["error"], "不许把整个 traceback 塞进报告"
        assert "\n" not in entry["error"]

    def test_failure_entries_are_ordered_by_requirement(self, monkeypatch):
        """多条失败时，失败说明按要求顺序排 —— 报告里读起来才稳定。"""
        llm, _comp = _make_llm(
            monkeypatch, _java_payload, fail_codes={"R03", "R01", "R05"})
        _outs, failures = judge_many_with_model(_reqs(), _java_evs(), llm)
        assert [f["req_code"] for f in failures] == ["R01", "R03", "R05"]

    def test_empty_requirements_returns_nothing(self, monkeypatch):
        llm, comp = _make_llm(monkeypatch, _java_payload)
        outs, failures = judge_many_with_model([], _java_evs(), llm)
        assert outs == []
        assert failures == []
        assert comp.calls == 0

    def test_judging_never_calls_embedding(self, monkeypatch):
        """判定路径**不走 embedding** —— `_embedding_cache` 是普通 dict，
        并发下读它没问题，但它压根不该被这条路径碰到。

        这不是「看名字猜」：桩里的 `embeddings.create` 会抛，
        再加上计数器，直接把「没走过」钉住。
        """
        llm, comp = _make_llm(monkeypatch, _java_payload)
        judge_many_with_model(_reqs(4), _java_evs(), llm)

        assert comp.embeddings.calls == 0
        assert llm._embedding_cache == {}
        assert llm.meter.cached == 0


class TestConcurrentMeterIsAtomic:
    """**并发下计量不能丢、预算不能被超发。**

    生产代码那一层是 `CallMeter.try_call()` ——
    「检查预算 + 计数」在同一个临界区里。
    这几条用例把这件事钉住：真的 `LLMClient` + 真的 `CallMeter`，
    N 条要求并发判定。
    """

    def test_every_call_is_counted_exactly_once(self, monkeypatch):
        """N 条要求并发判定 → 计量器恰好记 N 次（不多不少）。"""
        n = 12
        llm, comp = _make_llm(monkeypatch, _java_payload, delay=0.02)
        outs, failures = judge_many_with_model(
            _reqs(n), _java_evs(), llm, max_workers=8)

        assert len(outs) == n
        assert failures == []
        assert llm.meter.calls == n
        assert comp.calls == n

    def test_failed_items_fall_back_and_the_rest_keep_going(self, monkeypatch):
        """抛异常的那几条走兜底、其余照常。

        注意计量：失败的调用**也占了名额**（`try_call` 在发请求之前），
        所以总次数仍是 N —— 不是 N - 失败数。
        """
        n = 10
        llm, comp = _make_llm(
            monkeypatch, _java_payload, fail_codes={"R03", "R07"}, delay=0.02)
        outs, failures = judge_many_with_model(
            _reqs(n), _java_evs(), llm, max_workers=8)

        assert len(outs) == n
        assert len(failures) == 2
        assert llm.meter.calls == n
        assert comp.calls == n

        by_code = {o.req_code: o for o in outs}
        for code in ("R03", "R07"):
            assert not (by_code[code].search_trace or {}).get("model_verdict")
        assert (by_code["R01"].search_trace or {})["model_verdict"] == "满足"

    def test_budget_exhaustion_degrades_only_the_rest(self, monkeypatch):
        """预算用完 → 后面的几条退回纯计算并记进失败说明。

        预算检查与计数在同一个临界区 → 恰好放行 `budget` 次。
        """
        n, budget = 8, 3
        llm, _comp = _make_llm(
            monkeypatch, _java_payload, delay=0.02,
            meter=CallMeter(budget=budget, warn_at=budget))
        outs, failures = judge_many_with_model(
            _reqs(n), _java_evs(), llm, max_workers=8)

        assert len(outs) == n
        assert llm.meter.calls == budget
        assert len(failures) == n - budget

    def test_non_atomic_meter_loses_counts(self, monkeypatch):
        """**变异检查** —— 换成故意非原子的计量器，同一条断言必须失败。

        这条用例本身是绿的：它断言「非原子计量器下计数对不上」。
        守住的是**敏感性**：若哪天有人把 `CallMeter` 的锁拆了，
        上面的用例会红，而这条会告诉你为什么红。
        """
        n = 8
        barrier = threading.Barrier(n)
        llm, _comp = _make_llm(
            monkeypatch, _java_payload, delay=0.0,
            meter=_NonAtomicMeter(budget=200, warn_at=150, barrier=barrier))
        outs, _failures = judge_many_with_model(
            _reqs(n), _java_evs(), llm, max_workers=n)

        assert len(outs) == n, "判定本身不该受影响"
        assert llm.meter.calls != n, (
            "非原子计量器居然也记准了 N 次 —— 那上面的断言对锁毫无敏感性"
        )

    def test_non_atomic_meter_over_grants_the_budget(self, monkeypatch):
        """**变异检查** —— 非原子计量器会把预算放超。

        预算 4、要求 8 条：原子实现恰好放行 4 次，
        非原子实现里 8 个线程同时看到「还有余额」→ 8 次全放行。
        """
        n, budget = 8, 4
        barrier = threading.Barrier(n)
        llm, _comp = _make_llm(
            monkeypatch, _java_payload, delay=0.0,
            meter=_NonAtomicMeter(budget=budget, warn_at=budget, barrier=barrier))
        outs, failures = judge_many_with_model(
            _reqs(n), _java_evs(), llm, max_workers=n)

        assert len(outs) == n
        assert failures == [], (
            "预算被超发了 —— 检查预算与计数不在同一个临界区"
        )


class TestPureHitCountUsesUnion:
    """**`pure_hit_count` 的口径是并集，不是最大值。**

    生产代码：`len({s for m in pure_matched for s in m.hit_signals})`。

    「一条证据命中 Java、另一条命中 Spring」是**命中了 2 项信号**，
    取最大值会算成 1，把满足判成部分满足 ——
    `anchors.py` 的模块 docstring 里写着同一句话，两处口径必须一致。

    **为什么单开一条用例**：原来那条用例（一条证据命中 Java + Spring）
    在并集与 max 下取值相同 —— 把生产代码改成 `max(...)` 测试照样全绿。
    这里必须让两条证据**各命中一项**，两个口径才分得开。
    """

    @staticmethod
    def _run():
        e1 = _cand("E01", quote="使用 Java 开发订单系统",
                   quant="P99 从 800ms 降到 120ms")
        e2 = _cand("E02", quote="使用 Spring Cloud 搭建网关",
                   quant="接口耗时下降 40%")
        cands = CandidateSet(strict=[e1, e2], similar=[])
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java"], "why": "用过 Java"},
                {"ev_code": "E02", "counts": True,
                 "hit_signals": ["Spring"], "why": "用过 Spring"},
            ],
            "reasoning": "两条都算数",
            "verdict": "满足", "score": 5,
        }
        out = judge_requirement_with_model(
            _req(), cands, [e1.evidence, e2.evidence], _StubLLM(payload))
        return out, [e1, e2]

    def test_union_counts_two_signals_across_two_evidence(self):
        out, _cands = self._run()
        trace = out.search_trace or {}
        assert trace["pure_hit_count"] == 2, "并集口径：两条证据各命中一项 = 2 项"
        assert trace["hit_signal_count"] == 2

    def test_max_semantics_would_have_given_one(self):
        """**变异检查的对照** —— 这里的 max 口径给的是 1。

        把生产代码的 `pure_hit_count` 改成
        `max(len(m.hit_signals) for m in pure_matched)`，
        上面那条用例就会红（2 ≠ 1），而原来那条用例照样绿。
        """
        from app.services.judging import match_evidence

        matched = match_evidence(_req(), [c.evidence for c in self._run()[1]])
        assert len(matched) == 2
        assert max(len(m.hit_signals) for m in matched) == 1
        assert len({s for m in matched for s in m.hit_signals}) == 2



# ---------------------------------------------------------------- Task 12


class TestRejectedAllIsNotUnproven:
    """12-A —— **模型把候选证据全否了 ≠ 检索为空。**

    PRD §三态判定：「简历未证明 = 完成等价检索后**仍无任何对应证据**」。
    检索找到了候选证据、模型否掉它们 —— 那是「找到了，都没算数」，
    不是「没找到」。

    写死「简历未证明」的后果：这一条不进 J → 覆盖度被压到 0.60 地板以下
    → 报告里既没有分数也没有档位（Task 11a 实测：覆盖度 0.4624）。
    """

    PAYLOAD = {
        "evidence": [
            {"ev_code": "E01", "counts": False,
             "hit_signals": [], "why": "技能栏列过，没看到实际做过"},
            {"ev_code": "E02", "counts": False,
             "hit_signals": [], "why": "说的是别的能力"},
        ],
        "reasoning": "两条都没能证明本条要求",
        "verdict": "简历未证明", "score": None,
    }

    def _run(self):
        cands = CandidateSet(
            strict=[_cand("E01"), _cand("E02")], similar=[])
        evs = [c.evidence for c in cands.strict]
        out = judge_requirement_with_model(
            _req(), cands, evs, _StubLLM(dict(self.PAYLOAD)))
        return out, cands

    def test_state_is_not_unproven(self):
        out, _ = self._run()
        assert out.state != "简历未证明"
        # ⚠️ **口径 ③ 之后：档位按候选集算** ✓ ✓ ——
        # 模型全否**不再**把命中数压成 0 ⇒ 候选集命中 2 项 ⇒ 满足 ✓ ✓
        assert out.state == "满足"

    def test_score_is_not_none(self):
        """状态与分数一一对应（全局约束 #7）：满足 ↔ {3, 4, 5}。"""
        out, _ = self._run()
        assert out.score in (3, 4, 5)

    def test_hit_count_comes_from_the_candidate_set(self):
        """⚠️ **命中数来自候选集，不是模型报的数量** ✓ ✓ ——
        口径 ③（2026-12-02 拍板）：模型只写证据与推理，
        **不决定分数** ⇒ 模型一个信号都没报，命中数仍是 2 ✓ ✓。

        变异复现 ✓ ✓ —— 把命中数改回「模型报上来的」，
        这条立刻红（会变成 0）✓ ✗。
        """
        out, _ = self._run()
        assert out.hit_signal_count == 2
        assert (out.search_trace or {})["hit_signal_count"] == 2
        # **模型报的那个数另放一个键** ✓ ✓ —— 排障时看得见差在哪
        assert (out.search_trace or {})["model_hit_signal_count"] == 0

    def test_reason_does_not_say_zero_signals(self):
        out, _ = self._run()
        assert "只命中 0 项信号" not in out.reason

    def test_missing_does_not_say_second_signal(self):
        out, _ = self._run()
        assert "缺少第二个证据信号" not in out.missing


class TestHitsBasisIsRecorded:
    """12-A —— 轨迹里要能看懂**命中数是怎么来的**。

    「命中 0 项」有两种完全不同的成因：检索为空 / 模型全否。
    不说清楚的话，看轨迹的人会以为是同一件事。
    """

    def test_basis_says_the_model_rejected_everything(self):
        """⚠️ **口径 ③ 之后：命中数不再按「模型采纳」算** ✓ ✓ ——
        轨迹里要写清楚「命中数是按候选集算的」，
        以及**模型的意见只留痕、不改分数** ✓ ✓。
        """
        cands = CandidateSet(strict=[_cand("E01")], similar=[])
        out = judge_requirement_with_model(
            _req(), cands, [c.evidence for c in cands.strict],
            _StubLLM({
                "evidence": [{"ev_code": "E01", "counts": False,
                              "hit_signals": [], "why": "对不上"}],
                "reasoning": "x", "verdict": "简历未证明", "score": None,
            }))
        basis = (out.search_trace or {})["hits_basis"]
        assert basis
        assert "候选集" in basis
        assert "没采纳" in basis
        assert "不改分数" in basis

    def test_basis_says_the_retrieval_was_empty(self):
        out = judge_requirement_with_model(
            _req(), CandidateSet(), [],
            _StubLLM({
                "evidence": [], "reasoning": "x",
                "verdict": "简历未证明", "score": None,
            }))
        basis = (out.search_trace or {})["hits_basis"]
        assert basis
        assert "检索" in basis


class TestUnprovenWhenRetrievalIsEmpty:
    """12-A —— **真正的「简历未证明」只剩一个入口：检索为空。**

    纯计算路径一个字都不许动：检索为空 → 未证明 / None。
    """

    def test_model_path_with_empty_candidates_is_unproven(self):
        out = judge_requirement_with_model(
            _req(), CandidateSet(), [],
            _StubLLM({
                "evidence": [], "reasoning": "x",
                "verdict": "简历未证明", "score": None,
            }))
        assert out.state == "简历未证明"
        assert out.score is None

    def test_pure_path_with_empty_retrieval_is_unproven(self):
        from app.services.judging import judge_requirement

        ev = _cand(quote="负责跨部门协调与团队管理").evidence
        out = judge_requirement(_req(), [ev])
        assert out.state == "简历未证明"
        assert out.score is None


class TestPromptV5Rules:
    """12-B —— 提示词 v5 的三条新约束。"""

    def test_prompt_asks_for_all_matching_signals(self):
        """模型每条证据只报 1 个信号 → 锚定表看到的命中数常常是 1，
        跨不过「命中 ≥2 才算满足」那条线。"""
        assert "列全" in JUDGING_SYSTEM

    def test_prompt_says_one_spelling_per_capability(self):
        """同一个能力可能有多种写法（mysql / MySQL数据库开发 / mysql数据库）——
        只列最贴切的那一种。这是 12-C 的配套：模型报的是「能力」，不是「写法」。"""
        assert "只列最贴切的那一种" in JUDGING_SYSTEM
        assert "同一个能力" in JUDGING_SYSTEM

    def test_prompt_says_a_near_miss_still_counts(self):
        """证据只差一点也算命中，在 `why` 里说清差在哪。"""
        assert "只差一点" in JUDGING_SYSTEM
        assert "说清差在哪" in JUDGING_SYSTEM

    def test_prompt_forbids_satisfied_when_counts_all_false(self):
        assert "自洽" in JUDGING_SYSTEM

    def test_version_is_v5(self):
        assert JUDGING_PROMPT_VERSION == "v5"


class TestVerdictConsistencyIsChecked:
    """12-B / 修复轮 I2 —— **结论与证据自洽**：矛盾要**记进对账**，不抛。

    真跑里见过：两条证据都 `counts=false`，模型却给「部分满足 / 3 分」。

    ⚠️ **这一轮的改动（Task 12 修复轮 I2）：原来这里是抛异常的。**
    抛异常会把「模型的判断与锚定表不一致」变成「模型调用失败」——
    PRD §失败处理里那会触发降级标记与顶部告警，
    为了一个语义不一致惊动用户，代价太大；模型的推理、证据、理由也全丢了。
    本模块自己写下的约定就是「不合理不抛，留到对账记差异」。
    改成：**返回一条差异说明**，由 `reconcile()` 记进对账记录。
    """

    PAYLOAD = {
        "evidence": [
            {"ev_code": "E01", "counts": False, "hit_signals": [], "why": "x"},
            {"ev_code": "E02", "counts": False, "hit_signals": [], "why": "y"},
        ],
        "reasoning": "x", "verdict": "满足", "score": 5,
    }

    def _run(self, payload):
        cands = CandidateSet(strict=[_cand("E01"), _cand("E02")], similar=[])
        return judge_requirement_with_model(
            _req(), cands, [c.evidence for c in cands.strict],
            _StubLLM(payload))

    def test_all_false_with_satisfied_is_not_blocked(self):
        """**不抛异常** —— 这一条照常出结果。"""
        out = self._run(dict(self.PAYLOAD))
        # ⚠️ **口径 ③ 之后：状态按候选集算** ✓ ✓ ——
        # 候选集命中 2 项 ⇒ 满足 ✓ ✓（模型全否不改分数 ✓ ✓）。
        assert out.state == "满足"

    def test_the_state_comes_from_the_anchor_table(self):
        """状态与分数按锚定表算：命中 2 项 → 满足（§3.1）。

        ⚠️ **口径 ③ 之后，锚定表吃的是「候选集」** ✓ ✓ ——
        模型报「全否」也不改它 ✓ ✓（变异复现：把命中数改回模型口径 ⇒ 红 ✓ ✗）。
        """
        out = self._run(dict(self.PAYLOAD))
        assert out.state == "满足"
        assert out.score in (3, 4, 5)
        assert out.hit_signal_count == 2

    def test_the_discrepancy_is_kept_in_the_trace(self):
        """差异要**查得到** —— 对账里能查到这条记录。"""
        out = self._run(dict(self.PAYLOAD))
        trace = out.search_trace or {}
        assert trace["verdict_discrepancy"]
        assert "counts" in trace["verdict_discrepancy"]

    def test_the_model_reasoning_is_not_thrown_away(self):
        """抛异常会连模型的推理、证据、理由一起丢 —— 现在不许丢。"""
        out = self._run(dict(self.PAYLOAD))
        assert "模型推理" in out.reason

    def test_one_true_with_satisfied_is_fine(self):
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "x", "verdict": "满足", "score": 4,
        }
        out = self._run(payload)
        assert out.state == "满足"

    def test_all_false_with_partial_is_fine(self):
        """矛盾只针对「满足」—— 部分满足与命中 0 项是一致的（12-A）。"""
        payload = dict(self.PAYLOAD)
        payload["verdict"] = "部分满足"
        payload["score"] = 2
        out = self._run(payload)
        # ⚠️ **口径 ③ 之后：状态按候选集算** ✓ ✓ ⇒ 仍是满足 ✓ ✓
        assert out.state == "满足"

    def test_check_function_is_public(self):
        """**校验层还在** —— 它的作用从「抛」改成「产出一条差异记录」。"""
        from app.services.model_judging import check_verdict_consistency

        model = parse_judge_response(dict(self.PAYLOAD))
        diff = check_verdict_consistency(model)
        assert diff
        assert "满足" in diff

    def test_check_function_returns_nothing_when_the_output_is_fine(self):
        from app.services.model_judging import check_verdict_consistency

        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java"], "why": "主导过"},
            ],
            "reasoning": "x", "verdict": "满足", "score": 4,
        }
        assert check_verdict_consistency(parse_judge_response(payload)) is None


class TestBothPathsCountTheSame:
    """12-C —— **两条路径在同一份证据上的命中数必须一致。**

    同口径不变量：模型路径与纯计算路径除了「证据算数不算数」之外，
    口径必须完全一致 —— 否则「降级」就变成「换了一套口径」。
    """

    GROUPS = {
        "aspects": ["MySQL建表", "索引优化"],
        "identity": ["MySQL数据库开发", "mysql", "mysql数据库"],
    }

    def _req(self):
        return StructuredRequirement(
            req_code="R11", text="熟悉 MySQL 数据库设计与性能优化",
            level="core", paragraph="要求段", wording="优先", count=1,
            capability="MySQL数据库开发",
            signals=["MySQL建表", "索引优化", "MySQL数据库开发",
                     "mysql", "mysql数据库"],
            rubric={},
            search_trace={"counting_groups": self.GROUPS},
        )

    def _ev(self):
        return EvidenceBlock(
            ev_code="E05",
            raw_quote="使用 MySQL 建表并负责索引优化，mysql数据库 运维",
            source="工作经历",
            time_range={"start_year": 2023, "end_year": 2025,
                        "recent_3y": True, "stale_3_to_5y": False,
                        "all_before_5y": False},
            role="主导", action="负责 MySQL 性能优化", tech="MySQL",
            scale=None, result_quant=None,
            span={"start": 0, "end": 10}, confidence="high", verified=1,
        )

    def test_the_same_capability_is_not_counted_five_times(self):
        """**旧口径数成 5 项**（5 种写法），新口径数成 3 项
        （2 个细项 + 1 项身份写法）。"""
        from app.services.judging import match_evidence

        req = self._req()
        ev = self._ev()
        matched = match_evidence(req, [ev])
        raw = {s for m in matched for s in m.hit_signals}
        assert len(raw) == 5, "前提：5 种写法都命中了"
        assert len(raw & set(self.GROUPS["aspects"])) == 2
        assert raw & set(self.GROUPS["identity"])

    def test_model_and_pure_paths_report_the_same_hit_count(self):
        req = self._req()
        ev = self._ev()
        # ⚠️ **候选的命中信号要跟生产一致** ✓ ✓ ——
        # 生产里它是 `match_evidence` 算出来的 ✓ ✓；
        # 夹具写死空列表 ⇒ 口径 ③ 之后数出来永远是 0 ✓ ✗。
        hits = matcher_hit_signals(req, ev)
        cand = MatchedEvidence(evidence=ev, hit_signals=hits,
                               signal_count=len(hits),
                               is_recent=True, is_stale=False)
        payload = {
            "evidence": [
                {"ev_code": "E05", "counts": True,
                 "hit_signals": ["MySQL建表", "索引优化", "MySQL数据库开发",
                                 "mysql", "mysql数据库"],
                 "why": "全是 MySQL 的活"},
            ],
            "reasoning": "x", "verdict": "满足", "score": 4,
        }
        out = judge_requirement_with_model(
            req, CandidateSet(strict=[cand], similar=[]), [ev],
            _StubLLM(payload))
        trace = out.search_trace or {}
        assert trace["hit_signal_count"] == 3
        assert trace["pure_hit_count"] == 3
        assert trace["hit_signal_count"] == trace["pure_hit_count"]
        assert out.hit_signal_count == 3

    def test_pure_path_uses_the_same_count(self):
        from app.services.judging import judge_requirement

        out = judge_requirement(self._req(), [self._ev()])
        assert out.hit_signal_count == 3


# ---------------------------------------------------------------- Task 12 修复轮


class TestMappingFollowsTheIdentityGroup:
    """I3 —— **映射按「身份」取，不按「位置」取。**

    词表里「Redis」（细项）与「redis」（同义词）归一化后是同一个词。
    旧口径取「信号全集顺序里第一个逐字相同的信号」——
    细项排在前面，于是模型报的同义词被映射成了**细项**：
    「同一个能力的多种写法」被算成了不同的细项，
    命中数与分组口径对不上。
    """

    GROUPS = {
        "aspects": ["Redis", "Redis集群"],
        "identity": ["redis", "缓存中间件"],
    }

    UNIVERSE = ["Redis", "Redis集群", "redis", "缓存中间件"]

    def _req(self):
        return StructuredRequirement(
            req_code="R01", text="熟悉 Redis 缓存", level="core",
            paragraph="要求段", wording="优先", count=1,
            capability="Redis缓存开发",
            signals=list(self.UNIVERSE),
            rubric={},
            search_trace={"counting_groups": self.GROUPS},
        )

    def test_identity_spelling_maps_into_the_identity_group(self):
        """模型报「redis」（同义词）→ 映射结果落在**身份组**。"""
        kept, dropped = map_signals(
            ["redis"], self.UNIVERSE, "使用 redis 做缓存", self.GROUPS)
        assert kept == ["redis"]
        assert dropped == []
        assert kept[0] in self.GROUPS["identity"]
        assert kept[0] not in self.GROUPS["aspects"]

    def test_aspect_maps_into_the_aspect_group(self):
        """模型报「Redis」（细项）→ 映射结果落在**细项组**。"""
        kept, _dropped = map_signals(
            ["Redis"], self.UNIVERSE, "使用 Redis 做缓存", self.GROUPS)
        assert kept == ["Redis"]
        assert kept[0] in self.GROUPS["aspects"]

    def test_a_legal_synonym_is_not_dropped(self):
        """**合法同义词不许被误丢** —— 丢了命中数就系统性偏少。"""
        kept, dropped = map_signals(
            ["缓存中间件"], self.UNIVERSE, "使用缓存中间件做缓存", self.GROUPS)
        assert kept == ["缓存中间件"]
        assert dropped == []

    def test_the_production_path_maps_by_group(self):
        """**生产路径**（`validate_citations`）也按身份取。"""
        req = self._req()
        cand = _cand("E01", quote="使用 redis 做缓存")
        m = _model([("E01", True, ["redis"], "用过")])
        accepted, _rejected, _dropped = validate_citations(m, [cand], req)
        assert accepted[0].hit_signals == ["redis"]

    def test_without_groups_the_old_behaviour_is_kept(self):
        """**没有分组时按旧口径**（信号全集顺序）——
        没对齐过的要求不许因为这次修复改变行为。"""
        kept, _dropped = map_signals(["redis"], self.UNIVERSE, "使用 redis 做缓存")
        assert kept == ["Redis"]


class TestRejectedNoteMatchesTheNumbers:
    """M1 —— 「检索范围内找到 N 条」的**数字与措辞不许自相矛盾**。

    旧口径：N 数的是候选集总数（里面混着模型已经采纳的证据），
    措辞却是「但都不足以证明本条要求」——
    「采纳了 1 条、否了 2 条」会写成「找到 3 条，但都不足以证明」，
    与事实相反。
    """

    def _run(self, payload, codes=("E01", "E02", "E03")):
        # ⚠️ **证据一条细项都没命中** ✓ ✓ ——
        # 修法 ① 之后命中数由**匹配器**算（模型只判「证据算不算数」），
        # 这套用例要验的是「命中 0 项」那一支的**措辞**
        # （「检索范围内找到 N 条，但都不足以证明」是共用的那一句），
        # 所以被采纳的证据必须真的**命中 0 项** ✓ ✓
        # （命中 1 项时它落「有相关经历，但只命中 1 项信号」那一支 ✓ ✗）。
        cands = CandidateSet(
            strict=[_cand(c, quote="参与需求评审与文档编写") for c in codes],
            similar=[])
        return judge_requirement_with_model(
            _req(), cands, [c.evidence for c in cands.strict],
            _StubLLM(payload))

    def test_one_accepted_two_rejected_does_not_say_all_are_insufficient(self):
        """采纳 1 条、否了 2 条 → 文案里**不许**出现「都不足以证明」。"""
        out = self._run({
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Redis"], "why": "沾边"},
                {"ev_code": "E02", "counts": False, "hit_signals": [], "why": "对不上"},
                {"ev_code": "E03", "counts": False, "hit_signals": [], "why": "对不上"},
            ],
            "reasoning": "只有一条沾边", "verdict": "部分满足", "score": 1,
        })
        assert "都不足以证明" not in out.reason
        assert "检索范围内找到 3 条相关经历" in out.reason

    def test_all_rejected_keeps_the_shared_sentence(self):
        """全否时那句话照旧 —— 两条路径共用同一份实现，不许改口。"""
        out = self._run({
            "evidence": [
                {"ev_code": "E01", "counts": False, "hit_signals": [], "why": "对不上"},
                {"ev_code": "E02", "counts": False, "hit_signals": [], "why": "对不上"},
                {"ev_code": "E03", "counts": False, "hit_signals": [], "why": "对不上"},
            ],
            "reasoning": "都没算数", "verdict": "部分满足", "score": 1,
        })
        assert "检索范围内找到 3 条相关经历，但都不足以证明本条要求" in out.reason

    def test_missing_does_not_say_the_second_signal(self):
        """命中 0 项时也不许说「缺少第二个证据信号」。"""
        out = self._run({
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Redis"], "why": "沾边"},
                {"ev_code": "E02", "counts": False, "hit_signals": [], "why": "对不上"},
                {"ev_code": "E03", "counts": False, "hit_signals": [], "why": "对不上"},
            ],
            "reasoning": "只有一条沾边", "verdict": "部分满足", "score": 1,
        })
        assert "缺少第二个证据信号" not in out.missing


class TestFallbackMappingIsOrderIndependent:
    """Task 12 修复轮第二轮 2.1 —— **兜底路径不许按位置取**。

    模型报了一个**认不出来**的词（如报 "MySQL 数据库"，
    而信号全集里是 "MySQL建表" / "mysql"）时，
    映射会退回整份信号全集。

    旧口径是「按全集顺序取第一个相关写法」⇒
    **信号列表的顺序决定语义**：同一份模型输出，
    换个信号列表顺序，命中数就从 1 变成 2（状态从「部分满足/2」
    翻成「满足/4」）。

    现在退回后的挑选也是**顺序无关**的：
    归一化后长度差最小者，并列按归一化字典序。
    """

    GROUPS = {
        "aspects": ["MySQL建表", "索引优化"],
        "identity": ["MySQL数据库开发", "mysql"],
    }
    UNIVERSE = ["MySQL建表", "索引优化", "MySQL数据库开发", "mysql"]
    HAYSTACK = "使用 MySQL 数据库搭建数据表"

    def _kept(self, universe):
        kept, dropped = map_signals(
            ["MySQL建表", "MySQL 数据库"], universe, self.HAYSTACK, self.GROUPS)
        return kept, dropped

    def _orders(self):
        """信号全集的几种排法 —— 换顺序结果不许变。"""
        return [self.UNIVERSE, list(reversed(self.UNIVERSE))]

    def test_shuffling_the_universe_does_not_change_the_result(self):
        """**换乱信号列表顺序，结果不变。**"""
        results = [self._kept(u)[0] for u in self._orders()]
        assert results[0] == results[1], results

    def test_the_same_reported_word_always_maps_to_the_same_canonical(self):
        """**同一个模型原话永远映射到同一个规范信号。**"""
        first, _ = self._kept(self.UNIVERSE)
        for universe in self._orders():
            again, _ = self._kept(universe)
            assert again == first, (again, first)

    def test_the_unrecognised_word_is_not_dropped(self):
        """**不许把「认不出来」变成「直接丢弃」** —— 那会丢信号，
        命中数会系统性偏少。"""
        for universe in self._orders():
            kept, dropped = self._kept(universe)
            assert kept, "认不出来的词也要落到一个规范写法上"
            assert dropped == []

    def test_the_canonical_is_the_closest_spelling(self):
        """挑的是**归一化后长度差最小**的那个写法
        （`mysql` 5 字 vs 模型原话 9 字；`MySQL数据库开发` 12 字）。"""
        for universe in self._orders():
            kept, _ = self._kept(universe)
            assert "MySQL建表" in kept
            assert "mysql" not in kept

    def test_a_shuffled_universe_keeps_the_same_hit_count(self):
        """命中数也不许随信号列表顺序变。"""
        from app.services.anchors import count_hit_signals

        counts = [count_hit_signals(self._kept(u)[0], self.GROUPS)
                  for u in self._orders()]
        assert counts[0] == counts[1], counts

    def test_without_groups_the_result_is_also_order_independent(self):
        """**没有分组时（老数据）退回全集** —— 退回后也必须顺序无关。

        旧口径在组内取「第一个归一化后逐字相同的信号」：
        信号全集倒过来，「Redis」与「redis」谁先被取到就变了 ——
        同一个模型原话映射到两个不同的规范信号。
        """
        universe = ["Redis", "Redis集群", "redis", "缓存中间件"]
        forward, _ = map_signals(["redis"], universe, "使用 redis 做缓存")
        backward, _ = map_signals(
            ["redis"], list(reversed(universe)), "使用 redis 做缓存")
        assert forward == backward, (forward, backward)


# ---------------------------------------------------------------- 修法 ①


class TestHitCountDoesNotDependOnTheModel:
    """**命中数不吃模型报上来的信号清单** ✓ ✓

    PRD §三态判定要的是「命中了几项证据信号」。
    而模型每次报上来的信号清单**不一样** —— 少报、报花、报到对不上的证据上，
    拿它当命中数 ⇒ 同一条要求在三连跑里能落三个档：

    | 要求 | 第 1 次 | 第 2 次 | 第 3 次 |
    |---|---|---|---|
    | R07 精通 Java 编程 | 部分满足/2 | **满足/4** | 满足/4 |

    （`docs/V3.1-稳定性实测报告.md` §2.2：判定翻转 6/22 = 27.3%，
    波动全集中在 s=1/2 ↔ s=4 的边界上。）

    ⇒ **模型只判「证据算不算数」，不判「够不够」**：
    命中数由**匹配器**在模型采纳的证据上算 ✓ ✓。
    证据集不变 ⇒ 命中数不变 ⇒ 落档不变 ✓ ✓。
    """

    @staticmethod
    def _run(hit_signals, quote="使用 Java 与 Spring Cloud 开发订单系统"):
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": list(hit_signals), "why": "用过"},
            ],
            "reasoning": "r", "verdict": "满足", "score": 5,
        }
        cand = _cand(quote=quote)
        return judge_requirement_with_model(
            _req(), CandidateSet(strict=[cand], similar=[]),
            [cand.evidence], _StubLLM(payload))

    def test_the_models_signal_list_cannot_change_the_tier(self):
        """模型报 1 项与报 3 项 → 落档**必须一样** ✓ ✓

        ⚠️ **变异复现** ✓ ✓ —— 把命中数改回「模型报上来的信号」，
        这条用例立刻红：报 1 项 → 部分满足/2，报 3 项 → 满足/4 ✓ ✗。
        """
        few = self._run(["Java"])
        many = self._run(["Java", "Spring", "MySQL"])

        assert few.state == many.state
        assert few.score == many.score
        assert few.hit_signal_count == many.hit_signal_count
        # 前提：证据确实命中 2 项细项（Java、Spring）
        assert few.hit_signal_count == 2
        assert few.state == "满足"

    def test_the_models_signal_list_is_still_in_the_trace(self):
        """模型报了什么**不许丢** ✓ ✓ —— 排查与门槛 3 都要看它。"""
        out = self._run(["Java"])
        trace = out.search_trace or {}
        # 模型说的那个数
        assert trace["model_hit_signal_count"] == 1
        # 实际计入命中数的那些
        assert trace["counted_hit_signals"] == ["Java", "Spring"]
        detail = trace["accepted_detail"][0]
        assert detail["hit_signals"] == ["Java"]
        assert detail["counted_signals"] == ["Java", "Spring"]

    def test_the_models_evidence_decision_does_not_change_the_tier(self):
        """⚠️ **口径 ③（2026-12-02 拍板）：模型不再有否决权** ✓ ✓

        模型否决 E02 ⇒ **落档不变** ✓ ✓ ——
        命中数与档位**一律按候选集算** ✓ ✓（`judging.compute_tier_from_matched`）。

        **为什么这样才算把方差治住** ✓ ✓ ——
        三连跑实测（`docs/V3.1-稳定性实测报告.md` §6.4）：
        模型对同一条证据（E14）的采纳与否在三次跑里相反，
        而同一条证据在 R05/R06 上还被判出**互相矛盾**的结论
        ⇒ 只要档位还吃这个判断，方差就消不掉 ✓ ✗。

        ⇒ 模型的权力落在**证据与推理**上（轨迹与报告里看得见 ✓ ✓），
        **不落在分数上** ✓ ✓。

        ⚠️ **变异复现** ✓ ✓ —— 把命中数改回「模型采纳集」，
        这条用例立刻红（只 E01 时命中数会变成 1、落档变成部分满足）✓ ✗。
        """
        e01 = _cand("E01", quote="使用 Java 开发订单系统")
        e02 = _cand("E02", quote="用 MySQL 做过数据建模")
        cands = CandidateSet(strict=[e01, e02], similar=[])

        def run(counts_e02: bool):
            payload = {
                "evidence": [
                    {"ev_code": "E01", "counts": True,
                     "hit_signals": ["Java"], "why": "用过"},
                    {"ev_code": "E02", "counts": counts_e02,
                     "hit_signals": ["MySQL"], "why": "用过"},
                ],
                "reasoning": "r", "verdict": "满足", "score": 5,
            }
            return judge_requirement_with_model(
                _req(), cands, [e01.evidence, e02.evidence], _StubLLM(payload))

        only_e01 = run(False)
        both = run(True)

        # **落档逐位相同** ✓ ✓
        assert only_e01.hit_signal_count == both.hit_signal_count
        assert only_e01.state == both.state
        assert only_e01.score == both.score
        # 前提：候选集确实命中 2 项（Java、MySQL）
        assert both.hit_signal_count == 2
        assert both.state == "满足"
        # **模型的取舍仍然留痕** ✓ ✓ —— 排障与门槛 3 都要看它
        assert (only_e01.search_trace or {})["accepted"] == ["E01"]
        assert (both.search_trace or {})["accepted"] == ["E01", "E02"]

    def test_a_rejected_signal_is_still_logged(self):
        """模型编的信号**照样留痕** ✓ ✓ —— 门槛 3 的拦截日志靠它 ✓ ✓。

        命中数不 eat 它了，但「模型报了一个对不上的信号」这件事必须看得见 ✓ ✗。
        """
        out = self._run(["Redis"])
        trace = out.search_trace or {}
        assert any(d.get("signal") == "Redis" for d in trace["dropped_signals"])
        # 命中的那几项**不是**模型报的那一项 —— 它被丢了 ✓ ✓
        assert "Redis" not in trace["counted_hit_signals"]


class TestTheScoreDoesNotDependOnTheModel:
    """⚠️ **口径 ③（2026-12-02 拍板）：分数不吃模型的判断** ✓ ✓

    模型只写**证据与推理** ✓ ✓；命中数与档位一律按**候选集**算 ✓ ✓
    ⇒ 给定同一份证据集，**状态与分数逐位可复现** ✓ ✓
    （`docs/V3.1-稳定性实测报告.md` §6.5）。

    **为什么必须这样** ✓ ✓ —— 三连跑实测（§6.4）：
    模型对同一条证据（E14）的采纳与否在三次跑里**相反**，
    同一份证据在 R05/R06 上还被判出**互相矛盾**的结论
    ⇒ 只要档位还吃这个判断，**极差就消不掉** ✓ ✗
    （实测：关采样 9.77 / 生产口径 8.14 —— 门槛是 8 ✓ ✗）。

    **这也是「降级」不变成「换口径」的前提** ✓ ✓ ——
    模型路径与纯计算路径现在落**同一个档** ✓ ✓。
    """

    @staticmethod
    def _evs():
        return [
            _cand("E01", quote="使用 Java 与 Spring Cloud 开发订单系统").evidence,
            _cand("E02", quote="用 MySQL 做过数据建模").evidence,
        ]

    @staticmethod
    def _payload(**kw):
        payload = {
            "evidence": [
                {"ev_code": "E01", "counts": True,
                 "hit_signals": ["Java", "Spring"], "why": "主导过"},
            ],
            "reasoning": "简历里主导过 Java 与 Spring Cloud 开发订单系统",
            "verdict": "满足", "score": 5,
        }
        payload.update(kw)
        return payload

    def _run(self, payload):
        from app.services.judging import build_candidates

        req = _req()
        evs = self._evs()
        cands = build_candidates(req, evs)
        return judge_requirement_with_model(
            req, cands, evs, _StubLLM(payload))

    def test_the_model_path_lands_the_same_tier_as_the_pure_path(self):
        """⚠️ **两条路径落同一个档** ✓ ✓ —— 同口径不变量 ✓ ✓

        变异复现 ✓ ✓ —— 把模型路径的命中数改回「模型采纳集」，
        这条会红 ✓ ✗。
        """
        from app.services.judging import judge_requirement

        req = _req()
        evs = self._evs()
        pure = judge_requirement(req, evs)
        model_path = self._run(self._payload())

        assert model_path.state == pure.state
        assert model_path.score == pure.score
        assert model_path.hit_signal_count == pure.hit_signal_count

    def test_the_models_verdict_and_score_cannot_change_the_tier(self):
        """模型说「简历未证明 / 0 分」也**改不动档位** ✓ ✓"""
        base = self._run(self._payload())
        other = self._run(self._payload(
            evidence=[{"ev_code": "E01", "counts": False,
                       "hit_signals": [], "why": "技能栏列过"}],
            reasoning="没有能证明本条的经历",
            verdict="简历未证明", score=None,
        ))

        assert base.state == other.state
        assert base.score == other.score
        assert base.hit_signal_count == other.hit_signal_count

    def test_the_models_signal_list_cannot_change_the_tier(self):
        """模型报 1 项与报 3 项 ⇒ 落档**必须一样** ✓ ✓"""
        few = self._run(self._payload(evidence=[
            {"ev_code": "E01", "counts": True,
             "hit_signals": ["Java"], "why": "用过"}]))
        many = self._run(self._payload(evidence=[
            {"ev_code": "E01", "counts": True,
             "hit_signals": ["Java", "Spring", "MySQL"], "why": "用过"}]))

        assert few.state == many.state
        assert few.score == many.score
        assert few.hit_signal_count == many.hit_signal_count

    def test_the_models_disagreement_is_still_visible(self):
        """⚠️ **模型的意见不许消失** ✓ ✓ ——
        它进轨迹、进文案（「模型推理：…」）✓ ✓
        —— 用户看得见模型在想什么，只是它**不再决定分数** ✓ ✓。
        """
        out = self._run(self._payload(
            evidence=[{"ev_code": "E01", "counts": False,
                       "hit_signals": [], "why": "技能栏列过"}],
            reasoning="没有能证明本条的经历",
            verdict="简历未证明", score=None,
        ))
        trace = out.search_trace or {}
        assert trace["accepted"] == []
        assert trace["model_verdict"] == "简历未证明"
        assert trace["agreed"] is False
        assert "模型推理" in out.reason
        # **档位仍是候选集算的那个** ✓ ✓
        assert out.state != "简历未证明"
