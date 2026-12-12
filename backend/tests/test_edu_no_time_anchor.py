"""学历/学位/专业类要求**不适用时效锚点**（开关 `EDU_NO_TIME_ANCHOR`）✓ ✓

## 这组用例在锁什么 ✓ ✓

**一条真缺陷**：锚定表里「近 3 年内使用过」是**技术/能力**的时效 ✓ ✓
⇒ ⇒ 「本科及以上学历」的证据是「2014.09–2018.06 XX 大学 软件工程 本科」
⇒ ⇒ 毕业 8 年 ⇒ `all_before_5y` ⇒ `is_stale` ⇒ **s=1** ⚠️⚠️
⇒ ⇒ **学历永不过期，却按时效扣了分** ⇒ ⇒
「门槛判通过、矩阵判部分满足」**两处显示打架** ✓ ✓

⇒ ⇒ 实测（`exp/caliber_probe.py` 变体 h，50 组锚定集）：
改 46 条（3.8%）⇒ **出分组 19/50 不变** ⇒ **19 个出分组全部抬高，平均 +3.48**
⇒ ⇒ ⚠️ **它不改善档位一致率**（0.368 → 0.368）⇒ ⇒ **它是「该修」，不是「修了门槛 1 就达标」** ✓ ✓

⇒ ⇒ 详见 `docs/V3.1-判定层缺陷清单.md` §3.3 / §3.4 ✓ ✓

## ✅ 开关**默认开**（2026-12-12 主理人拍板 B1 =「开（认修）」）✓ ✓

⇒ ⇒ 2026-12-04 起先以默认关落地（基线一位不动）⇒ ⇒ 拍板后翻默认 ⇒ ⇒ **修复生效** ✓ ✓
⇒ ⇒ 所以「默认行为」这一条锁的是**开着的状态** ⇒ ⇒ **默认关着 = 缺陷回归** ✗✗
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings  # noqa: E402
from app.services.anchors import (  # noqa: E402
    AcceptedEvidence,
    compute_anchors,
    is_edu_like_requirement,
)
from app.services.evidence import EvidenceBlock  # noqa: E402
from app.services.structuring import StructuredRequirement  # noqa: E402


def _req(text="本科及以上学历", signals=None, capability=None):
    return StructuredRequirement(
        req_code="R01",
        text=text,
        level="must",
        paragraph="要求段",
        wording="必须",
        count=1,
        signals=signals if signals is not None else ["本科"],
        capability=capability,
        rubric={},
    )


def _edu_evidence():
    """2014–2018 的学历 ⇒ 全部来自 5 年前 ⇒ `all_before_5y` ⇒ stale ✓ ✓"""
    return AcceptedEvidence(
        EvidenceBlock(
            ev_code="E16",
            raw_quote="2014.09 - 2018.06  XX 大学  软件工程  本科",
            source="教育经历",
            time_range={"start_year": 2014, "end_year": 2018,
                        "recent_3y": False, "stale_3_to_5y": False,
                        "all_before_5y": True},
            role="参与", action="", tech="",
            scale=None, result_quant=None,
            span={"start": 0, "end": 10}, confidence="high", verified=1,
        ),
        ["本科"],
    )


def _tech_evidence():
    """3–5 年前用过 Java ⇒ `stale_3_to_5y` ✓ ✓"""
    return AcceptedEvidence(
        EvidenceBlock(
            ev_code="E02",
            raw_quote="使用 Java 开发订单系统",
            source="工作经历",
            time_range={"start_year": 2019, "end_year": 2022,
                        "recent_3y": False, "stale_3_to_5y": True,
                        "all_before_5y": False},
            role="参与", action="", tech="",
            scale=None, result_quant=None,
            span={"start": 0, "end": 10}, confidence="high", verified=1,
        ),
        ["Java"],
    )


class TestEduLikeDetection:
    """「学历类」的判据本身 ✓ ✓"""

    def test_edu_keywords_recognized(self):
        for text in ("本科及以上学历", "计算机相关专业", "全日制本科",
                     "硕士学位", "大专及以上"):
            assert is_edu_like_requirement(_req(text=text)), text

    def test_tech_requirements_not_edu(self):
        for text in ("精通 Java", "熟悉 MySQL 性能优化",
                     "具备 3 年以上后端开发经验"):
            assert not is_edu_like_requirement(_req(text=text)), text

    def test_ability_wording_not_misjudged_as_edu(self):
        """⚠️ 「专业能力」**不该**被当成学历类 ✓ ✓。

        ⇒ 「专业」**不单列** ⇒ ⇒ 只认固定搭配（「相关专业」「专业背景」）✓ ✓
        ⇒ ⇒ 判错的后果是：技术要求被放过时效锚点 ⇒ 白送分 ⚠️
        """
        assert not is_edu_like_requirement(_req(text="具备专业的数据分析能力"))


class TestSwitchDefaultOn:
    """✅ **默认开**（拍板 B1）⇒ **学历不再被时效扣分** ✓ ✓"""

    def test_default_is_on(self):
        assert settings.EDU_NO_TIME_ANCHOR is True

    def test_default_behaviour_fixed(self):
        """默认关着 = 缺陷回归 ⇒ 锁住 ✓ ✓（学历证据 ⇒ 不 stale、无时间信息）"""
        facts = compute_anchors(_req(), [_edu_evidence()], "参与")
        assert facts.is_stale is False
        assert facts.has_time_info is False
        assert facts.hit_signal_count == 1


class TestSwitchOff:
    """开关关掉 = 旧行为（时效照扣）⇒ 留一条锁着，防止哪天想回退时忘了旧行为长什么样 ✓ ✓"""

    def _disable(self, monkeypatch):
        monkeypatch.setattr(settings, "EDU_NO_TIME_ANCHOR", False)

    def test_off_behaviour_is_legacy(self, monkeypatch):
        self._disable(monkeypatch)
        facts = compute_anchors(_req(), [_edu_evidence()], "参与")
        assert facts.is_stale is True
        assert facts.has_time_info is True
        assert facts.hit_signal_count == 1


class TestSwitchOn:
    """开关打开后的行为 ✓ ✓"""

    def _enable(self, monkeypatch):
        monkeypatch.setattr(settings, "EDU_NO_TIME_ANCHOR", True)

    def test_edu_requirement_ignores_time_anchor(self, monkeypatch):
        self._enable(monkeypatch)
        facts = compute_anchors(_req(), [_edu_evidence()], "参与")
        assert facts.is_stale is False
        assert facts.any_3_to_5 is False
        assert facts.has_time_info is False
        assert facts.hit_signal_count == 1

    def test_tech_requirement_still_obeys_time_anchor(self, monkeypatch):
        """⚠️ **技术要求不能被放过** ⇒ ⇒ 只对学历类生效 ✓ ✓"""
        self._enable(monkeypatch)
        facts = compute_anchors(
            _req(text="精通 Java", signals=["Java"]),
            [_tech_evidence()], "参与",
        )
        assert facts.any_3_to_5 is True
        assert facts.has_time_info is True
