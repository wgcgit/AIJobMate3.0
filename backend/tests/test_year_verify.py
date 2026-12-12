"""parse_min_years：从要求文本抽「N 年以上」的 N。抽不到返回 None。"""
from app.services.year_verify import parse_min_years


def test_arabic_years_above():
    assert parse_min_years("3年以上 Java 开发经验") == 3


def test_at_least_wording():
    assert parse_min_years("至少五年后端经验") == 5


def test_chinese_numeral():
    assert parse_min_years("具有二年以上运维经验") == 2


def test_plain_range_is_not_channel_shape():
    assert parse_min_years("3-5 年经验") is None


def test_no_years_returns_none():
    assert parse_min_years("熟悉 Kafka 消息队列") is None


def test_one_year_counts():
    assert parse_min_years("1年以上实习经验优先") == 1


"""aggregate_work_years：工作经历块的并集年限（跨段重叠去重）。"""
from dataclasses import dataclass
from typing import Dict, Optional

from app.services.year_verify import aggregate_work_years


@dataclass
class FakeBlock:
    source: str = ""
    time_range: Optional[Dict] = None


def _blk(source, start=None, end=None):
    tr = {"start_year": start, "end_year": end} if start is not None else None
    return FakeBlock(source=source, time_range=tr)


def test_overlapping_spans_merge():
    blocks = [_blk("工作经历", 2018, 2021), _blk("工作经历", 2020, 2023)]
    r = aggregate_work_years(blocks)
    assert r["union_years"] == 6          # 2018..2023 日历覆盖
    assert r["intervals"] == [[2018, 2023]]


def test_adjacent_years_are_continuous():
    blocks = [_blk("工作经历", 2018, 2020), _blk("工作经历", 2021, 2022)]
    assert aggregate_work_years(blocks)["union_years"] == 5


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
