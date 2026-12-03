"""门槛（学历/专业这类硬性条件）的正向信号怎么写 ✓ ✓

## 为什么单开一个测试 ✓ ✓

判定包（`exp/packs/判定包_20261203.md`）里翻出来的**真缺陷** ✓ ✓：

> R16「本科及以上学历」判成**「简历未提及」** ⚠️ ——
> 简历明明写着「本科毕业于某大学 计算机科学与技术专业」⚠️。

**根因**：结构化阶段把门槛的 `required_signals` 填成了
**「本科学历或以上」** —— 那是**改写过的整句**，简历里查不到 ⇒
`hit_signals` 永远命中不了 ⇒ **门槛永远判「未提及」** ⚠️
⇒ **等于把学历门槛作废了** ✓ ✗。

⇒ 修法在**源头**：提示词要求「写简历里会原样出现的词」（提示词版本 `v2`）✓ ✓。
⇒ 这个测试钉住两件事 ✓ ✓：
1. **行为**：可检索的词 ⇒ 门槛能判「通过」✓ ✓
2. **提示词**：不许再教模型写整句 ✓ ✓
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.judging import judge_gate  # noqa: E402
from app.services.structuring import (  # noqa: E402
    STRUCTURING_PROMPT_VERSION,
    StructuredRequirement,
)


def _req(gate_rule):
    return StructuredRequirement(
        req_code="R16",
        text="本科及以上学历",
        level="must",
        paragraph="要求段",
        wording="必须",
        is_gate=True,
        gate_rule=gate_rule,
        rubric={},
        substitutes=[],
    )


def _ev(quote, source="教育背景"):
    from app.services.evidence import EvidenceBlock
    return EvidenceBlock(
        ev_code="E01",
        raw_quote=quote,
        source=source,
        time_range=None,
        role="参与",
        action=None,
        tech=None,
        scale=None,
        result_quant=None,
        confidence="high",
    )


class TestGateSignalMatching:
    """门槛信号能命中 ✓ ✓"""

    def test_matchable_token_passes(self):
        """写成简历里会出现的词 ⇒ 门槛判「通过」✓ ✓"""
        req = _req({"required_signals": ["本科", "学士", "硕士"],
                    "min_scale": None, "bypassable": True})
        state, reason = judge_gate(req, [_ev("本科毕业于某大学 计算机科学与技术专业。")])
        assert state == "通过", f"应判通过，实际 {state}（{reason}）"

    def test_majority_of_candidates_is_fine(self):
        """多个候选词 ⇒ 任一命中就算命中 ✓ ✓"""
        req = _req({"required_signals": ["电子信息", "软件工程", "计算机"],
                    "min_scale": None, "bypassable": True})
        state, _ = judge_gate(req, [_ev("软件工程专业本科毕业")])
        assert state == "通过"

    def test_whole_sentence_style_signal_finds_nothing(self):
        """**改写过的整句查不到** ⇒ 这就是那个缺陷的机理 ✓ ✓

        ⚠️ **这条断言不是「期望缺陷存在」** ✓ ✓ ——
        它把**缺陷的机理**钉住 ⇒ 谁把 `hit_signals` 改成「整句里含词就算命中」，
        这条会红 ⇒ 提醒他：**别用放宽匹配来糊这个洞** ✓ ✓
        （放宽 ⇒ 「高中学历」也会命中「学历」⇒ 假通过 ✓ ✗）。
        """
        req = _req({"required_signals": ["本科学历或以上"],
                    "min_scale": None, "bypassable": True})
        state, _ = judge_gate(req, [_ev("本科毕业于某大学 计算机科学与技术专业。")])
        assert state == "未提及"

    def test_no_evidence_is_not_mentioned(self):
        req = _req({"required_signals": ["本科"], "min_scale": None,
                    "bypassable": True})
        state, _ = judge_gate(req, [])
        assert state == "未提及"

    def test_negative_signal_blocks(self):
        """负向信号 ⇒ 「不通过」✓ ✓（这条不受正向信号写法影响）✓ ✓"""
        req = _req({"required_signals": ["本科"], "negative_signals": ["非全日制"],
                    "min_scale": None, "bypassable": True})
        state, _ = judge_gate(req, [_ev("自考本科（非全日制）")])
        assert state == "不通过"


class TestStructuringPrompt:
    """提示词不许再教模型写整句 ✓ ✓"""

    def test_prompt_version_bumped(self):
        """版本必须 ≥ v2** ✓ ✓

        ⚠️ 不 bump ⇒ 旧要求集继续被缓存 ⇒ **提示词改了等于没改** ✓ ✗。
        """
        assert STRUCTURING_PROMPT_VERSION == "v2"

    def test_prompt_asks_for_matchable_words(self):
        """提示词里必须有「简历里会原样出现的词」这条要求 ✓ ✓"""
        from app.services.structuring import build_structuring_prompt
        prompt = build_structuring_prompt("JD 正文")
        assert "原样出现" in prompt
        assert "不要写成整句" in prompt
        # 得给例子，否则模型不知道要写成什么样 ✓ ✓
        assert "本科" in prompt


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
