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
