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

**模型在场时，采样轮会重新调模型** —— 但**扰动的是顺序，不是问题**：
第 2、3 轮按扰动后的证据顺序与锚点顺序重新判，
模型在场时顺序真的会改变裁决，采样测的正是
「模型 + 确定性层」的**联合**抖动，中位数把它吸收掉。
第 1 轮复用基线那次判定（不额外调模型），
于是额外调用正好 2×K（PRD §成本预算）。

**中位数而非均值**：单次判定的偏差总是单向的（更容易判「满足」）。
均值会把偏差带进结果，中位数不会。

**为什么只对 must 项与权重前三项采样**

其余项权重低，即使判错 1 档，对总分的影响也在噪声范围内。
把所有项都采样三次，成本翻三倍而收益接近零。
"""

import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from app.services.evidence import EvidenceBlock
from app.services.judging import (
    DEFAULT_ANCHOR_ORDER,
    JudgementOutcome,
    judge_requirement,
)
from app.services.structuring import StructuredRequirement

# 采样轮的判定回调：(要求, 证据, 锚点顺序) → 判定结果
RoundJudgeFn = Callable[
    [StructuredRequirement, Sequence[EvidenceBlock], Tuple[str, ...]],
    JudgementOutcome,
]

# 采样次数
SAMPLES_BASE = 3
SAMPLES_EXTENDED = 5

# **采样轮的并发度 —— 上限 2。**
#
# 只并行「扰动轮」（第 2..n 轮）：它们互不依赖。
# 第 1 轮是基线（`use_base=True` → 零模型调用），必须先跑完；
# 「边界加采」那一段依赖中位数（要不要加采由中位数决定），必须留串行。
#
# ⚠️ **上限是 2，不是 8** —— 逐项判定阶段才是 8 路并发。
# 这把 key 与另外两个项目共用，在飞请求上去了就是别人的限流。
# 「同一时刻在飞 2 个请求」是控制器给的口径（终审 I-7）。
#
# **并行只改「怎么调度」，不改「算什么」** ——
# 每一轮的输入（seed、扰动）完全独立，中位数逐位相同（有用例钉住）。
SAMPLING_PARALLEL_WORKERS = 2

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
    # **这一轮算出来的完整判定结果**（req_code → outcome）。
    #
    # 中位数只告诉我们「采用哪个分数」，不告诉我们「那一份判定长什么样」——
    # 理由、缺失点、命中口径、引用都住在 outcome 里。
    # 采样轮换了分数却留着基线轮的文案，是终审 I-3 说的那个洞。
    #
    # 基线轮复用基线分数、不重算 → 那一轮**没有** outcome（这里是空的）。
    outcomes: Dict[str, JudgementOutcome] = field(default_factory=dict)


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
    judge_fn=None,
    base_scores=None,
    sampled_codes=None,
) -> _Sample:
    """跑一次扰动后的判定，返回 req_code → s。

    **这是采样轮判定的唯一实现** —— `run_stability` 的每一轮都走它，
    判定顺序只有这一份，抄第二份就会漂。

    每条要求的判定顺序：

    1. `base_scores` 里有这条 → **直接复用基线分数**，
       不调模型、不走纯计算；
    2. `judge_fn` 给了、且这条在被采样的范围内 → 调 `judge_fn(r, evs, anchor_order)`；
    3. 否则 → 走纯计算 `judge_requirement(...)`。

    `judge_fn` 是采样轮的判定回调（模型路径），
    签名 `(requirement, evidences, anchor_order) -> JudgementOutcome`。
    `anchor_order` 是**扰动后的**锚点顺序 —— 模型在场时顺序真的会改变裁决，
    采样测的正是「模型 + 确定性层」的联合抖动，中位数把它吸收掉。

    `sampled_codes` 限定哪些条走 `judge_fn`：
    `None` 表示不限定（全部项都可走 `judge_fn`），
    给了就只允许其中的条走 —— **成本在那儿**，未采样的项走纯计算。
    **空列表 `[]` 与 `None` 不同**：`[]` 表示**一条都不走模型**，
    `None` 才是全部都走。两个空值语义不同，别混。
    """
    evs, anchor_order = _perturb(evidences, seed)

    eligible: Optional[set] = None if sampled_codes is None else set(sampled_codes)

    out: Dict[str, int] = {}
    outcomes: Dict[str, JudgementOutcome] = {}
    for r in requirements:
        # 1. 基线分数优先 —— 复用就是复用，一次模型调用都不该有
        if base_scores is not None and r.req_code in base_scores:
            out[r.req_code] = base_scores[r.req_code]
            continue

        # 2. 模型路径：只在被采样的项上调用
        if judge_fn is not None and (
            eligible is None or r.req_code in eligible
        ):
            outcome: JudgementOutcome = judge_fn(r, evs, anchor_order)
        else:
            # 3. 纯计算路径
            outcome = judge_requirement(
                r, evs,
                required_signals_hit=required_signals_hit,
                anchor_order=anchor_order,
            )
        out[r.req_code] = outcome.score if outcome.score is not None else 0
        # **这一轮的完整判定结果也留着** —— 落中位数时要整套替换（终审 I-3）
        outcomes[r.req_code] = outcome
    return _Sample(scores=out, outcomes=outcomes)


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
    base_scores: Optional[Dict[str, int]] = None,
    round_judge_fn: Optional[RoundJudgeFn] = None,
    parallel_workers: int = SAMPLING_PARALLEL_WORKERS,
    outcome_sink: Optional[Dict[str, JudgementOutcome]] = None,
) -> Tuple[StabilityReport, Dict[str, int]]:
    """跑稳定性采样。

    `aggregate_fn(scores: Dict[str, int]) -> float` 由调用方提供，
    它把各要求的 s 聚合成总分 —— 这样采样层不必知道聚合规则。

    `sampled_codes` 是 PRD 点名要采中位数的项（must 项与权重前三项）。
    不传则全部项都取中位数。

    `base_scores` 是基线判定结果（req_code → s）。
    给了它，第 1 轮就直接用它 —— **不重算、不调模型**。
    PRD §成本预算：「稳定性采样 2 × K，三次采样即额外 2 次」，
    基线轮不算在那 2 次里。所以基线轮**一次模型调用都不发**：
    基线分数没覆盖到的项在基线轮走纯计算，而不是补一次模型调用。

    `round_judge_fn` 是采样轮的判定回调，签名
    `(requirement, evidences, anchor_order) -> JudgementOutcome`。
    只对**被采样的项**调用 —— 成本在那儿；
    其余项走纯计算。

    `parallel_workers` 是**扰动轮的并发度**（默认 2）。
    并行只改调度，不改算法：每一轮的输入（seed → 扰动）完全独立，
    合并顺序固定（按 seed 顺序），所以中位数逐位相同。
    传 1 即退回串行（调试用）。

    `outcome_sink` 给了的话，把**中位数那一轮的完整判定结果**填进去
    （req_code → `JudgementOutcome`）——
    调用方据此把落档**整套替换**，而不只是换一个分数（终审 I-3）。
    取哪一轮：**合并顺序里第一个分数等于中位数的、且算出了完整结果的那一轮**。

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
    # 每一轮算出来的完整判定结果 —— 与 `samples` **同序**。
    round_outcomes: List[Dict[str, JudgementOutcome]] = []

    def do_round(seed: int, use_base: bool = False) -> _Sample:
        """跑一轮采样 —— 判定逻辑只有 `sample_once` 这一份。"""
        return sample_once(
            requirements, evidences, seed,
            required_signals_hit=required_signals_hit,
            # **基线轮不发模型调用** —— 额外调用正好 2×K。
            judge_fn=None if use_base else round_judge_fn,
            base_scores=base_scores if use_base else None,
            sampled_codes=list(sampled),
        )

    def merge(sample: _Sample) -> None:
        """把一轮的结果并进累计 —— **顺序固定**（按 seed 顺序）。

        并行只发生在「跑」上，「并」永远是串行且有序的 ——
        这样中位数与 `item_scores` 的顺序与串行跑时逐位相同。
        """
        for code, s in sample.scores.items():
            scores_by_code.setdefault(code, []).append(s)
        samples.append(sample.scores)
        round_outcomes.append(sample.outcomes)

    # ---- 第 1 轮：基线采样
    # 有基线分数就用基线（不重算、不调模型），
    # 于是额外调用正好是 2×K —— PRD §成本预算说的「三次采样即额外 2 次」。
    n = base_samples
    merge(do_round(seed=1000, use_base=base_scores is not None))

    # ---- 第 2..n 轮：扰动轮 —— **互不依赖，可以并行**
    #
    # 每一轮只依赖自己的 seed（扰动由 seed 决定），
    # 不依赖别的轮，也不依赖中位数。
    # 合并仍然按 seed 顺序串行做 → 结果与串行跑时逐位相同。
    perturb_seeds = [1000 + k for k in range(1, n)]
    workers = max(1, min(parallel_workers, len(perturb_seeds)))
    if workers > 1 and len(perturb_seeds) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(do_round, seed) for seed in perturb_seeds]
            rounds = [f.result() for f in futures]
    else:
        rounds = [do_round(seed) for seed in perturb_seeds]
    for sample in rounds:
        merge(sample)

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
    #
    # **加采轮必须串行** —— 「要不要加采」由中位数决定，
    # 而且这里要按顺序把轮次并进去（`item_scores` 的顺序不能乱）。
    extended = False
    if band_enabled and band_thresholds:
        margin = _distance_to_nearest_band(reported_total(), band_thresholds)
        if margin is not None and margin < band_edge_margin:
            extended = True
            for k in range(n, extended_samples):
                merge(do_round(seed=1000 + k))
            raw_totals = [aggregate_fn(s) for s in samples]

    # ---- 实际采用的分数：采样项取中位数
    adopted = finalize(samples[0])

    # ---- 中位数那一轮的完整判定结果（终审 I-3）
    #
    # **只换分数不换文案**是终审点名的洞：状态换成「部分满足 1 分」，
    # 理由却还是满足档的「命中 2 项信号」，缺失点还是未证明档的
    # 「简历中未找到相关描述」—— 报告里三处自相矛盾。
    #
    # 取哪一轮：**合并顺序里第一个分数等于中位数的、且算出了完整结果的那一轮**。
    # 基线轮复用基线分数、不重算 → 那一轮没有完整结果；
    # 中位数若就等于基线分，调用方那边分数没变，也就不需要替换。
    if outcome_sink is not None:
        for code, value in adopted.items():
            if code not in sampled:
                continue
            for outcomes in round_outcomes:
                chosen = outcomes.get(code)
                if chosen is None:
                    continue
                if (chosen.score if chosen.score is not None else 0) != value:
                    continue
                outcome_sink[code] = chosen
                break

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
