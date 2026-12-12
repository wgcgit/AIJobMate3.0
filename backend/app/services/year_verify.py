"""年限验真通道（波 2）。

spec: docs/superpowers/specs/2026-12-12-v32-判定质量波-design.md §3。
注意：StructuredRequirement.count 是要求文本在 JD 的出现次数（喂权重），
不是年限 N —— 本通道自己从 requirement.text 抽「N 年以上」的 N。
"""
import re
from typing import Dict, Optional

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


def aggregate_work_years(
    blocks,
    work_sources=("工作经历",),
) -> Dict:
    """工作经历块的并集年限（跨段重叠去重，日历年覆盖口径）。

    口径裁定（控制器拍）：
    - 并集长度按**日历年覆盖**：区间合并后 Σ(end − start + 1)；
      相邻区间（start ≤ 前一 end + 1）视为连续合并
      （2018–2020 与 2021–2022 合成 2018–2022）。
      理由：确定性、单调；`end − start` 会把单段同年经历算成 0 年（荒谬），
      `+1` 口径对「≥N 年」判断略偏宽，由相关年限 60% 过滤兜住假阳性。
    - missing_ratio 分母 = source ∈ work_sources 的块总数（通道的输入人群）；
      没有任何工作经历块 ⇒ missing_ratio = 1.0。
    - 输入是鸭子类型：只读块的 .source 与 .time_range
      （兼容 EvidenceBlock 形状；time_range 由 detect_time_range 产出）。
    """
    dated = []
    total = 0
    for b in blocks:
        src = getattr(b, "source", "") or ""
        if src not in work_sources:
            continue
        total += 1
        tr = getattr(b, "time_range", None) or {}
        s, e = tr.get("start_year"), tr.get("end_year")
        if s is None or e is None:
            continue
        s_i, e_i = int(s), int(e)
        dated.append((s_i, max(e_i, s_i)))
    if not dated:
        return {"union_years": 0, "intervals": [], "blocks_total": total,
                "blocks_dated": 0, "missing_ratio": 1.0}
    dated.sort()
    merged: list = []
    for s, e in dated:
        if merged and s <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    union = sum(e - s + 1 for s, e in merged)
    return {
        "union_years": union,
        "intervals": [list(iv) for iv in merged],
        "blocks_total": total,
        "blocks_dated": len(dated),
        "missing_ratio": round((total - len(dated)) / total, 4),
    }
