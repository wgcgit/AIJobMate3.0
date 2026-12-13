"""波 3 备料脚本的纯函数校验 ✓ ✓

## 守什么 ✓ ✓

1. **识别规则**：标签侧/文本侧各扫得出软素质、放得过工艺假阳性 ✓ ✓
2. **候选补丁**：A/B/C 三个候选在锚定表上的落档行为**只在补丁里**、
   且行为与决策包描述逐条一致 ✓ ✓ —— 生产锚定表**一行不动** ✓ ✓
3. **补丁可还原**：进出 `patched_judging` 后 `judging` 模块逐位复原 ✓ ✓
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "exp")):
    if p not in sys.path:
        sys.path.insert(0, p)

from exp.measure_wave3_candidates import (  # noqa: E402
    SOFT_TAG_EXCLUDE,
    is_soft_by_text,
    make_patches,
    outcome_rank,
    patched_judging,
    soft_tag_ids,
)
from app.services.anchors import (  # noqa: E402
    AcceptedEvidence,
    AnchorFacts,
    apply_anchor_table,
    compute_anchors,
)
from app.services.evidence import EvidenceBlock  # noqa: E402


class _FakeEntry:
    def __init__(self, tid: int, name: str):
        self.id = tid
        self.name = name


class TestIdentifyRules:
    """识别规则两案 ✓ ✓"""

    def test_soft_tag_ids_scan_and_exclude(self):
        """(a) 标签侧：软素质词命中、工艺撞词剔除、技术标签不中 ✓ ✓"""
        index = type("Idx", (), {"entries": [
            _FakeEntry(440, "跨部门沟通协作"),
            _FakeEntry(482, "抗压能力"),
            _FakeEntry(358, "责任心"),
            _FakeEntry(769, "设计协作工具"),       # 撞词 → 剔除
            _FakeEntry(688, "产品市场协同PMF"),    # 撞词 → 剔除
            _FakeEntry(7, "MySQL数据库开发"),       # 技术标签 → 不中
            _FakeEntry(20, "SQL性能优化"),          # 技术标签 → 不中
        ]})()
        ids = soft_tag_ids(index)
        assert ids == {440, 482, 358}
        assert "设计协作工具" in SOFT_TAG_EXCLUDE

    def test_is_soft_by_text(self):
        """(b) 文本侧：软素质要求命中；技术要求与走查里那条例外不命中 ✓ ✓"""
        assert is_soft_by_text("具备跨团队协作能力")
        assert is_soft_by_text("抗压能力强")
        assert is_soft_by_text("具备产品意识")
        assert not is_soft_by_text("负责订单系统后端开发")
        # ⚠️ 已知例外（决策包写明）：走查第 47 条「熟悉面试评估方法」
        # 按文本更近 HR 业务技能（面试甄选），两案都不圈它 ✓ ✓
        assert not is_soft_by_text("熟悉面试评估方法")


def _facts(**kw) -> AnchorFacts:
    base = dict(
        hit_signals=["协作"], role="参与", is_recent=False, is_stale=True,
        any_3_to_5=False, has_time_info=True, has_quant=False, scale_ok=False,
        counting_groups=None,
    )
    base.update(kw)
    return AnchorFacts(**base)


def _stub_ca(facts: AnchorFacts):
    """桩 `compute_anchors` —— 直接给 facts，跳过真实锚点计算 ✓ ✓"""
    return lambda req, accepted, role: facts


class TestCandidateA:
    """A 近期豁免：命中 1 且 s=1 → s=2 ✓ ✓"""

    def test_flips_stale_single_hit(self):
        _ca, aat_a = make_patches("A", compute_anchors, apply_anchor_table)
        assert aat_a is not None
        stale = _facts()  # 命中 1、全部证据 5 年前 → 现状 s=1
        assert apply_anchor_table(stale) == ("部分满足", 1)
        assert aat_a(stale) == ("部分满足", 2)

    def test_keeps_zero_hits_and_recent(self):
        _ca, aat_a = make_patches("A", compute_anchors, apply_anchor_table)
        zero = _facts(hit_signals=[])  # 命中 0 → 现状 s=1，A 不碰
        assert apply_anchor_table(zero) == ("部分满足", 1)
        assert aat_a(zero) == ("部分满足", 1)
        recent = _facts(is_stale=False, is_recent=True)  # 命中 1 近期 → 现状 s=2
        assert apply_anchor_table(recent) == ("部分满足", 2)
        assert aat_a(recent) == ("部分满足", 2)


class TestCandidateB:
    """B 窗口 3→5 年：`is_stale` 按**真 5 年边界**重算（其余锚点事实不动）✓ ✓"""

    def _ev(self, code: str, end_year):
        tr = None if end_year is None else {"start_year": end_year - 2,
                                            "end_year": end_year}
        return AcceptedEvidence(
            evidence=EvidenceBlock(ev_code=code, raw_quote=code,
                                   time_range=tr),
            hit_signals=["协作"],
        )

    def test_3to5y_band_no_longer_swallowed_by_is_stale(self):
        """整池 3–5 年（end∈[2021,2023)）⇒ 现状被 is_stale 抢进 s=1；B 重算回 s=2 ✓ ✓"""
        _ca, aat_b = make_patches("B", compute_anchors, apply_anchor_table)
        assert aat_b is None  # B 只动锚点事实，不动落档表

        def fake_ca(req, accepted, role):
            # 桩：现状 compute_anchors 对这种池子给出 is_stale=True
            return _facts(is_stale=True, any_3_to_5=True, has_time_info=True)

        ca_b2, _ = make_patches("B", fake_ca, apply_anchor_table)
        acc = [self._ev("E01", 2022)]
        out = ca_b2(None, acc, "参与")
        assert out.is_stale is False           # end 2022 ≥ 2021 ⇒ 不算「全部 5 年前」
        assert out.any_3_to_5 is True          # 其余事实不动
        assert out.is_recent is False
        assert apply_anchor_table(out) == ("部分满足", 2)  # 走 any_3_to_5 → s=2

    def test_beyond_5y_stays_stale(self):
        """end < 2021（真 5 年外）照旧过期 → s=1（这是 A、B 的分界）✓ ✓"""
        def fake_ca(req, accepted, role):
            return _facts(is_stale=True, has_time_info=True)

        ca_b, _ = make_patches("B", fake_ca, apply_anchor_table)
        acc = [self._ev("E01", 2020)]
        out = ca_b(None, acc, "参与")
        assert out.is_stale is True
        assert apply_anchor_table(out) == ("部分满足", 1)

    def test_no_time_evidence_keeps_conservative(self):
        """没写时间的证据 ⇒ 不算「全部来自 5 年前」（与现状同款保守）✓ ✓"""
        def fake_ca(req, accepted, role):
            return _facts(is_stale=True, has_time_info=True)

        ca_b, _ = make_patches("B", fake_ca, apply_anchor_table)
        out = ca_b(None, [self._ev("E01", None)], "参与")
        assert out.is_stale is False
        mixed = ca_b(None, [self._ev("E01", 2022), self._ev("E02", None)], "参与")
        assert mixed.is_stale is False


class TestCandidateC:
    """C 命中证据无时间不惩罚 ✓ ✓"""

    def test_flips_only_when_stamp_false(self):
        _ca, aat_c = make_patches("C", compute_anchors, apply_anchor_table)
        facts = _facts(is_stale=False)  # 命中 1、同池旧行连坐 → 现状 s=1
        assert apply_anchor_table(facts) == ("部分满足", 1)
        facts.w3_hit_has_time = False
        assert aat_c(facts) == ("部分满足", 2)
        facts2 = _facts(is_stale=False)
        facts2.w3_hit_has_time = True  # 命中的证据带时间 → 现状口径不动
        assert aat_c(facts2) == ("部分满足", 1)
        facts3 = _facts(is_stale=False)  # 没盖章（防御性默认 True）→ 不翻
        assert aat_c(facts3) == ("部分满足", 1)

    def _ev(self, code: str, tr, hit: bool) -> AcceptedEvidence:
        return AcceptedEvidence(
            evidence=EvidenceBlock(ev_code=code, raw_quote=code, time_range=tr),
            hit_signals=(["协作"] if hit else []),
        )

    def test_stamp_computed_from_hit_evidences(self):
        """盖章只看**命中**的证据带没带时间（同池未命中的旧行不算）✓ ✓"""
        facts = _facts(is_stale=False)
        ca_c, _ = make_patches("C", _stub_ca(facts), apply_anchor_table)
        # 命中证据无时间 + 同池旧行（未命中）→ 盖章 False
        # （旧行夹具给全旗形：end 2019 < now-5=2021 ⇒ all_before_5y=True，
        #   Task A 语义下从显式 end_year 推导，不留无年份的裸旗）。
        acc = [self._ev("E01", None, True),
               self._ev("E02", {"start_year": 2017, "end_year": 2019,
                                "recent_3y": False, "stale_3_to_5y": False,
                                "all_before_5y": True}, False)]
        out = ca_c(None, acc, "参与")
        assert out.w3_hit_has_time is False
        # 命中证据带时间 → 盖章 True
        out2 = ca_c(None, [self._ev("E01", {"recent_3y": True}, True)], "参与")
        assert out2.w3_hit_has_time is True


class TestPatchReentrant:
    """补丁可还原：进出 patched_judging 后 judging 模块逐位复原 ✓ ✓"""

    def test_reentrant(self):
        import app.services.judging as jm
        before = (jm.compute_anchors, jm.apply_anchor_table)
        with patched_judging("A"):
            during = (jm.compute_anchors, jm.apply_anchor_table)
            assert during != before
        assert (jm.compute_anchors, jm.apply_anchor_table) == before


class TestOutcomeRank:
    """名次可比：满足一律高于部分满足 ✓ ✓"""

    def test_rank_order(self):
        assert outcome_rank("简历未证明", None) == 0
        assert outcome_rank("部分满足", 1) < outcome_rank("部分满足", 2)
        assert outcome_rank("部分满足", 3) < outcome_rank("满足", 3)
        assert outcome_rank("满足", 4) < outcome_rank("满足", 5)

    def test_rank_matches_anchor_table_states(self):
        facts = _facts(hit_signals=["协作", "沟通"], role="参与",
                       is_stale=False, is_recent=True, has_time_info=True)
        assert apply_anchor_table(facts) == ("满足", 3)  # 参与命中≥2 近期 → 3
        assert outcome_rank(*apply_anchor_table(facts)) == 13
