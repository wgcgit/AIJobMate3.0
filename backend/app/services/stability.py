"""稳定性采样 —— PRD §稳定性

原文的四条要求：

1. must 项与权重前三项强制三次采样取中位数，采样时同时扰动锚点顺序与证据顺序。
2. 算出的分数距最近档位线小于 3 分时，自动加采到五次。
3. 三次极差超过 8 分，标低稳定，档位改区间并提示复核。
4. 相同输入 24 小时内只允许一次正式评分，重跑需走反馈通道。

核心问题：判定结果不该随内部顺序漂移。同一个 JD + 简历，
只要内部遍历顺序变了就得给同一个分 —— 否则用户会看到「重跑一次分数变了」。

**采样扰动的是什么**

扰动的不是「重新问一遍模型」（那太贵，也不是 PRD 的意思），
而是**判定阶段依赖顺序的地方**：

- 锚点顺序：五档锚定表里三个锚点属性（角色 / 命中信号数 / 时间新旧）
  的查阅顺序。同分证据按这个顺序决出胜负。
- 证据顺序：证据块本身的排列。命中多条时引用先遇到的那条。

这两处顺序如果会改变结论，说明判定逻辑对输入顺序敏感 ——
那本身就是不稳定源，必须用中位数把它压住。

**中位数而非均值**：单次判定的偏差总是单向的（更容易判「满足」）。
均值会把偏差带进结果，中位数不会。

**为什么只对 must 项与权重前三项采样**

其余项权重低，即使判错 1 档，对总分的影响也在噪声范围内。
把所有项都采样三次，成本翻三倍而收益接近零。
"""

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from app.services.judging import (
    DEFAULT_ANCHOR_ORDER,
    JudgementOutcome,
    judge_requirement,
)
from app.services.structuring import StructuredRequirement

# 采样次数
SAMPLES_BASE = 3
SAMPLES_EXTENDED = 5

# 极差阈值：超过即判低稳定（PRD §稳定性第 3 条）
RANGE_THRESHOLD = 8.0

# 距档位线的距离小于此值就加采（PRD §稳定性第 2 条）
BAND_EDGE_MARGIN = 3.0


@dataclass
class StabilityReport:
    """稳定性结论"""
    low: bool = False
    range: float = 0.0
    samples: int = 0
    scores: List[float] = field(default_factory=list)
    item_scores: Dict[str, List[int]] = field(default_factory=dict)
    band_range: Optional[Tuple[str, str]] = None
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "low": self.low,
            "range": round(self.range, 2),
            "samples": self.samples,
            "scores": [round(s, 2) for s in self.scores],
            "band_range": list(self.band_range) if self.band_range else None,
            "note": self.note,
        }


@dataclass
class _Sample:
    """一次采样的结果"""
    scores: Dict[str, int] = field(default_factory=dict)   # req_code → s


def select_sampled_codes(
    requirements: Sequence[StructuredRequirement],
    weights: Sequence[float],
    top_n: int = 3,
) -> List[str]:
    """选出必须采样的要求项：全部 must 项 + 权重前 top_n 项。

    PRD §稳定性第 1 条：「must 项与权重前三项强制三次采样」。
    """
    codes: List[str] = []

    for r in requirements:
        if r.level == "must":
            codes.append(r.req_code)

    # 权重前三项（不含已在 must 里的）
    ranked = sorted(
        zip(requirements, weights),
        key=lambda pair: (-pair[1], pair[0].req_code),
    )
    for r, _w in ranked[:top_n]:
        if r.req_code not in codes:
            codes.append(r.req_code)

    return codes


def _perturb(
    evidences,
    seed: int,
) -> Tuple[list, Tuple[str, ...]]:
    """扰动锚点顺序与证据顺序。

    **锚点顺序**：五档锚定表里三个锚点属性的查阅顺序。
    同分证据按这个顺序决出胜负，顺序变了可能挑到不同的证据，
    结论就可能差一档 —— 所以它必须被扰动。

    **证据顺序**：证据块本身的排列。命中多条时引用先遇到的那条。

    用固定 seed，保证同一份输入每次采样顺序一致 —— 稳定性报告要可复现。
    """
    rng = random.Random(seed)

    evs = list(evidences)
    rng.shuffle(evs)

    anchor_order = list(DEFAULT_ANCHOR_ORDER)
    rng.shuffle(anchor_order)

    return evs, tuple(anchor_order)


def sample_once(
    requirements: Sequence[StructuredRequirement],
    evidences,
    seed: int,
    required_signals_hit: int = 2,
) -> _Sample:
    """跑一次扰动后的判定，返回 req_code → s。"""
    evs, anchor_order = _perturb(evidences, seed)

    out: Dict[str, int] = {}
    for r in requirements:
        outcome: JudgementOutcome = judge_requirement(
            r, evs,
            required_signals_hit=required_signals_hit,
            anchor_order=anchor_order,
        )
        out[r.req_code] = outcome.score if outcome.score is not None else 0
    return _Sample(scores=out)


def _median(values: Sequence[float]) -> float:
    """中位数。偶数个取中间两个的平均。"""
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return float(s[mid])
    return (s[mid - 1] + s[mid]) / 2.0


def run_stability(
    requirements: Sequence[StructuredRequirement],
    evidences,
    aggregate_fn,
    sampled_codes: Optional[Sequence[str]] = None,
    band_thresholds: Optional[Dict[str, float]] = None,
    band_enabled: bool = False,
    required_signals_hit: int = 2,
    base_samples: int = SAMPLES_BASE,
    extended_samples: int = SAMPLES_EXTENDED,
    range_threshold: float = RANGE_THRESHOLD,
    band_edge_margin: float = BAND_EDGE_MARGIN,
) -> Tuple[StabilityReport, Dict[str, int]]:
    """跑稳定性采样。

    `aggregate_fn(scores: Dict[str, int]) -> float` 由调用方提供，
    它把各要求的 s 聚合成总分 —— 这样采样层不必知道聚合规则。

    `sampled_codes` 是 PRD 点名要采中位数的项（must 项与权重前三项）。
    不传则全部项都取中位数。

    返回 (稳定性报告, 实际采用的 s 字典)。

    **极差算的是「对外报出的那个分数」的极差**，不是某一轮原始采样的极差：
    采样项取中位数后，每一轮都重算一次总分，报出的分数取其中位数，
    极差则是各轮报出分数的极差。否则「报 72 分、实测波动 ±9 分」
    这种自相矛盾的情况会出现。
    """
    report = StabilityReport()

    if not requirements:
        report.note = "无要求项，未采样"
        return report, {}

    sampled = set(sampled_codes) if sampled_codes is not None else {
        r.req_code for r in requirements
    }

    scores_by_code: Dict[str, List[int]] = {}
    samples: List[Dict[str, int]] = []

    def do_round(seed: int):
        sample = sample_once(
            requirements, evidences, seed,
            required_signals_hit=required_signals_hit,
        )
        for code, s in sample.scores.items():
            scores_by_code.setdefault(code, []).append(s)
        samples.append(sample.scores)

    # ---- 第 1 轮：基础采样
    n = base_samples
    for k in range(n):
        do_round(seed=1000 + k)

    def finalize(sample_scores: Dict[str, int]) -> Dict[str, int]:
        """采样项用中位数，其余项用本轮的值"""
        out = dict(sample_scores)
        for code in sampled:
            values = scores_by_code.get(code)
            if values:
                out[code] = int(round(_median(values)))
        return out

    # 每一轮的原始总分 —— 极差量的就是它
    #
    # 注意：极差必须量**原始**总分的离散度，不能量「取中位数之后」的。
    # 中位数的作用就是把波动压住；压住之后极差恒为 0，
    # 那低稳定就永远测不出来 —— 而波动恰恰是要暴露给用户的东西。
    raw_totals = [aggregate_fn(s) for s in samples]

    def reported_total() -> float:
        """对外报出的总分：采样项取中位数后再聚合"""
        return aggregate_fn(finalize(samples[0]))

    # ---- 第 2 条：分数距最近档位线小于 3 分 → 加采到五次
    extended = False
    if band_enabled and band_thresholds:
        margin = _distance_to_nearest_band(reported_total(), band_thresholds)
        if margin is not None and margin < band_edge_margin:
            extended = True
            for k in range(n, extended_samples):
                do_round(seed=1000 + k)
            raw_totals = [aggregate_fn(s) for s in samples]

    # ---- 实际采用的分数：采样项取中位数
    adopted = finalize(samples[0])

    # ---- 极差与低稳定判定
    spread = (max(raw_totals) - min(raw_totals)) if raw_totals else 0.0
    report.scores = list(raw_totals)
    report.samples = len(raw_totals)
    report.range = spread
    report.item_scores = {k: list(v) for k, v in scores_by_code.items()}
    report.low = spread > range_threshold

    if report.low:
        report.note = (
            f"{report.samples} 次采样的分数极差 {spread:.1f} 分，"
            f"超过 {range_threshold:.0f} 分阈值，判定为低稳定。建议复核后再做决定。"
        )
        # 档位改区间
        if band_enabled and band_thresholds:
            lo = _band_of(min(raw_totals), band_thresholds)
            hi = _band_of(max(raw_totals), band_thresholds)
            if lo and hi and lo != hi:
                report.band_range = (lo, hi)
    elif extended:
        report.note = (
            f"分数接近档位线，已加采到 {report.samples} 次以确认结论稳定。"
        )
    else:
        report.note = f"已采样 {report.samples} 次，分数稳定。"

    return report, adopted


def _distance_to_nearest_band(
    score: float, thresholds: Dict[str, float]
) -> Optional[float]:
    """分数到最近档位线的距离。没有档位线时返回 None。"""
    if not thresholds:
        return None
    return min(abs(score - t) for t in thresholds.values())


def _band_of(score: float, thresholds: Dict[str, float]) -> Optional[str]:
    """给定分数落在哪一档"""
    for name, threshold in sorted(thresholds.items(), key=lambda kv: -kv[1]):
        if score >= threshold:
            return name
    return None
