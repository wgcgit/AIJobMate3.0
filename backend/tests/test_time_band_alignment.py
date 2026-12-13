"""Task A —— `all_before_5y` 名实对齐（真 5 年边界），PRD「3–5 年前 → s=2」格复活

## 修什么（docs/superpowers/plans/2026-12-13-v32-正确性内容批.md §2 Task A）

**名实不符**：旗子叫「全部来自 5 年前」，实际边界却是 3 年
（旧 `evidence.py`：`all_before_5y = end < now - 3`）⇒
`anchors.compute_anchors` 的 `is_stale`（全体 accepted 的 `all(stale_flags)`）
把整池 3–5 年带的证据抢进 s=1，
PRD 五档表 s=2 的「命中 ≥2 但使用时间在 3–5 年前」对非软素质类是死的；
波 3 只给软素质类开了真 5 年窗（`SOFT_SKILL_STALE_WINDOW_YEARS=5` 特例分支）。

**修法 = 让值追上名字**：两处边界 3 改 5（`detect_time_range` 与
`_enrich_time_range`）；`recent_3y`（3 年）与 `stale_3_to_5y`（[now-5, now-3)）
**一律不动**。

## 修后语义（PRD §五档锚定表应自然成立，不动 apply_anchor_table 的分支结构）

- 全部证据 end < now-5 → is_stale → s=1（PRD「全部证据来自 5 年前」）
- 3–5 年带（部分或全部，且无更近期）→ is_stale=False → any_3_to_5 → s=2（死格复活）
- 有 recent 证据 → recent_ok → 满足档分支不受影响
- 无时间信息 / 学历豁免（EDU_NO_TIME_ANCHOR）/ 命中=0 → 分支次序与现状一致
  （回归钉子分别在 test_judging.py `TestUnknownTimeIsNotStale`、
  test_edu_no_time_anchor.py、test_anchors.py `test_s1_zero_hits` —— 保持不动）
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.anchors import (  # noqa: E402
    AcceptedEvidence,
    apply_anchor_table,
    compute_anchors,
)
from app.services.evidence import (  # noqa: E402
    EvidenceBlock,
    _enrich_time_range,
    detect_time_range,
)
from app.services.structuring import StructuredRequirement  # noqa: E402

NOW = 2026  # 与生产 now_year 默认同款


def _req():
    """普通技术要求 —— 非学历类、不挂软素质标签（Task A 动的是一般路径）。"""
    return StructuredRequirement(
        req_code="R01", text="熟悉 Java 开发", level="core",
        paragraph="要求段", wording="优先", count=1,
        signals=["Java", "Spring"], rubric={},
    )


def _acc(code, end_year, role="主导"):
    """按生产旗形（Task A 语义）从显式 end_year 手算时间区间。"""
    tr = None
    if end_year is not None:
        tr = {
            "start_year": end_year - 2, "end_year": end_year,
            "recent_3y": end_year >= NOW - 3,
            "stale_3_to_5y": (NOW - 5) <= end_year < (NOW - 3),
            "all_before_5y": end_year < NOW - 5,
        }
    quote = "使用 Java 与 Spring Cloud 开发订单系统"
    return AcceptedEvidence(
        EvidenceBlock(ev_code=code, raw_quote=quote, source="工作经历",
                      time_range=tr, role=role),
        ["Java"] if code == "E01" else ["Spring"],
    )


class TestEvidenceFlagBoundary:
    """旗边界在 evidence.py 本体上钉死：`all_before_5y = end < now-5` ✓

    ⚠️ 用例走 `_enrich_time_range`（模型给了 start/end 的生产主路径 ——
    anchors 吃的就是它补齐的旗）。
    `detect_time_range`（纯 quote 回退路径）的直接用例见下方
    `TestDetectTimeRangeQuoteFallback`（Task A2 修 `_YEAR` 捕获组缺陷后补上）。
    """

    def _enrich(self, start, end):
        return _enrich_time_range({"start_year": start, "end_year": end},
                                  f"{start} - {end} 使用 Java", now_year=NOW)

    def test_end_2022_is_3to5_band_not_all_before_5y(self):
        """end=2022（3–5 年带）⇒ all_before_5y=False 且 stale_3_to_5y=True。"""
        merged = self._enrich(2019, 2022)
        assert merged["all_before_5y"] is False
        assert merged["stale_3_to_5y"] is True
        assert merged["recent_3y"] is False

    def test_end_2020_is_all_before_5y(self):
        """end=2020（真 5 年外）⇒ all_before_5y=True。"""
        merged = self._enrich(2018, 2020)
        assert merged["all_before_5y"] is True
        assert merged["stale_3_to_5y"] is False

    def test_end_2024_is_recent(self):
        """end=2024 ⇒ recent_3y=True（3 年旗不动）。"""
        merged = self._enrich(2022, 2024)
        assert merged["recent_3y"] is True
        assert merged["all_before_5y"] is False
        assert merged["stale_3_to_5y"] is False

    def test_boundary_year_2021_belongs_to_the_3to5_band(self):
        """边界年本身：end=2021 ⇒ 不算「5 年前」（2021 不 < 2021），算 3–5 年带。"""
        merged = self._enrich(2019, 2021)
        assert merged["all_before_5y"] is False
        assert merged["stale_3_to_5y"] is True

    def test_enrich_overwrites_model_given_flags_with_true_5y_boundary(self):
        """模型自带的旗（可能照旧口径手填）被生产公式覆盖 —— 值以公式为准。"""
        merged = _enrich_time_range(
            {"start_year": 2019, "end_year": 2022,
             "recent_3y": False, "stale_3_to_5y": False, "all_before_5y": True},
            "2019 - 2022 使用 Java", now_year=NOW)
        assert merged["all_before_5y"] is False
        assert merged["stale_3_to_5y"] is True


class TestAnchorTable35BandRevives:
    """PRD s=2「命中 ≥2 但使用时间在 3–5 年前」对一般路径复活 ✓"""

    def test_dominant_two_hits_all_in_3to5_band_is_partial_2(self):
        """命中 ≥2 + 主导、证据全部落在 3–5 年带 ⇒ 部分满足/2（修前被抢进 s=1）。"""
        facts = compute_anchors(_req(), [_acc("E01", 2022), _acc("E02", 2021)],
                                "主导")
        assert facts.is_stale is False
        assert facts.any_3_to_5 is True
        assert facts.is_recent is False
        assert facts.hit_signal_count == 2
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_all_evidence_before_5y_stays_s1(self):
        """全部证据 end < 2021 ⇒ is_stale ⇒ s=1（PRD「全部证据来自 5 年前」）。"""
        facts = compute_anchors(_req(), [_acc("E01", 2020), _acc("E02", 2019)],
                                "主导")
        assert facts.is_stale is True
        assert apply_anchor_table(facts) == ("部分满足", 1)

    def test_mixed_3to5_band_and_before5y_no_recent_lands_s2(self):
        """混合池（带 + 5 年外，无 recent）⇒ 非全体 stale ⇒ any_3_to_5 ⇒ s=2
        （修前旧 3 年边界下全体旗 True 被抢进 s=1 —— 预期翻转类，钉死；
        PRD s=1 要求「全部」证据来自 5 年前，混合池不满足该条件）。"""
        facts = compute_anchors(_req(), [_acc("E01", 2022), _acc("E02", 2019)],
                                "主导")
        assert facts.is_stale is False
        assert facts.any_3_to_5 is True
        assert facts.is_recent is False
        assert apply_anchor_table(facts) == ("部分满足", 2)

    def test_mixed_recent_and_3to5_keeps_satisfied_band(self):
        """混合（有 recent 有 3–5y）⇒ recent_ok ⇒ 满足档照旧（4，无量化）。"""
        facts = compute_anchors(_req(), [_acc("E01", 2025), _acc("E02", 2022)],
                                "主导")
        assert facts.is_recent is True
        assert facts.is_stale is False
        assert facts.any_3_to_5 is True
        assert apply_anchor_table(facts) == ("满足", 4)

    def test_single_3to5_hit_is_partial_2(self):
        """命中 1 + 3–5 年带 ⇒ s=2（any_3_to_5 分支先于 n==1 分支，次序不动）。"""
        facts = compute_anchors(_req(), [_acc("E01", 2022)], "主导")
        assert apply_anchor_table(facts) == ("部分满足", 2)


class TestDetectTimeRangeQuoteFallback:
    """Task A2 —— `_YEAR` 捕获组缺陷：quote 回退路径的「假年」

    修前 `_YEAR = (19|20)\\d{2}` 带捕获组 ⇒ `findall` 回的是**捕获串**
    "19"/"20" 而不是整匹配 ⇒ `detect_time_range`（模型没给 time_range 时的
    回退路径）上：
    - 含 ≥2 个年份的 quote：years=[19,20,…] ⇒ start/end 恒 19/20
      ⇒ end 恒 < 2021 ⇒ all_before_5y=True ⇒ is_stale ⇒ **s=1 假杀**；
    - 单年份 quote：len(years)==1 ⇒ end 回退 now_year ⇒ **假近期**（但那个
      回退本身是「自 X 年起=至今」的既有设计选择，见下方单年份用例）。
    修法 = 正则加**非捕获组** `(?:19|20)`（同时保护今后任何 findall/search
    调用点取到整匹配）；年份数值正确性在本类逐钉。
    """

    def test_multi_year_quote_gets_real_years(self):
        """「2015.03 - 2019.06」⇒ start=2015 / end=2019（修前恒 19/20）。"""
        tr = detect_time_range("2015.03 - 2019.06 负责订单系统", now_year=NOW)
        assert tr is not None
        assert tr["start_year"] == 2015
        assert tr["end_year"] == 2019

    def test_mixed_19xx_20xx_gets_whole_years_and_true_flags(self):
        """「1999 - 2024」⇒ start=1999 / end=2024，旗按真年算
        （修前 19/20 ⇒ 恒判「全部来自 5 年前」⇒ is_stale 假杀进 s=1）。"""
        tr = detect_time_range("1999 - 2024 负责核心交易系统", now_year=NOW)
        assert tr is not None
        assert tr["start_year"] == 1999
        assert tr["end_year"] == 2024
        assert tr["all_before_5y"] is False
        assert tr["recent_3y"] is True

    def test_range_with_zhijin_ends_at_now(self):
        """「2018 - 至今」⇒ end=now_year（至今语义，年份取到 2018 不是 20）。"""
        tr = detect_time_range("2018 - 至今 负责支付网关", now_year=NOW)
        assert tr is not None
        assert tr["start_year"] == 2018
        assert tr["end_year"] == NOW
        assert tr["recent_3y"] is True

    def test_single_year_quote_falls_back_to_now_year_by_design(self):
        """单年份「自 2018 年起」⇒ end=now_year（「自 X 年起=至今」语义）——
        **既有设计选择，Task A2 不改**；本钉只钉「start 是 2018 不是 20」
        与该回退行为本身。"""
        tr = detect_time_range("自 2018 年起负责 Java 服务", now_year=NOW)
        assert tr is not None
        assert tr["start_year"] == 2018
        assert tr["end_year"] == NOW
        assert tr["recent_3y"] is True

    def test_19xx_year_is_parsed_whole(self):
        """19xx 年份取整（1998 不是 19）：单年份 ⇒ end 回退 now_year（设计选择）。"""
        tr = detect_time_range("1998 年出生", now_year=NOW)
        assert tr is not None
        assert tr["start_year"] == 1998
        assert tr["end_year"] == NOW
