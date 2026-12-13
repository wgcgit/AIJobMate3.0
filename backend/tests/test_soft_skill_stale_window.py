"""波 3 口径 B —— 软素质类「近期」窗口 3→5 年（2026-12-13 主理人拍板）✓ ✓

## 这组用例在锁什么 ✓ ✓

**一条口径缝**（决策包 `exp/packs/波3_软素质口径候选_20261213.md` §2）：
`all_before_5y` 这个旗的实际边界是 **3 年**不是 5 年
（`evidence._enrich_time_range`：`all_before_5y = end < now - 3`）
⇒ ⇒ 整池证据都在 3–5 年带的要求会被锚定表第 ① 支（is_stale）**抢进 s=1**，
PRD 表「3–5 年前 → s=2」那一格对这种池子是**死的** ⚠️
⇒ ⇒ 走查（U2）点名「软素质/协作类判得过严」的根因之一 ✓ ✓

**主理人拍板（2026-12-13，波 3 口径 B）**：
**软素质类**按**真 5 年边界**重算 `is_stale`（end < now-5 才算过期）；
`is_recent` / `any_3_to_5` **一律不动** ⇒ n≥2 主导不会因此跳满足档；
**非软素质类行为逐位不变**（钉子在此）✓ ✓

「软素质类」识别 = **标签侧规则**（决策包 §4 规则 (a)）：
对齐标签标准名 ∈ `app/data/soft_skill_tags.json`（62 条 / 37 唯一名，从词表
DB 派生），再用生产的 `is_edu_like_requirement` 防误伤（学历类错挂软标签
仍归 B1 管）✓ ✓

## 实测影响量（50 组锚定集，决策包 §6/§7）✓ ✓

翻 2 条（全升 1→2）：数据分析_04「具备跨团队协作能力」（真）、
市场营销_02「与设计和运营协同」（弱）；未证明 / 出分组 / 双 PRD 四数零变化 ✓ ✓
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services.anchors import (  # noqa: E402
    SOFT_SKILL_TAG_NAMES,
    SOFT_SKILL_TAGS_PATH,
    AcceptedEvidence,
    apply_anchor_table,
    compute_anchors,
    is_soft_skill_requirement,
    load_soft_skill_tag_names,
)
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402

#: 决策包 §10 的 37 个唯一名 —— **钉死**（漂移走 exp/generate_soft_skill_tags.py --check）
PINNED_NAMES = frozenset({
    "HR团队管理", "UI/UX协作能力", "主人翁意识", "产品团队管理",
    "产品运营协同", "保密意识", "团队协作", "团队合作", "团队管理能力",
    "情绪管理", "执行力", "执行力与推动力", "技术团队管理", "抗压能力",
    "数据分析团队管理", "服务意识", "沟通协调能力", "沟通表达能力",
    "测试团队管理", "细节意识", "职业素养", "营销团队管理", "设计团队管理",
    "设计执行力", "设计抗压能力", "责任心", "责任心与ownership",
    "跨团队协作", "跨团队协作沟通", "跨团队协作能力", "跨团队技术协作",
    "跨部门协作", "跨部门沟通协作", "跨部门项目协调", "运营团队管理",
    "远程团队管理", "项目沟通管理",
})


def _req(text="具备跨团队协作能力", tag="跨团队协作", score=0.9,
         signals=None):
    """带对齐轨迹的要求 —— `tag` 是「挂上的那个标签」的标准名。

    `search_trace.candidates[0]` 的形状与 `vocabulary.SearchTrace.to_dict()`
    一致（对齐层写、判定层读 —— 判定层不查库）✓ ✓
    """
    cands = []
    if tag:
        cands.append({"tag_id": 440, "tag_name": tag, "score": score,
                      "match_type": "signal", "matched_on": "协作",
                      "detail": "证据信号命中 1 条：协作",
                      "synonyms_checked": [], "synonym_hits": []})
    return StructuredRequirement(
        req_code="R01", text=text, level="must", paragraph="要求段",
        wording="必须", count=1,
        signals=signals if signals is not None else ["协作"],
        capability=tag, rubric={}, search_trace={"candidates": cands},
    )


def _ev(code, end_year):
    """生产 `_enrich_time_range` 形状的时间区间（边界旗按生产公式算）。"""
    if end_year is None:
        tr = None
    else:
        tr = {
            "start_year": end_year - 2, "end_year": end_year,
            "recent_3y": end_year >= 2023,
            "stale_3_to_5y": 2021 <= end_year < 2023,
            "all_before_5y": end_year < 2023,
        }
    return AcceptedEvidence(
        evidence=EvidenceBlock(ev_code=code, raw_quote=code,
                               source="工作经历", time_range=tr, role="参与"),
        hit_signals=["协作"],
    )


class TestConfigDefault:
    """✅ 默认 5（拍板值）—— 默认 3 = 口径缝回归 ✗✗"""

    def test_default_window_is_5(self):
        assert settings.SOFT_SKILL_STALE_WINDOW_YEARS == 5


class TestSoftIdentification:
    """「软素质类」识别 = 标签侧规则（决策包 §4 规则 (a)）✓ ✓"""

    def test_soft_tag_hit(self):
        assert is_soft_skill_requirement(_req())

    def test_non_soft_tag_miss(self):
        assert not is_soft_skill_requirement(
            _req(text="负责订单系统后端开发", tag="MySQL数据库开发"))

    def test_unaligned_no_candidates(self):
        assert not is_soft_skill_requirement(_req(tag=None))

    def test_zero_score_candidate_not_aligned(self):
        """与 alignment 的「挂上」同口径：top 候选分数 > 0 才算挂上 ✓ ✓"""
        assert not is_soft_skill_requirement(_req(score=0.0))

    def test_edu_like_misalignment_guard(self):
        """⚠️ 防误伤（决策包 §4）：「计算机相关专业」错挂「职业素养」⇒
        学历类仍归 B1 管，不进软素质窗口 ✓ ✓"""
        req = _req(text="计算机相关专业", tag="职业素养")
        assert not is_soft_skill_requirement(req)
        # B1 与口径 B 互斥：学历类走 B1 的「时效旗清零」（has_time_info=False），
        # 不是走软素质窗口重算
        facts = compute_anchors(req, [_ev("E01", 2022)], "参与")
        assert facts.is_stale is False
        assert facts.has_time_info is False


class TestStaleWindow3to5:
    """核心行为：软素质类按真 5 年边界重算 is_stale；其余锚点事实逐位不动 ✓ ✓"""

    def test_soft_3to5_band_no_longer_stale(self):
        """整池 3–5 年（end 2021/2022）：现状被 is_stale 抢进 s=1 ⇒ 口径 B 保 s=2 ✓"""
        for end in (2021, 2022):
            facts = compute_anchors(_req(), [_ev("E01", end)], "参与")
            assert facts.is_stale is False, f"end={end}"
            # ⚠️ 其余锚点事实逐位不动（候选 B 机制：只重算 is_stale）
            assert facts.any_3_to_5 is True, f"end={end}"
            assert facts.is_recent is False, f"end={end}"
            assert facts.has_time_info is True, f"end={end}"
            assert apply_anchor_table(facts) == ("部分满足", 2), f"end={end}"

    def test_soft_beyond_5y_still_stale(self):
        """end < 2021（真 5 年外）照旧过期 → s=1 ✓（A、B 候选的分界）"""
        for end in (2019, 2020):
            facts = compute_anchors(_req(), [_ev("E01", end)], "参与")
            assert facts.is_stale is True, f"end={end}"
            assert apply_anchor_table(facts) == ("部分满足", 1), f"end={end}"

    def test_soft_no_time_evidence_conservative(self):
        """没写时间 ≠ 很久以前（与现状同款保守）✓ ✓"""
        facts = compute_anchors(_req(), [_ev("E01", None)], "参与")
        assert facts.is_stale is False
        mixed = compute_anchors(
            _req(), [_ev("E01", 2022), _ev("E02", None)], "参与")
        assert mixed.is_stale is False

    def test_soft_multi_hit_not_pushed_to_satisfied(self):
        """⚠️ 放水护栏：n≥2 + 3–5 年带 ⇒ 仍「部分满足」（3–5 年前 → s=2），
        不因窗口放宽跳进满足档 ✓ ✓"""
        e1 = _ev("E01", 2022)
        e2 = _ev("E02", 2021)
        e2.hit_signals = ["沟通"]
        facts = compute_anchors(_req(), [e1, e2], "主导")
        assert facts.hit_signal_count == 2
        assert facts.is_stale is False
        assert facts.is_recent is False
        assert apply_anchor_table(facts) == ("部分满足", 2)


class TestNonSoftUnchanged:
    """逐位不变钉子：非软素质类同段证据照旧降档（口径 B 不碰它们）✓ ✓"""

    def test_non_soft_3to5_band_still_stale(self):
        """⚠️ 现状口径缝在非软素质类照旧：end=2022 的旗语是
        `stale_3_to_5y=True` **且** `all_before_5y=True`（实边界 3 年），
        锚定表 `is_stale` 分支先赢 ⇒ s=1 —— 口径 B 不碰它们（逐位钉死）✓ ✓"""
        req = _req(text="负责订单系统后端开发", tag="MySQL数据库开发",
                   signals=["MySQL"])
        facts = compute_anchors(req, [_ev("E01", 2022)], "参与")
        assert facts.is_stale is True
        assert facts.any_3_to_5 is True           # 旗在场，但被 is_stale 分支抢先
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_non_soft_beyond_5y_still_stale(self):
        req = _req(text="负责订单系统后端开发", tag="MySQL数据库开发",
                   signals=["MySQL"])
        facts = compute_anchors(req, [_ev("E01", 2020)], "参与")
        assert facts.is_stale is True
        assert apply_anchor_table(facts) == ("部分满足", 1)


class TestRollback:
    """回滚 = 窗口调回 3 ⇒ 判定短路，逐位回波 3 之前 ✓ ✓"""

    def test_window_3_restores_legacy(self, monkeypatch):
        monkeypatch.setattr(settings, "SOFT_SKILL_STALE_WINDOW_YEARS", 3)
        facts = compute_anchors(_req(), [_ev("E01", 2022)], "参与")
        assert facts.is_stale is True
        assert apply_anchor_table(facts) == ("部分满足", 1)


class TestLandedList:
    """清单载体：`app/data/soft_skill_tags.json` —— 内容钉死 + 缺失即炸 ✓ ✓"""

    def test_pinned_names(self):
        assert SOFT_SKILL_TAG_NAMES == PINNED_NAMES

    def test_process_tags_excluded(self):
        assert not ({"设计协作工具", "产品市场协同PMF", "团队技术分享"}
                    & SOFT_SKILL_TAG_NAMES)

    def test_doc_metadata(self):
        with open(SOFT_SKILL_TAGS_PATH, encoding="utf-8") as f:
            doc = json.load(f)
        assert doc["entry_count"] == 62      # 决策包 §10：同名跨族重复计入
        assert len(doc["names"]) == 37       # 唯一名（运行时匹配键）
        assert set(doc["names"]) == set(PINNED_NAMES)
        assert doc["lexicon"][0] == "协作" and len(doc["lexicon"]) == 16


class TestLoaderFailsLoud:
    """⚠️ 清单文件缺失/损坏 = **启动即炸**，不许静默当空清单 ✓ ✓"""

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(RuntimeError, match="soft_skill_tags"):
            load_soft_skill_tag_names(str(tmp_path / "nope.json"))

    def test_corrupt_json_raises(self, tmp_path):
        p = tmp_path / "soft_skill_tags.json"
        p.write_text("{oops", encoding="utf-8")
        with pytest.raises(RuntimeError):
            load_soft_skill_tag_names(str(p))

    def test_empty_names_raises(self, tmp_path):
        p = tmp_path / "soft_skill_tags.json"
        p.write_text('{"names": [], "entry_count": 0}', encoding="utf-8")
        with pytest.raises(RuntimeError):
            load_soft_skill_tag_names(str(p))
