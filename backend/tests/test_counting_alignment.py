"""计数分组在两条对齐分支上的口径 —— 终审 I-1

**这里测的是那句话是不是真的：「口径只有一份，命中集合各有来源」。**

两条对齐分支：

| 分支 | 细项 `aspects` 从哪来 | 身份写法 `identity` 从哪来 |
|---|---|---|
| 对齐成功 | 词表条目的 `required_signals` | 标签名 + 同义词 |
| 对齐不上 | 要求原文派生的短语 | 能力名 |

**命中集合来源不同是事实，计数规则不同就是 bug** ——
所以这两条分支必须**同构**：门槛信号不是细项、能力名归身份不归细项。

另外两条：

- **空词表**（`index=None` 或空索引）分支以前**不写 `search_trace`**，
  于是读不到计数分组 → 静默退回旧口径（命中数 = |命中|）——
  同一份简历，词表有没有 seed，分数不一样。
- **旧口径兜底不许再静默** —— 退回旧口径时要留一条可观测的痕迹。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.anchors import (  # noqa: E402
    extract_counting_groups,
    count_hit_signals,
)
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402

# 计数口径的痕迹键 —— 与 `anchors.COUNTING_BASIS_KEY` 必须是同一个字符串。
# 这里写字面量而不是 import，是为了让这些用例在**缺陷还在**的代码上
# 也能跑起来（那时 `anchors` 里还没有这个常量）。
_BASIS_KEY = "counting_basis"
_BASIS_VOCAB = "vocab_groups"
_BASIS_DERIVED = "derived_groups"
_BASIS_LEGACY = "legacy_flat_count"


def _ev(quote="使用 Java 与 Spring Cloud 开发订单系统", code="E01"):
    return EvidenceBlock(
        ev_code=code, raw_quote=quote, source="工作经历",
        time_range={"start_year": 2024, "end_year": 2025, "recent_3y": True,
                    "stale_3_to_5y": False, "all_before_5y": False},
        role="主导", action="", tech="", scale=None, result_quant=None,
        span={"start": 0, "end": 10}, confidence="high", verified=1,
    )


def _req(text="熟悉 Java 与 java 开发", capability=None, gate_rule=None,
         is_gate=False, search_trace=None, signals=None):
    return StructuredRequirement(
        req_code="R01", text=text, level="core",
        paragraph="要求段", wording="优先", count=1,
        capability=capability, is_gate=is_gate, gate_rule=gate_rule,
        rubric={}, search_trace=search_trace, signals=signals or [],
    )


class TestEmptyVocabularyStillCarriesTheGroups:
    """I-1(a) —— 空词表分支**不许静默退回旧口径**。

    场景：部署到没跑过 seed 的机器（或 seed 失败）→ `load_index` 返回空索引 →
    对齐走空词表分支 → 以前这个分支**不写 `search_trace`** →
    判定层读不到分组 → `count_hit_signals` 退回 `len(hit_signals)`
    —— 正是 Task 12 花三轮修掉的旧口径。
    """

    def test_empty_index_writes_the_counting_groups(self):
        """空索引分支也要把计数分组带下来。"""
        from app.services.alignment import align_requirements

        req = _req()
        align_requirements([req], None)
        groups = extract_counting_groups(req)
        assert groups is not None, "空词表分支没有写计数分组"
        assert groups["aspects"], "派生信号应当作为细项带下来"
        assert isinstance(req.search_trace, dict)

    def test_empty_index_keeps_the_new_counting_rule(self):
        """空词表下**不许**退回旧口径 —— 同一种写法的两种拼写只算一项。

        「Java」与「java」归一化后是同一个词 → 算 1 项 → 部分满足/2；
        旧口径数成 2 项 → 满足/4。
        """
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = _req(text="熟悉 Java 与 java 开发")
        align_requirements([req], None)
        out = judge_requirement(req, [_ev("使用 Java 开发订单系统")])
        assert out.hit_signal_count == 1
        assert out.state == "部分满足"
        assert out.score == 2

    def test_the_legacy_fallback_is_visible_in_the_trace(self):
        """读不到分组时退回旧口径 —— 但**必须留痕**。

        老数据（没对齐过的要求）读不到分组是正常的，不能崩；
        但也不能**静默** —— 否则「这次没走新口径」在轨迹里看不见。
        """
        from app.services.judging import judge_requirement

        req = _req(text="熟悉 Java 与 java 开发",
                   signals=["Java", "java"],
                   search_trace={"query": "熟悉 Java 与 java 开发"})
        out = judge_requirement(req, [_ev("使用 Java 开发订单系统")])
        assert isinstance(out.search_trace, dict)
        assert out.search_trace.get(_BASIS_KEY) == _BASIS_LEGACY, (
            "退回旧口径时没有留痕：", out.search_trace)

    def test_the_vocabulary_counting_is_recorded_too(self):
        """走了新口径时也要记一笔 —— 轨迹里能看出「这次按哪套数」。

        ⚠️ **断言改了**（终审复审 I-1a 的一半修）：空词表分支的细项
        是**要求原文派生的短语**，不是词表的 `required_signals` ——
        所以口径名必须是 `derived_groups`。
        以前这里断言 `vocab_groups`，那是**一个假的口径名**：
        排障的人打开轨迹看到「按词表分组数」，而那次压根没用词表。
        """
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = _req(text="熟悉 Java 与 java 开发")
        align_requirements([req], None)
        out = judge_requirement(req, [_ev("使用 Java 开发订单系统")])
        assert out.search_trace.get(_BASIS_KEY) == _BASIS_DERIVED, (
            "空词表分支的细项是派生短语，口径名不该写成词表口径：",
            out.search_trace)

    def test_the_basis_key_lives_in_anchors(self):
        """痕迹键名住在 `anchors` 里（判定内核只有一份实现）。"""
        from app.services import anchors

        assert getattr(anchors, "COUNTING_BASIS_KEY", None) == _BASIS_KEY


class TestTheSourceOfTheCountingBatch:
    """**批次来源要标出来**（终审复审 I-1a 的一半修 / N-3）。

    计数**规则**只有一份（同一个 `count_hit_signals`），
    但两条对齐分支的**细项批次不是同一批**：

    | 分支 | 细项 | 偏松还是偏严 |
    |---|---|---|
    | 挂靠到词表 | 词表条目的 `required_signals` | 基准 |
    | 挂靠不上 | 要求原文派生的短语 | **偏松**（与简历原句字面重合度高，命中更多） |

    → 同一条要求、同一段证据，走不同分支**会差一档**。
    → 所以「走的是哪一批」必须**看得见**，不许靠猜。
    """

    @staticmethod
    def _matching_index():
        from app.services.vocabulary import TagEntry, VocabularyIndex

        return VocabularyIndex([
            TagEntry(id=7, name="后端开发", family_id="后端开发",
                     required_signals=["接口开发", "服务端实现"],
                     synonyms=["backend"]),
        ])

    @staticmethod
    def _empty_index():
        from app.services.vocabulary import TagEntry, VocabularyIndex

        return VocabularyIndex([
            TagEntry(id=8, name="视觉设计", family_id="设计",
                     required_signals=["视觉稿"], synonyms=[]),
        ])

    def test_the_aligned_branch_marks_the_vocabulary_source(self):
        from app.services.alignment import align_requirements

        req = _req(text="后端开发")
        align_requirements([req], self._matching_index())
        raw = (req.search_trace or {}).get("counting_groups")
        assert isinstance(raw, dict)
        assert raw.get("source") == "vocab", raw
        assert req.search_trace.get(_BASIS_KEY) == _BASIS_VOCAB

    def test_the_fallback_branch_marks_the_derived_source(self):
        """挂靠不上时用的也是派生短语 —— 必须标成 `derived`。"""
        from app.services.alignment import align_requirements

        req = _req(text="后端开发")
        align_requirements([req], self._empty_index())
        raw = (req.search_trace or {}).get("counting_groups")
        assert isinstance(raw, dict)
        assert raw.get("source") == "derived", raw
        assert req.search_trace.get(_BASIS_KEY) == _BASIS_DERIVED

    def test_the_source_is_written_next_to_the_groups(self):
        """来源与分组写在**同一个地方** —— 判定层不许靠「有没有分组」去猜。"""
        from app.services import anchors

        assert hasattr(anchors, "COUNTING_SOURCE_KEY")
        assert hasattr(anchors, "COUNTING_BASIS_DERIVED")


class TestTheUnprovenItemsAlsoCarryTheBasis:
    """**「简历未证明」的项也要留痕**（终审复审 M-F）。

    实测过这份快照的 21 条里，8 条全是「简历未证明」——
    而它们**一条都没记下「本次按哪套口径数」**：
    判定层在未证明分支**提前返回**，没走到 `compute_anchors`，
    于是 `mark_counting_basis` 压根没被调用。
    """

    def test_an_unproven_aligned_item_carries_the_basis(self):
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = _req(text="熟悉 Java 与 java 开发")
        align_requirements([req], None)
        # 简历里没有对应证据 → 落「简历未证明」
        out = judge_requirement(req, [_ev("负责供应链运营与流程梳理")])
        assert out.state == "简历未证明"
        assert isinstance(out.search_trace, dict)
        assert out.search_trace.get(_BASIS_KEY), out.search_trace

    def test_an_unproven_item_in_the_empty_vocabulary_branch_carries_the_basis(self):
        from app.services.alignment import align_requirements
        from app.services.judging import judge_requirement

        req = _req(text="熟悉 Java 与 java 开发")
        align_requirements([req], None)
        out = judge_requirement(req, [_ev("负责供应链运营与流程梳理")])
        assert out.state == "简历未证明"
        assert out.search_trace.get(_BASIS_KEY) == _BASIS_DERIVED


class TestBothBranchesCountTheSameWay:
    """I-1(b) —— 对齐成功与对齐不上，**计数规则必须同构**。

    缺陷：未对齐分支把门槛信号当细项、把能力名当细项，
    于是同一条要求、同一段证据，挂靠到词表就掉一档。
    """

    GATE_SIGNAL = "三年以上互联网后端开发经验"
    CAPABILITY = "后端开发"

    @staticmethod
    def _requirement():
        # 原文里的派生信号**就是门槛信号本身** ——
        # 这样「门槛信号被当成细项」这件事在分组里看得见。
        return _req(
            text="三年以上互联网后端开发经验",
            capability="后端开发",
            is_gate=True,
            gate_rule={"required_signals": ["三年以上互联网后端开发经验"],
                       "negative_signals": []},
        )

    @staticmethod
    def _matching_index():
        from app.services.vocabulary import TagEntry, VocabularyIndex

        return VocabularyIndex([
            TagEntry(id=7, name="后端开发", family_id="后端开发",
                     required_signals=["接口开发", "服务端实现"],
                     synonyms=["backend"]),
        ])

    @staticmethod
    def _empty_index():
        from app.services.vocabulary import TagEntry, VocabularyIndex

        return VocabularyIndex([
            TagEntry(id=8, name="视觉设计", family_id="设计",
                     required_signals=["视觉稿"], synonyms=[]),
        ])

    def _groups(self, index):
        from app.services.alignment import align_requirements

        req = self._requirement()
        align_requirements([req], index)
        groups = extract_counting_groups(req)
        assert groups is not None
        return groups

    def test_the_capability_goes_to_identity_not_to_aspects(self):
        """能力名归**身份**，不归细项 —— 两条分支都这样。"""
        aligned = self._groups(self._matching_index())
        unaligned = self._groups(self._empty_index())

        assert self.CAPABILITY in aligned["identity"]
        assert self.CAPABILITY in unaligned["identity"]
        assert self.CAPABILITY not in unaligned["aspects"]

    def test_gate_signals_are_not_aspects(self):
        """门槛信号**不是证据细项** —— 两条分支都这样。

        门槛的正向信号照样参与匹配（信号全集一个字都不改），
        但不参与「命中了几项证据信号」的计数 ——
        门槛的状态由门槛三态判定说了算。
        """
        aligned = self._groups(self._matching_index())
        unaligned = self._groups(self._empty_index())

        assert self.GATE_SIGNAL not in aligned["aspects"]
        assert self.GATE_SIGNAL not in unaligned["aspects"]

    @pytest.mark.parametrize("hits", [
        [],
        ["后端开发"],
        ["三年以上互联网后端开发经验"],
        ["后端开发", "三年以上互联网后端开发经验"],
    ])
    def test_the_two_branches_count_the_same_hit_set_the_same_way(self, hits):
        """**同构的判据**：同一个命中集合，两条分支数出来的项数必须一样。

        命中集合的来源可以不同（那是事实），
        但「怎么数」必须一样（那是口径）。
        """
        aligned = self._groups(self._matching_index())
        unaligned = self._groups(self._empty_index())

        assert count_hit_signals(hits, aligned) == count_hit_signals(hits, unaligned)

    def test_a_gate_signal_alone_counts_zero_in_both_branches(self):
        """只命中门槛信号 → 两边都是 0 项（门槛信号不算证据细项）。"""
        aligned = self._groups(self._matching_index())
        unaligned = self._groups(self._empty_index())

        assert count_hit_signals([self.GATE_SIGNAL], aligned) == 0
        assert count_hit_signals([self.GATE_SIGNAL], unaligned) == 0

    def test_the_capability_alone_counts_one_in_both_branches(self):
        """只命中能力名 → 两边都是 1 项（身份写法合成一项）。"""
        aligned = self._groups(self._matching_index())
        unaligned = self._groups(self._empty_index())

        assert count_hit_signals([self.CAPABILITY], aligned) == 1
        assert count_hit_signals([self.CAPABILITY], unaligned) == 1
