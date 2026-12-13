"""year_verify 单元测试（波 2 Task 1–3）

- `parse_min_years`：从要求文本抽「N 年以上」的 N，抽不到返回 None
- `aggregate_work_years`：工作经历块的并集年限（跨段重叠去重）
- `related_union_years` / `year_channel_probe` / `verdict_from_years`：
  年限通道的相关并集、观测行与裁决（五类各 ≥2 例）
"""
from dataclasses import dataclass
from typing import Dict, Optional

import pytest

from app.services.year_verify import (  # noqa: F401
    aggregate_work_years,
    parse_min_years,
    related_union_years,
    verdict_from_years,
    year_channel_probe,
)


@dataclass
class FakeBlock:
    """聚合器与通道共用的块 —— 只带它们读的字段（鸭子类型兼容 EvidenceBlock）。"""
    source: str = ""
    time_range: Optional[Dict] = None
    ev_code: str = ""
    role: Optional[str] = None
    result_quant: Optional[str] = None
    scale: Optional[Dict] = None


def _blk(source, start=None, end=None):
    tr = {"start_year": start, "end_year": end} if start is not None else None
    return FakeBlock(source=source, time_range=tr)


def _ev(source="工作经历", start=None, end=None, code="", role=None, quant=None):
    tr = {"start_year": start, "end_year": end} if start is not None else None
    return FakeBlock(source=source, time_range=tr, ev_code=code,
                     role=role, result_quant=quant)


def _verdict(text, blocks, flags=None):
    if flags is None:
        flags = [False] * len(blocks)
    return verdict_from_years(text, blocks, flags, role_of=lambda b: b.role)


# ---------------------------------------------------------------- parse_min_years


def test_arabic_years_above():
    assert parse_min_years("3年以上 Java 开发经验") == 3


def test_at_least_wording():
    assert parse_min_years("至少五年后端经验") == 5


def test_chinese_numeral():
    assert parse_min_years("具有二年以上运维经验") == 2


def test_plain_range_is_not_channel_shape():
    assert parse_min_years("3-5 年经验") is None


def test_range_with_above_takes_lower_bound():
    """抽取灰形状裁定（波 2.5 Task 1，主理人推荐口径）：「N-M 年以上」是
    通道形状，**取下界 N**（保守 —— 不按上界抬高门槛，2026-12-13 前
    正则落在「M 年以上」上抽到上界，等于替 JD 加码）。"""
    assert parse_min_years("3-5年以上") == 3
    assert parse_min_years("具备 3-5 年以上经验") == 3
    assert parse_min_years("2-3年及以上") == 2


def test_plain_range_without_above_stays_none():
    """区间不带「以上」依旧不是通道形状（既有钉子不动）。"""
    assert parse_min_years("3-5 年经验") is None
    assert parse_min_years("2-3年后端经验") is None


def test_obscure_chinese_number_stays_none():
    """「两三年以上」维持 None（波 2.5 Task 1 观察项：模糊数词「两三」
    现口径抽不出整数就不接管，宁缺勿滥；要动它属新口径决策）。"""
    assert parse_min_years("两三年以上") is None


def test_no_years_returns_none():
    assert parse_min_years("熟悉 Kafka 消息队列") is None


def test_one_year_counts():
    assert parse_min_years("1年以上实习经验优先") == 1


# ---------------------------------------------------------------- aggregate_work_years


def test_overlapping_spans_merge():
    blocks = [_blk("工作经历", 2018, 2021), _blk("工作经历", 2020, 2023)]
    r = aggregate_work_years(blocks)
    assert r["union_years"] == 6          # 2018..2023 日历覆盖
    assert r["intervals"] == [[2018, 2023]]


def test_adjacent_years_are_continuous():
    blocks = [_blk("工作经历", 2018, 2020), _blk("工作经历", 2021, 2022)]
    r = aggregate_work_years(blocks)
    assert r["union_years"] == 5
    # 波 2 Task 2 审查补的断言：相邻合并后是一段 2018–2022
    assert r["intervals"] == [[2018, 2022]]


def test_gap_stays_split():
    blocks = [_blk("工作经历", 2015, 2016), _blk("工作经历", 2021, 2022)]
    r = aggregate_work_years(blocks)
    assert r["union_years"] == 4
    assert r["intervals"] == [[2015, 2016], [2021, 2022]]


def test_non_work_source_excluded():
    blocks = [_blk("项目经验", 2018, 2024), _blk("工作经历", 2020, 2021)]
    r = aggregate_work_years(blocks)
    assert r["union_years"] == 2          # 只有工作经历那段
    assert r["blocks_dated"] == 1 and r["blocks_total"] == 1


def test_missing_time_ratio_full_when_no_dated_blocks():
    blocks = [_blk("工作经历"), _blk("工作经历", 2020, 2021)]
    r = aggregate_work_years(blocks)
    assert r["blocks_dated"] == 1 and r["blocks_total"] == 2
    assert r["missing_ratio"] == 0.5


def test_empty_population_missing_ratio_is_one():
    r = aggregate_work_years([_blk("专业技能")])
    assert r["missing_ratio"] == 1.0 and r["union_years"] == 0


# ---------------------------------------------------------------- 年限通道裁决
# 五类各 ≥2 例：年限充足 / 不足附差值 / 缺数据守卫 / 跨段重叠并集 /
# 相关年限 60% 过滤与完全不沾。


class TestVerdictSatisfied:
    def test_total_years_sufficient_related_strong(self):
        blocks = [
            _ev(start=2018, end=2024, code="E01", role="参与"),
            _ev(start=2020, end=2024, code="E02", role="参与"),
        ]
        v = _verdict("5 年以上后端经验", blocks, flags=[True, True])
        assert v is not None
        assert v["state"] == "满足"
        assert v["score"] == 3                      # 参与的现行满足行
        assert "达到要求的 5 年" in v["reason"]
        assert "E01" in v["reason"] and "E02" in v["reason"]
        assert v["cited_ev"] == ["E01", "E02"]
        assert v["year_verify_basis"]["union_years"] == 7

    def test_lead_with_quant_scores_five(self):
        blocks = [_ev(start=2018, end=2024, code="E03", role="主导",
                      quant="支撑日均 500 万请求")]
        v = _verdict("3 年以上经验", blocks, flags=[True])
        assert v["state"] == "满足"
        assert v["score"] == 5                      # 主导 + 有量化的现行满足行

    def test_lead_without_quant_scores_four(self):
        blocks = [_ev(start=2018, end=2024, code="E04", role="主导")]
        v = _verdict("3 年以上经验", blocks, flags=[True])
        assert v["state"] == "满足" and v["score"] == 4

    def test_unproven_when_nothing_related_even_if_total_sufficient(self):
        """R==0 ⇒ 未证明，**总年限够也不救** —— spec 保守版「完全不沾 ⇒ 未证明」
        对整个通道生效（波 2 Task 4.5 修正：旧版只在 U<N 时才杀，
        实测放跑了 6 条跨域假满足）。"""
        blocks = [
            _ev(start=2018, end=2022, code="E05", role="参与"),
            _ev(source="专业技能", code="E06"),
        ]
        v = _verdict("3 年以上经验", blocks, flags=[False, True])
        assert v is not None
        assert v["state"] == "简历未证明"
        assert v["score"] is None
        assert "达到要求的 3 年" in v["reason"]      # 够年限这事照实说
        assert "没有一段工作经历命中本条要求信号" in v["reason"]


class TestVerdictPartialWithGap:
    def test_partial_two_with_gap(self):
        """U<N 且相关年限 ≥ 六成线 ⇒ 部分满足 s=2，reason 附差值。"""
        blocks = [_ev(start=2018, end=2021, code="E08", role="参与")]
        v = _verdict("5 年以上经验", blocks, flags=[True])
        assert v is not None
        assert v["state"] == "部分满足"
        assert v["score"] == 2
        assert "差 1 年" in v["reason"]
        assert "差 1 年" in v["missing_points"]

    def test_partial_one_when_related_below_line(self):
        """U<N 且 0 < R < 六成线 ⇒ 部分满足 s=1（那一档上降一档）。"""
        blocks = [_ev(start=2023, end=2024, code="E09", role="参与")]
        # N=5：U=2，T=3；R=2 < 3 ⇒ s=1
        v = _verdict("5 年以上经验", blocks, flags=[True])
        assert v["state"] == "部分满足"
        assert v["score"] == 1
        assert "差 3 年" in v["reason"]
        assert "仅 2 年" in v["reason"]


class TestVerdictGuardFallsBack:
    def test_none_without_work_blocks(self):
        blocks = [_ev(source="项目经验", start=2018, end=2024, code="E10")]
        assert _verdict("3 年以上经验", blocks, flags=[True]) is None

    def test_none_when_time_missing_over_half(self):
        blocks = [
            _ev(start=2018, end=2024, code="E11"),
            _ev(code="E12"),                        # 无时间
            _ev(code="E13"),                        # 无时间
        ]
        assert _verdict("3 年以上经验", blocks) is None

    def test_missing_ratio_inside_band_still_takes_over(self):
        """missing_ratio ∈ (0.05, 0.5] 通道**照常接管**。

        波 2 Task 3 修复轮补的钉子：审查者把守卫阈值 0.5 突变成 0.05
        后 46 条通道用例全绿 —— 说明这条带里没有退回/接管的任何断言。
        3 块里 1 块无日期（ratio=1/3≈0.33 ≤ 0.5）⇒ 不退回，照常裁决。
        """
        blocks = [
            _ev(start=2018, end=2024, code="E11a", role="主导",
                quant="支撑日均 500 万请求"),
            _ev(start=2020, end=2024, code="E11b", role="参与"),
            _ev(code="E11c"),                       # 无时间（ratio=1/3）
        ]
        v = _verdict("5 年以上经验", blocks, flags=[True, True, False])
        assert v is not None                        # 阈值 0.05 会把这里杀成 None
        assert v["state"] == "满足"
        assert v["year_verify_basis"]["blocks_total"] == 3
        assert v["year_verify_basis"]["blocks_dated"] == 2

    def test_none_for_non_channel_text(self):
        blocks = [_ev(start=2018, end=2024, code="E14")]
        assert _verdict("熟悉 Kafka 消息队列", blocks, flags=[True]) is None

    def test_none_when_all_bystander(self):
        """全场旁观 —— 锚定表没有旁观的满足行，通道不发明新规则。"""
        blocks = [_ev(start=2018, end=2024, code="E15", role="旁观")]
        assert _verdict("3 年以上经验", blocks, flags=[True]) is None


class TestVerdictSpanUnion:
    def test_overlapping_spans_satisfy(self):
        blocks = [
            _ev(start=2018, end=2021, code="E16", role="参与"),
            _ev(start=2020, end=2023, code="E17", role="参与"),
        ]
        v = _verdict("5 年以上经验", blocks, flags=[True, True])
        assert v is not None
        assert v["state"] == "满足"                 # 并集 2018..2023 = 6 年
        assert v["year_verify_basis"]["union_years"] == 6

    def test_gap_spans_partial_with_gap(self):
        blocks = [
            _ev(start=2015, end=2016, code="E18", role="参与"),
            _ev(start=2021, end=2022, code="E19", role="参与"),
        ]
        v = _verdict("6 年以上经验", blocks, flags=[True, True])
        assert v is not None
        assert v["state"] == "部分满足"
        assert v["score"] == 2                      # U=4，R=4 ≥ ceil(3.6)=4
        assert "差 2 年" in v["reason"]


class TestVerdictRelatedFilter:
    def test_downgraded_when_related_below_sixty_percent(self):
        """U≥N 但 0 < R < 六成线 ⇒ 在总年限档位上降一档。"""
        blocks = [
            _ev(start=2018, end=2024, code="E20", role="参与"),
            _ev(start=2023, end=2024, code="E21", role="主导"),
        ]
        # N=5（T=3）：U=7，相关=主导那条 2023–2024 ⇒ R=2 < 3
        v = _verdict("5 年以上经验", blocks, flags=[False, True])
        assert v is not None
        assert v["state"] == "满足"
        assert v["score"] == 3                      # 主导 4 → 降一档
        assert "降一档" in v["reason"]
        assert v["year_verify_basis"]["downgraded"] is True

    def test_cross_tier_downgrade_lands_on_partial_two(self):
        """跨档钉住（修复轮 Minor③）：满足档 3 → 部分满足 2 的降档路径。"""
        blocks = [
            _ev(start=2018, end=2024, code="E20a", role="参与"),
            _ev(start=2023, end=2024, code="E20b", role="参与"),
        ]
        # N=5（T=3）：U=7 ≥ 5，相关仅 2023–2024 ⇒ R=2 < 3；
        # 角色取相关块最高者 = 参与 ⇒ 基档 3（满足）⇒ 降一档 = 2（部分满足）
        v = _verdict("5 年以上经验", blocks, flags=[False, True])
        assert v is not None
        assert v["state"] == "部分满足"
        assert v["score"] == 2
        assert v["year_verify_basis"]["downgraded"] is True
        assert "降一档" in v["reason"]

    def test_not_downgraded_at_exact_threshold(self):
        """R 恰好到线（R == ceil(0.6N)）不降档。"""
        blocks = [
            _ev(start=2018, end=2024, code="E22", role="参与"),
            _ev(start=2022, end=2024, code="E23", role="参与"),
        ]
        # N=5（T=3）：U=7，相关=2022–2024 ⇒ R=3 == 线
        v = _verdict("5 年以上经验", blocks, flags=[False, True])
        assert v["state"] == "满足" and v["score"] == 3
        assert v["year_verify_basis"]["downgraded"] is False
        assert "降一档" not in v["reason"]

    def test_unproven_when_nothing_related_and_total_insufficient(self):
        """U<N 且 R==0 ⇒ 简历未证明（杀假满足的一档），reason 说真话。"""
        blocks = [_ev(start=2018, end=2020, code="E24", role="参与")]
        v = _verdict("5 年以上经验", blocks, flags=[False])
        assert v is not None
        assert v["state"] == "简历未证明"
        assert v["score"] is None
        assert "不足要求的 5 年" in v["reason"]
        assert "没有命中本条要求信号的工作经历" in v["reason"]
        # 未证明不引用 —— 与现行 _unproven_outcome 同款
        assert v["cited_ev"] == []
        for banned in ("你不具备", "缺失该能力", "能力不足", "未达到要求", "不可投"):
            assert banned not in v["reason"]

    def test_unproven_branch_table_is_self_consistent(self):
        """分支表自洽钉（波 2 Task 4.5）：R 与 U 的五个格子互不重叠。

        R==0 ⇒ 未证明（U 够不够都一样）；U≥N 时 R≥T 满足、0<R<T 降一档；
        U<N 时 R≥T 部分/2、0<R<T 部分/1。同一批块换 N 扫过去：
        U = 2016..2017 ∪ 2020..2024 = 7，R = 2016..2017 = 2。
        """
        blocks = [
            _ev(start=2020, end=2024, code="E24a", role="参与"),
            _ev(start=2016, end=2017, code="E24b", role="参与"),
        ]
        v3 = _verdict("3 年以上经验", blocks, flags=[False, True])
        assert (v3["state"], v3["score"]) == ("满足", 3)          # T=2，R=2 到线不降
        assert v3["year_verify_basis"]["downgraded"] is False
        v5 = _verdict("5 年以上经验", blocks, flags=[False, True])
        assert (v5["state"], v5["score"]) == ("部分满足", 2)       # U≥N，T=3，R=2<T ⇒ 降一档
        assert v5["year_verify_basis"]["downgraded"] is True
        v9 = _verdict("9 年以上经验", blocks, flags=[False, True])
        assert (v9["state"], v9["score"]) == ("部分满足", 1)       # U=7<9，T=6，R=2<T
        v0 = _verdict("9 年以上经验", blocks, flags=[False, False])
        assert (v0["state"], v0["score"]) == ("简历未证明", None)  # R==0，U 够不够都杀


# ---------------------------------------------------------------- related_union_years
# （计划 Task 2 Interfaces 列了、Task 2 没建的等价物）


def test_related_union_years_is_same_style_union():
    blocks = [
        _ev(start=2018, end=2021, code="E25"),
        _ev(start=2020, end=2023, code="E26"),
        _ev(source="项目经验", start=2015, end=2024, code="E27"),
    ]
    # 相关 = 前两条工作块；项目经验即便在场也不算工作年限
    assert related_union_years(blocks[:2]) == 6
    assert related_union_years(blocks) == 6
    assert related_union_years([]) == 0


# ---------------------------------------------------------------- year_channel_probe


def test_probe_row_shape_and_numbers():
    blocks = [
        _ev(start=2018, end=2021, code="E28", role="参与"),
        _ev(start=2020, end=2023, code="E29", role="参与"),
        _ev(code="E30"),                            # 工作块但无时间
        _ev(source="专业技能", code="E31"),          # 不进人群
    ]
    row = year_channel_probe("5 年以上经验", blocks, [True, True, False, True])
    assert set(row) == {"n", "union_years", "related_years",
                        "blocks_dated", "blocks_total"}
    assert row["n"] == 5
    assert row["union_years"] == 6                  # 2018..2023
    assert row["related_years"] == 6
    assert row["blocks_dated"] == 2 and row["blocks_total"] == 3


def test_probe_rejects_misaligned_flags():
    with pytest.raises(ValueError):
        year_channel_probe("3 年以上经验", [_ev(start=2018, end=2020)], [True, False])
