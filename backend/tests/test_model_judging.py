"""逐项判定的模型层 —— 解析与结构校验

**这里测的是「模型说了什么之后，系统信什么」。**

模型是外部输入：它可能给坏 JSON、可能引用不存在的证据、
可能报一个原文里根本没有的信号。

**本文件只测结构校验。** 信号能不能映射回规范写法、
能不能在证据原文里对上、模型判的与纯计算判的对不对账 ——
那是下一层（用 `vocabulary.signal_matches`）的事，不在本层。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.model_judging import (  # noqa: E402
    JUDGE_SCHEMA_HINT,
    JUDGING_SYSTEM,
    ModelEvidence,
    ModelJudgement,
    build_judge_prompt,
    parse_judge_response,
)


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
