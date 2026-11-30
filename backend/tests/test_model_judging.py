"""逐项判定的模型层 —— 解析与结构校验

**这里测的是「模型说了什么之后，系统信什么」。**

模型是外部输入：它可能给坏 JSON、可能引用不存在的证据、
可能报一个原文里根本没有的信号。
每一道校验都要能单独触发，否则「模型偶尔胡说」会变成
「系统偶尔胡说」—— 而用户分不出这两者。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.model_judging import (  # noqa: E402
    ModelEvidence,
    ModelJudgement,
    build_judge_prompt,
    parse_judge_response,
)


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

    def test_non_integer_score_raises(self):
        with pytest.raises(ValueError):
            parse_judge_response({
                "evidence": [], "reasoning": "x",
                "verdict": "满足", "score": "很高",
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


class TestBuildJudgePrompt:
    """提示词里给模型的信号，必须与纯计算路径同一份。"""

    def test_prompt_lists_the_whole_signal_universe(self):
        """门槛信号与能力名也要列进去。

        校验那一步映射回的是 `effective_signals(requirement)`。
        提示词若只列 `requirement.signals`，模型就看不到门槛信号与能力名 ——
        模型路径能命中的信号比纯计算路径少，
        「模型判的」和「降级判的」命中数就会不同：那不是降级，是换了一套口径。
        """
        from app.services.judging import effective_signals
        from app.services.structuring import StructuredRequirement

        req = StructuredRequirement(
            req_code="R03",
            text="本科及以上学历，熟悉 Java 后端开发",
            level="P1",
            paragraph="要求段",
            wording="熟悉 Java 后端开发",
            is_gate=True,
            gate_rule={"required_signals": ["本科及以上"]},
            capability="后端开发",
            signals=["Java"],
        )
        prompt = build_judge_prompt(req, [])

        for signal in effective_signals(req):
            assert signal in prompt, f"提示词里少了信号 {signal}"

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
