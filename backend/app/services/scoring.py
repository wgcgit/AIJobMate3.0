"""权重、归一化、地板、聚合、门槛 —— PRD §权重 与 §聚合与护栏 的实现

本模块是纯计算，无 IO、无 LLM 调用，便于单元测试与复算。
所有数值规则来自 PRD（含《V3.1-六条修补方案》的修补 1、2、5）。

硬约束（不得偏离）：
- E 系数 clamp 到 [0.85, 1.15]，保证层级序恒成立
- must 地板用 k = 1.5M/O 一次精确求解，不用固定系数
- 用户系数调整后必须重新施加一次地板
- 门槛三态：只有「不通过」触发不可投
- 覆盖度低于护栏阈值不出分（阈值 = `app.core.config` 的 `settings.COVERAGE_FLOOR`，
  默认 0.60；**唯一真源**，本模块不另立一份）
"""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from app.core.config import settings

# ---------------------------------------------------------------- 常量

# 层级基分 B —— 重要性的唯一载体
BASE_WEIGHT = {
    "must": 3.0,
    "core": 2.0,
    "nice": 1.0,
    "plus": 0.5,
}

# 层级序（从高到低），用于保序断言
LEVEL_ORDER = ["must", "core", "nice", "plus"]

# 证据强度系数 E 的 clamp 区间 —— 取该区间时层级序在数学上恒成立
E_MIN, E_MAX = 0.85, 1.15

# 因子取值
PARAGRAPH_FACTOR = {          # 段落位置 P
    "职责段": 1.00,
    "要求段": 1.00,
    "公司介绍": 0.92,
    "福利与其他": 0.90,
}
WORDING_FACTOR = {            # 措辞强度 M
    "必须": 1.08,
    "优先": 1.00,
    "了解": 0.92,
}
FREQUENCY_STEP = 0.05        # 出现次数 F：1 + 0.05 * (n - 1)
FREQUENCY_CAP = 1.10

# ⚠ **must 权重地板的唯一真源**在 `app.core.config` 的 `settings.MUST_WEIGHT_FLOOR`
# （默认 0.40 = PRD「must 权重下限 0.40」）。
# 2026-12-15：原先这里**重复写死**了一份 0.40 且它是函数默认参数值
# ⇒ `settings.MUST_WEIGHT_FLOOR` 从未被读过 ⇒ **改配置不生效**（静默陷阱）。
# → 与覆盖度护栏同款收口：`floor=None` = 跟配置走；显式传值 = 本次调用一次性覆盖。

# ⚠ **覆盖度护栏的唯一真源**在 `app.core.config` 的 `settings.COVERAGE_FLOOR`
# （默认 0.60 = PRD §聚合与护栏第 2 条；`.env` / 环境变量可覆盖）。
# 立项卡 E（2026-12-14）把这里原本**重复写死**的 0.60 删掉 ——
# 重复常量会让「配置改成 0.40、聚合还按 0.60 走」的半截状态出现。
# → `aggregate(coverage_floor=None)` = 跟配置走；显式传值 = 本次调用一次性覆盖
#   （离线实验 / 单测用），0.0 = 不设护栏。

# s 五档锚定表：贡献系数 = (s - 1) / 4
SCORE_CONTRIBUTION = {5: 1.00, 4: 0.75, 3: 0.50, 2: 0.25, 1: 0.00}

# ---------------------------------------------------------------- 刻度重校变体旗
#
# ⚠️ **默认 None = 现制逐位不变** ✓✓ —— 本表是「分数刻度重校」离线穷举
# （`exp/scale_recal_experiment.py`，2026-12-14，50 组锚定集 / 1215 条要求，
# 判定层 state/s_i 一字不动、只动聚合的乘子/曲线/覆盖合成层）筛出的**达标变体**：
# 门槛 1 人工判决「可达上限 0.720 < 0.75」的缺口，存在聚合口径变体能补上。
#
# ⚠️ **采纳裁决留控制器/主理人** ✓✓ —— 旗开着会改所有分数 ⇒ 基线重认。
# 每个预设在离线穷举里的实测（矩阵口径 / 对照 anchor50_human 合并正本）：
# | 预设                | 公式                     | 可达上限 | ρ     | 冻结PRD矩阵 | 对外@冻结PRD |
# | coverage_product    | S×C                      | 0.780   | 0.843 | 28/50(持平) | 7/17(降 ⚠️) |
# | coverage_blend_010  | S×(0.10+0.90·C)          | 0.780   | 0.838 | 29/50(升)   | 8/17(持平,换组) |
# | coverage_blend_075  | S×(0.75+0.25·C)          | 0.760   | 0.785 | 33/50(升)   | 9/17(升) |
SCALE_RECAL_PRESETS: dict = {
    "coverage_product": {"gamma": 0.0},
    "coverage_blend_010": {"gamma": 0.10},
    "coverage_blend_075": {"gamma": 0.75},
}


def resolve_scale_recal(name: Optional[str]) -> Optional[dict]:
    """旗名 ⇒ 变体参数；None ⇒ None（现制）。未知名字直接抛错（不静默）。"""
    if name is None:
        return None
    if name not in SCALE_RECAL_PRESETS:
        raise ValueError(
            f"未知 SCALE_RECAL_VARIANT：{name!r}，合法取值："
            f"{sorted(SCALE_RECAL_PRESETS)}"
        )
    return SCALE_RECAL_PRESETS[name]


def _recal_weight(level: str, weight: float, spec: dict) -> float:
    """变体的权重乘子层（level 乘子 / 平方主导化）。None 预设不含此层。"""
    wmode = spec.get("wmode", "linear")
    if wmode == "sq_all":
        w = weight * weight
    elif wmode == "sq_must":
        w = weight * weight if level == "must" else weight
    else:
        w = weight
    k1, k2 = spec.get("k1", 1.0), spec.get("k2", 1.0)
    if level == "must":
        w *= k1
    elif level in ("nice", "plus"):
        w *= k2
    return w

# state 与 score 的一一对应，落库校验器强制
STATE_SCORE_RANGE = {
    "满足": {3, 4, 5},
    "部分满足": {1, 2},
    "简历未证明": {None},
}


# ---------------------------------------------------------------- 权重计算


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def paragraph_factor(paragraph: str) -> float:
    """段落位置 P。未知段落按最低值处理。"""
    return PARAGRAPH_FACTOR.get(paragraph, 0.90)


def frequency_factor(count: int) -> float:
    """出现次数 F：1 + 0.05 * (n - 1)，上限 1.10"""
    n = max(1, count)
    return min(1.0 + FREQUENCY_STEP * (n - 1), FREQUENCY_CAP)


def wording_factor(wording: str) -> float:
    """措辞强度 M。未知措辞按中性 1.00 处理。"""
    return WORDING_FACTOR.get(wording, 1.00)


def evidence_coefficient(paragraph: str, count: int, wording: str) -> float:
    """E = clamp(P * F * M, 0.85, 1.15)

    clamp 不是修辞，是让层级序恒成立的手段：
    must 下界 3.0*0.85=2.55 > core 上界 2.0*1.15=2.30 > nice 上界 1.15 > plus 上界 0.575
    """
    raw = paragraph_factor(paragraph) * frequency_factor(count) * wording_factor(wording)
    return clamp(raw, E_MIN, E_MAX)


def raw_weight(level: str, paragraph: str, count: int, wording: str) -> Tuple[float, float]:
    """返回 (原始权重, E 系数)

    原始权重 = B * E。B 是重要性的唯一载体，E 只在同一层级内微调。
    """
    if level not in BASE_WEIGHT:
        raise ValueError(f"未知层级：{level}")
    e = evidence_coefficient(paragraph, count, wording)
    return BASE_WEIGHT[level] * e, e


def demote_level(level: str) -> str:
    """层级降一级（PRD §权重：source_span 不在职责段/要求段时）"""
    idx = LEVEL_ORDER.index(level)
    return LEVEL_ORDER[min(idx + 1, len(LEVEL_ORDER) - 1)]


def assert_level_order(weights: List[Tuple[str, float]]) -> None:
    """逐层保序断言：任何一项的权重都严格大于任何低一层级的项。

    不成立视为结构化异常，调用方应将该项降级并记异常日志。
    """
    by_level: dict = {}
    for level, weight in weights:
        by_level.setdefault(level, []).append(weight)

    for upper, lower in zip(LEVEL_ORDER, LEVEL_ORDER[1:]):
        if upper in by_level and lower in by_level:
            min_upper = min(by_level[upper])
            max_lower = max(by_level[lower])
            if min_upper <= max_lower:
                raise ValueError(
                    f"层级序被破坏：{upper} 最低 {min_upper:.4f} 未严格大于 {lower} 最高 {max_lower:.4f}"
                )


# ---------------------------------------------------------------- 归一化与地板


def normalize(weights: List[float]) -> List[float]:
    """归一化到合计为 1。全零输入返回等分。"""
    total = sum(weights)
    if total <= 0:
        n = len(weights)
        return [1.0 / n] * n if n else []
    return [w / total for w in weights]


def solve_floor_coefficient(must_total: float, other_total: float, floor: Optional[float] = None) -> Optional[float]:
    """解方程求压缩系数 k，使 must 占比恰好等于 floor。

    M / (M + k*O) = floor  =>  k = M * (1 - floor) / (floor * O)

    只触发一次、精确达标，不迭代、不用固定系数（修补 2）。
    返回 None 表示无需压缩。
    """
    floor = settings.MUST_WEIGHT_FLOOR if floor is None else floor
    if must_total <= 0 or other_total <= 0:
        return None

    if must_total / (must_total + other_total) >= floor:
        return None

    k = must_total * (1.0 - floor) / (floor * other_total)
    # 此时 k < 1 恒成立（由上面的占比条件推出），但仍做保护
    return min(1.0, max(0.0, k))


def apply_must_floor(
    levels: List[str],
    weights: List[float],
    floor: Optional[float] = None,
) -> Tuple[List[float], Optional[float], bool]:
    """施加 must 权重地板。

    返回 (归一化后权重, k, anomaly)。anomaly 为 True 表示 k < 0.25，
    即单个 must 项压倒了全部其余要求，属结构化异常（此时报告显示不显示档位）。
    """
    must_total = sum(w for lv, w in zip(levels, weights) if lv == "must")
    other_total = sum(w for lv, w in zip(levels, weights) if lv != "must")

    floor = settings.MUST_WEIGHT_FLOOR if floor is None else floor
    k = solve_floor_coefficient(must_total, other_total, floor)
    if k is None:
        return normalize(weights), None, False

    compressed = [
        w * k if lv != "must" else w for lv, w in zip(levels, weights)
    ]
    anomaly = k < 0.25
    return normalize(compressed), k, anomaly


def must_ratio(levels: List[str], weights: List[float]) -> float:
    """must 项在总权重中的占比"""
    total = sum(weights)
    if total <= 0:
        return 0.0
    return sum(w for lv, w in zip(levels, weights) if lv == "must") / total


# ---------------------------------------------------------------- 用户系数


def apply_user_coefficients(
    levels: List[str],
    weights: List[float],
    coefficients: dict,
    is_gate: List[bool],
    req_codes: Optional[List[str]] = None,
) -> List[float]:
    """施加用户系数。

    用户系数只作用于「非门槛且非 must」的项；must 与门槛项一律忽略。
    PRD 用例 7：拖门槛项权重 → 置灰不可调。

    coefficients 以 **req_code 为键**（用户调的是某一条要求，不是一整个层级）。
    传了 req_codes 时按 req_code 查；没传则按层级名查（兼容旧调用）。
    """
    out = []
    for i, (lv, w, gate) in enumerate(zip(levels, weights, is_gate)):
        if lv == "must" or gate:
            out.append(w)
            continue
        if req_codes is not None:
            c = coefficients.get(req_codes[i], 1.0)
        else:
            c = coefficients.get(lv, 1.0)
        out.append(w * c)
    return out


# ---------------------------------------------------------------- 聚合


@dataclass
class JudgementResult:
    """单条要求的判定结果（聚合的输入）"""

    req_code: str
    level: str
    weight: float
    state: str                # 满足 / 部分满足 / 简历未证明
    score: Optional[int] = None   # 1-5，未证明为 None
    gate_state: Optional[str] = None   # 通过 / 不通过 / 未提及（仅门槛项）
    is_gate: bool = False


@dataclass
class AggregateResult:
    """聚合结果"""

    score: Optional[float]           # S，无覆盖度时为 None
    coverage: float                  # C
    band: Optional[str] = None
    coverage_insufficient: bool = False
    gate_conclusion: str = "可投"     # 不可投 / 可投 / 未提及
    gate_counts: dict = field(default_factory=dict)
    must_weight_ratio: float = 0.0
    judged_codes: List[str] = field(default_factory=list)


def _is_unmentioned_gate(result: JudgementResult) -> bool:
    """这条是不是「门槛未提及」。

    **门槛三态与聚合必须用同一个判据** —— 门槛统计那边把
    `gate_state` 缺省当成「未提及」（`gs = r.gate_state or "未提及"`），
    聚合这边也必须这么判，否则两处对同一条给出相反的结论。

    门槛项没判出状态（`gate_state` 为空）时按「未提及」处理 ——
    门槛三态是穷尽的，「没判出来」就是「没提到」。
    """
    if not result.is_gate:
        return False
    return (result.gate_state or "未提及") == "未提及"


def aggregate(
    results: List[JudgementResult],
    weights: List[float],
    levels: List[str],
    coverage_floor: Optional[float] = None,
    scale_recal_variant: Optional[str] = None,
) -> AggregateResult:
    """聚合：覆盖度 C 与加权分 S。

    C = Σ_{i∈J} w_i / Σ_i w_i
    S = 100 × Σ_{i∈J} w_i·(s_i−1)/4 / Σ_{i∈J} w_i

    J = 已判定的项（含 s=1 计入分母、贡献 0）。
    「简历未证明」的项完全不进 J，只影响覆盖度。
    门槛「未提及」的项计入全量分母，但不进入分子。

    **门槛「未提及」的项不进 J**（PRD §聚合与护栏第 1 条）。

    「未提及」的含义是「简历里没找到任何相关证据、无法确认是否满足」——
    这种项进分子，等于系统一边说「没找到证据」，一边拿它当分。
    报告顶部写着「1 项硬性条件未提及」，证据矩阵里那条却是「满足 4 分」，
    **同一页两处自相矛盾**。

    ⚠️ 分母是**全量权重**（`total_weight`），分母不许动 ——
    未提及项的权重照样在分母里，它压的是覆盖度。

    ⚠️ **刻度重校变体旗**（`scale_recal_variant`）——
    默认 `None` = 现制公式**逐位不变**（上面的硬约束一条不动）✓✓。
    旗名对应 `SCALE_RECAL_PRESETS` 里的预设，按三层依次生效：
    ① 权重乘子层（level 乘子 / 平方主导化，作用在**归一化+地板之后**的权重上，
       覆盖度随之按变体权重重算）；
    ② J 口径层（`s1_excl`：s=1 的项逐出 J，覆盖度与分子分母一起动）；
    ③ 贡献曲线 + 覆盖合成层（c(s) 查变体表；S_final = S×(γ+(1−γ)·C)）。
    未知旗名直接抛错（不静默）。

    **覆盖度护栏**（`coverage_floor`）——
    省略（None）= 跟配置走（`settings.COVERAGE_FLOOR`，默认 0.60）；
    显式传值 = 本次调用一次性覆盖（离线实验 / 单测用），0.0 = 不设护栏。
    """
    spec = resolve_scale_recal(scale_recal_variant)
    if spec is not None and (
        spec.get("wmode", "linear") != "linear"
        or spec.get("k1", 1.0) != 1.0
        or spec.get("k2", 1.0) != 1.0
    ):
        # ① 权重乘子层：作用在生产权重（归一化 + must 地板压缩后）上，
        #    覆盖度随之按变体权重重算（与离线穷举 `recompute` 同一顺序）✓✓
        weights = [_recal_weight(lv, w, spec) for lv, w in zip(levels, weights)]

    total_weight = sum(weights)
    if total_weight <= 0 or not results:
        return AggregateResult(
            score=None,
            coverage=0.0,
            coverage_insufficient=True,
            must_weight_ratio=0.0,
        )

    # 护栏阈值：**省略 = 跟配置走**（唯一真源 settings.COVERAGE_FLOOR）；
    # 显式传值 = 本次调用一次性覆盖（离线实验 / 单测）。
    floor = settings.COVERAGE_FLOOR if coverage_floor is None else coverage_floor

    judged_idx = [
        i for i, r in enumerate(results)
        if r.state != "简历未证明" and not _is_unmentioned_gate(r)
        and not (spec is not None and spec.get("s1_excl")
                 and r.score == 1)
    ]
    judged_weight = sum(weights[i] for i in judged_idx)

    coverage = judged_weight / total_weight if total_weight > 0 else 0.0

    # 门槛三态统计
    gate_counts = {"通过": 0, "不通过": 0, "未提及": 0}
    has_failed = False
    has_unmentioned = False
    for r in results:
        if not r.is_gate:
            continue
        gs = r.gate_state or "未提及"
        gate_counts[gs] = gate_counts.get(gs, 0) + 1
        if gs == "不通过":
            has_failed = True
        elif gs == "未提及":
            has_unmentioned = True

    if has_failed:
        gate_conclusion = "不可投"
    elif has_unmentioned:
        gate_conclusion = "未提及"
    else:
        gate_conclusion = "可投"

    # S
    score = None
    if judged_weight > 0:
        # 贡献曲线：现制 = SCORE_CONTRIBUTION（与 (s−1)/4 逐位相同 ✓✓）；
        # 变体 = 同一张表按预设覆盖 c4/c3/c2/c1。
        curve = dict(SCORE_CONTRIBUTION)
        if spec is not None:
            curve.update({
                4: spec.get("c4", 0.75), 3: spec.get("c3", 0.50),
                2: spec.get("c2", 0.25), 1: spec.get("c1", 0.00),
            })
        acc = 0.0
        for i in judged_idx:
            s = results[i].score
            if s is None:
                continue
            acc += weights[i] * curve[s]
        raw_score = 100.0 * acc / judged_weight
        # PRD §聚合与护栏第 2 条：覆盖度低于护栏阈值时不出分数与分档，只给已判定项的矩阵。
        # 分数仍然算出来（用于日志与内部核对），但不对外输出。
        if coverage >= floor:
            if spec is not None and spec.get("gamma", 1.0) != 1.0:
                # ③ 覆盖合成层：S_final = S × (γ + (1−γ)·C)
                gamma = spec["gamma"]
                score = raw_score * (gamma + (1.0 - gamma) * coverage)
            else:
                score = raw_score

    return AggregateResult(
        score=score,
        coverage=coverage,
        coverage_insufficient=coverage < floor,
        gate_conclusion=gate_conclusion,
        gate_counts=gate_counts,
        must_weight_ratio=must_ratio(levels, weights),
        judged_codes=[results[i].req_code for i in judged_idx],
    )


# ---------------------------------------------------------------- 分档


def assign_band(score: Optional[float], thresholds: dict, enabled: bool) -> Optional[str]:
    """分档。锚定集未达标时开关关闭，不出档位（PRD §上线门槛第 1 条）。"""
    if not enabled or score is None:
        return None
    for name, threshold in sorted(thresholds.items(), key=lambda kv: -kv[1]):
        if score >= threshold:
            return name
    return thresholds and min(thresholds, key=lambda k: thresholds[k]) or None


# ---------------------------------------------------------------- 校验


def validate_state_score(state: str, score: Optional[int]) -> None:
    """state 与 score 一一对应校验器。违反即抛错（不静默修正）。"""
    allowed = STATE_SCORE_RANGE.get(state)
    if allowed is None:
        raise ValueError(f"未知状态：{state}")
    if score not in allowed:
        raise ValueError(f"状态 {state} 与分数 {score} 不匹配，允许 {sorted(x for x in allowed if x is not None)}")
