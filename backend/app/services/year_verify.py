"""年限验真通道（波 2）。

spec: docs/superpowers/specs/2026-12-12-v32-判定质量波-design.md §3。
注意：StructuredRequirement.count 是要求文本在 JD 的出现次数（喂权重），
不是年限 N —— 本通道自己从 requirement.text 抽「N 年以上」的 N。
"""
import re
from typing import Optional

_CN_NUM = {
    "一": 1, "两": 2, "二": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}

# 「N 年以上 / N 年及以上 / 至少 N 年 / N+ 年」——「3-5 年」这种区间不是本通道的形状
_MIN_YEARS = re.compile(
    r"(?:至少\s*)?(?P<n>\d+|[一二两三四五六七八九十]+)\s*年\s*(?:以上|及以上)|"
    r"(?:至少\s*)(?P<n2>\d+|[一二两三四五六七八九十]+)\s*年|"
    r"(?P<n3>\d+)\s*\+\s*年"
)


def _cn_to_int(s: str) -> int:
    if s.isdigit():
        return int(s)
    if s == "十":
        return 10
    if "十" in s:
        left, _, right = s.partition("十")
        ten = _CN_NUM.get(left, 1) * 10
        return ten + (_CN_NUM.get(right, 0) if right else 0)
    return _CN_NUM.get(s, 0)


def parse_min_years(text: str) -> Optional[int]:
    """从要求文本抽「N 年以上」的 N；抽不到或 N<1 返回 None。"""
    if not text:
        return None
    m = _MIN_YEARS.search(text)
    if not m:
        return None
    n = _cn_to_int(m.group("n") or m.group("n2") or m.group("n3") or "")
    return n if n >= 1 else None
