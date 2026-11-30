"""逐项判定 —— 三态 + 五档锚定 + 门槛三态

PRD §三态判定：
判定先定状态，再在状态内定分。状态由「命中信号数」与「时效」决定，
分数由「角色主导程度」与「规模/结果是否达标」在状态内细化。

**五档锚定表**（判定必须落到某一档，不允许在区间内自由取值）：

| s | 锚定条件 |
|---|---|
| 5 | 角色=主导，命中信号 ≥2，最近 3 年内使用，且 result_quant 有量化结果或 scale 达到 rubric 的规模要求 |
| 4 | 角色=主导，命中信号 ≥2，最近 3 年内使用，但无量化结果或规模未达 rubric 要求 |
| 3 | 角色=参与（非主导），命中信号 ≥2，最近 3 年内使用 |
| 2 | 命中信号=1；或命中 ≥2 但角色=旁观且近 3 年内有接触；或命中 ≥2 但使用时间在 3–5 年前 |
| 1 | 命中信号 ≤1 且无近期接触证据；或全部证据来自 5 年前；或角色=旁观且无主导/参与动作证据 |

门槛三态：通过 / 不通过 / 未提及 —— **只有「不通过」触发不可投**。

设计要点：判定按项独立执行，不合并成一次调用（PRD §三态判定末段）。
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from app.services.evidence import EvidenceBlock
from app.services.structuring import StructuredRequirement
from app.services.vocabulary import (
    contains_signal,
    normalize_for_match,
    normalize_text,
    query_terms,
    signal_matches,
)

# 锚点属性的默认查阅顺序：角色 → 时间新旧 → 命中信号数
#
# PRD §三态判定前置：「命中证据按 role 取最高者（主导 > 参与 > 旁观），
# time_range 取最近者。」所以角色第一、时间第二。
# 信号数放最后，只是为了在角色与时间都相同时挑证据更全的那一条。
DEFAULT_ANCHOR_ORDER = ("role", "recent", "signals")

# 信号命中判定：查询串与信号短语互相包含即算命中
def hit_signals(query: str, signals: Sequence[str]) -> List[str]:
    """查询串命中了哪些证据信号。

    拉丁信号按词边界匹配（`ai` 不会命中 `email`），中文信号按子串匹配。

    **用词项级匹配，不只做整串包含**

    信号是词表派生的短语，常常比简历里写的更长：
    词表信号 `Java开发`，简历写「使用 Java 与 Spring Boot 搭建下单链路」——
    整串包含匹配不上，但词项 `java` 落在信号里，是实打实的命中。

    检索层（`vocabulary._score_pool`）早就是按词项匹配的；
    判定层如果只做整串包含，就会出现
    「检索说这条要求挂靠到了某个标签，判定又说简历里没证据」——
    同一条要求，前面说找得到，后面说找不到。用户只会觉得系统在胡扯。
    """
    nq = normalize_for_match(query)
    if not nq:
        return []
    terms = query_terms(nq)
    hits = []
    for sig in signals:
        ns = normalize_for_match(sig)
        if not ns:
            continue
        if signal_matches(nq, ns, terms):
            hits.append(sig)
    return hits


@dataclass
class JudgementOutcome:
    """单条要求的判定结果"""
    req_code: str
    state: str                    # 满足 / 部分满足 / 简历未证明
    score: Optional[int] = None   # 1–5；未证明为 None
    cited_ev: List[str] = field(default_factory=list)
    reason: str = ""
    missing: str = ""
    gate_state: Optional[str] = None      # 通过 / 不通过 / 未提及
    gate_reason: str = ""
    hit_signal_count: int = 0
    search_trace: Optional[Dict] = None
    conflict: bool = False       # JD 内部矛盾标记（PRD §分支与失败处理）


@dataclass
class MatchedEvidence:
    """要求与证据的匹配结果"""
    evidence: EvidenceBlock
    hit_signals: List[str]
    signal_count: int
    is_recent: bool
    is_stale: bool


def match_evidence(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
) -> List[MatchedEvidence]:
    """把要求与证据对上。

    命中判据：证据的 tech / action / raw_quote 中包含要求的信号，
    或包含要求的能力名（归一后）。

    门槛项的正向信号（gate_rule.required_signals）也参与匹配 ——
    否则门槛要求的证据（如「本科学历」）永远匹配不上，门槛恒为「未提及」。
    """
    signals = list(requirement.signals or [])
    if requirement.is_gate and requirement.gate_rule:
        for s in requirement.gate_rule.get("required_signals") or []:
            if s and s not in signals:
                signals.append(s)
    capability = normalize_text(requirement.capability or "")
    text = normalize_text(requirement.text)

    matched: List[MatchedEvidence] = []
    for ev in evidences:
        haystack = normalize_for_match(" ".join(filter(None, [
            ev.raw_quote, ev.action or "", ev.tech or "",
        ])))

        hits = hit_signals(haystack, signals) if signals else []

        # 能力名直接出现在证据里也算命中
        if not hits and capability and len(capability) >= 2 and capability in haystack:
            hits = [requirement.capability]

        # 要求的原文本身出现在证据里（保守兜底）
        if not hits and len(text) >= 4 and text in haystack:
            hits = [requirement.text[:20]]

        if not hits:
            continue

        tr = ev.time_range or {}
        matched.append(MatchedEvidence(
            evidence=ev,
            hit_signals=hits,
            signal_count=len(hits),
            is_recent=bool(tr.get("recent_3y", False)),
            is_stale=bool(tr.get("all_before_5y", False)),
        ))
    return matched


def judge_requirement(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
    required_signals_hit: int = 2,
    anchor_order: Optional[Sequence[str]] = None,
) -> JudgementOutcome:
    """对一条要求做判定。

    严格按 PRD 的五档锚定表落档，不在区间内自由取值。

    `anchor_order` 是**锚点属性的查阅顺序**（默认 role → signals → recent）。
    命中多条证据时按这个顺序挑最优证据；顺序不同可能挑到不同的证据，
    进而给出不同的档位。稳定性采样会扰动它 —— 顺序敏感本身就是不稳定源。
    """
    matched = match_evidence(requirement, evidences)

    if not matched:
        # 简历未证明：完成等价检索后仍无任何对应证据
        outcome = JudgementOutcome(
            req_code=requirement.req_code,
            state="简历未证明",
            score=None,
            reason="简历中未找到相关描述，可展开查看检索范围",
            missing="简历中未找到相关描述",
            hit_signal_count=0,
        )
        if requirement.is_gate:
            # 门槛独立判定 —— 即使没有正向命中，
            # 简历里的冲突表述本身就能判「不通过」。
            outcome.gate_state, outcome.gate_reason = judge_gate(requirement, evidences, matched)
        return outcome

    # 命中证据按锚点顺序取最优者。
    #
    # 默认顺序 role → recent → signals，是 PRD §三态判定前置规定的
    # 「按 role 取最高者，time_range 取最近者」。
    # 稳定性采样会传入**扰动过的**顺序 —— 那是有意的：
    # 如果换个顺序结论就变了，说明判定对内部顺序敏感，
    # 用户看到的分数会随实现细节漂移。这种敏感必须被测出来。
    role_priority = {"主导": 0, "参与": 1, "旁观": 2}
    order = tuple(anchor_order) if anchor_order else DEFAULT_ANCHOR_ORDER

    def sort_key(m: MatchedEvidence):
        parts = []
        for attr in order:
            if attr == "role":
                parts.append(role_priority.get(m.evidence.role or "参与", 1))
            elif attr == "signals":
                parts.append(-m.signal_count)
            elif attr == "recent":
                parts.append(not m.is_recent)
            else:
                parts.append(0)
        return tuple(parts)

    best = sorted(matched, key=sort_key)[0]

    role = best.evidence.role or "参与"
    max_signals = max(m.signal_count for m in matched)
    any_recent = any(m.is_recent for m in matched)
    all_stale = all(m.is_stale for m in matched)
    any_3_to_5 = any(
        (m.evidence.time_range or {}).get("stale_3_to_5y", False) for m in matched
    )
    # 命中证据里有没有带时间信息。
    #
    # 「最近 3 年内使用」这个锚点只在**知道时间**时才有意义。
    # 学历、证书、职称、项目片段常常不带年份 ——
    # 把「不知道」当成「很久以前」，会平白扣分：
    # 2015 年拿的学位证不因为「没写年份」就不算数。
    # 所以没有时间信息时，这个锚点整体不适用（既不加分也不扣分）。
    has_time_info = any((m.evidence.time_range or {}) for m in matched)
    time_anchor_applies = has_time_info
    recent_ok = any_recent or not time_anchor_applies
    has_quant = any(m.evidence.result_quant for m in matched)
    scale_ok = _scale_meets(requirement, matched)

    # ---- 状态判定
    # PRD §三态判定：
    #   满足   = 命中信号 ≥2 且最近 3 年内使用
    #   部分满足 = 命中信号 =1；或命中 ≥2 但角色为旁观；或命中 ≥2 但 3–5 年前
    #   未证明 = 等价检索后无任何对应证据
    if max_signals >= required_signals_hit and recent_ok and role != "旁观":
        state = "满足"
    else:
        state = "部分满足"

    # ---- 分数：五档锚定表
    if state == "简历未证明":
        score = None
    elif state == "满足":
        # 命中 ≥2 + 近 3 年 + 非旁观
        if role == "主导":
            score = 5 if (has_quant or scale_ok) else 4
        else:
            score = 3
    else:
        # 部分满足。锚定表：
        #   s=2 命中信号=1；或命中 ≥2 但旁观且近 3 年内有接触；或命中 ≥2 但 3–5 年前
        #   s=1 命中信号 ≤1 且无近期接触；或全部证据来自 5 年前；或旁观且无主导/参与动作
        if all_stale:
            # 全部证据来自 5 年前 —— 时效问题最严重的一档
            score = 1
        elif any_3_to_5:
            # 命中 ≥2 但使用时间在 3–5 年前
            score = 2
        elif role == "旁观":
            # 命中 ≥2 但旁观：有接触，近 3 年内 → 2；无近期接触 → 1
            score = 2 if recent_ok else 1
        elif max_signals <= 1:
            # 命中信号 =1：有接触 → 2；无近期接触 → 1。
            # 证据没写时间 → 不知道新旧，不按「不近期」扣到 1。
            score = 2 if recent_ok else 1
        else:
            score = 1

    cited = [m.evidence.ev_code for m in matched[:5]]
    reason = _build_reason(state, score, role, max_signals, best, has_quant, scale_ok)
    missing = _build_missing(requirement, state, score, max_signals, role)

    outcome = JudgementOutcome(
        req_code=requirement.req_code,
        state=state,
        score=score,
        cited_ev=cited,
        reason=reason,
        missing=missing,
        hit_signal_count=max_signals,
        # 检索轨迹随判定一起落库 —— 用户在报告里要能看到
        # 「查了哪些同义词、哪些等价路径、命中几条」（PRD §三态判定）。
        search_trace=requirement.search_trace,
        conflict=bool(requirement.conflict),
    )

    if requirement.is_gate:
        outcome.gate_state, outcome.gate_reason = judge_gate(requirement, evidences, matched)
    return outcome


def judge_gate(
    requirement: StructuredRequirement,
    all_evidences: Sequence[EvidenceBlock],
    matched: Sequence[MatchedEvidence] = (),
) -> Tuple[str, str]:
    """门槛三态判定。

    通过   ：命中 gate_rule.required_signals 且满足量化/规模约束
    不通过 ：命中 gate_rule.negative_signals（简历中出现与硬性条件冲突的明确表述），
             或命中证据的量化值明确低于硬性下限
    未提及 ：简历中未找到任何相关证据

    **只有「不通过」触发不可投。**

    注意：负向信号与规模下限是扫描**全部**证据的，不是只看已匹配上的证据。
    简历里写着「自考本科（非全日制）」时，即使没有任何正向信号命中，
    这段话本身就是「不通过」的证据 —— 冲突的存在不依赖于正向命中。
    """
    gate_rule = requirement.gate_rule or {}
    required = gate_rule.get("required_signals") or []
    negative = gate_rule.get("negative_signals") or []

    if not all_evidences:
        return "未提及", "简历中未找到任何相关证据，无法确认是否满足该硬性条件"

    # 1. 负向信号：扫描全部证据
    for ev in all_evidences:
        haystack = (ev.raw_quote + " " + (ev.action or "") + " " + (ev.tech or "")).lower()
        for neg in negative:
            if not neg:
                continue
            n = neg.lower()
            # 否定信号要在原文里作为**独立片段**出现，
            # 否则「全日制本科」会误命中「非全日制本科」。
            if n in haystack and not _negated_by_prefix(haystack, n):
                return "不通过", f"简历中的表述与硬性要求冲突：「{ev.raw_quote[:60]}」"

    # 2. 规模/量化下限 —— 必须在正向命中检查之前。
    #    违反下限本身就是「不通过」的证据，不依赖正向信号是否命中。
    min_scale = gate_rule.get("min_scale")
    if min_scale and not _scale_meets_any(all_evidences, min_scale):
        quant = next((ev.result_quant for ev in all_evidences if ev.result_quant), None)
        if quant:
            return "不通过", f"简历中的量化结果「{quant}」低于硬性下限「{min_scale}」"

    # 3. 正向信号命中
    hits = set()
    for ev in all_evidences:
        haystack = ev.raw_quote + " " + (ev.action or "") + " " + (ev.tech or "")
        hits.update(hit_signals(haystack, required))

    if not required:
        if hits or matched:
            return "通过", "简历中找到了相关证据"
        return "未提及", "简历中未找到满足该硬性条件的证据"

    if not hits:
        return "未提及", "简历中未找到满足该硬性条件的证据"

    return "通过", f"命中 {len(hits)} 项正向信号：{'、'.join(list(hits)[:3])}"


def _scale_meets(
    requirement: StructuredRequirement, matched: Sequence[MatchedEvidence]
) -> bool:
    """规模是否达到 rubric 要求"""
    rubric = requirement.rubric or {}
    min_scale = rubric.get("min_scale")
    if not min_scale:
        return False
    for m in matched:
        scale = m.evidence.scale
        if not scale:
            continue
        value = str(scale.get("value", ""))
        if min_scale in value:
            return True
        # 数字比较：取 scale 里的第一个数字与门槛比较
        import re
        nums = re.findall(r"[\d.]+", value)
        gate_nums = re.findall(r"[\d.]+", str(min_scale))
        if nums and gate_nums:
            try:
                if float(nums[0]) >= float(gate_nums[0]):
                    return True
            except ValueError:
                continue
    return False


_NUM = re.compile(r"[\d.]+")


def _numeric_values(ev: EvidenceBlock) -> List[float]:
    """从证据里取出可比较的数字：优先 scale.value，其次 result_quant。"""
    out: List[float] = []
    sources = []
    if ev.scale and ev.scale.get("value"):
        sources.append(str(ev.scale["value"]))
    if ev.result_quant:
        sources.append(ev.result_quant)
    for src in sources:
        for m in _NUM.findall(src):
            try:
                out.append(float(m))
            except ValueError:
                continue
    return out


def _scale_meets_any(evidences: Sequence[EvidenceBlock], min_scale: str) -> bool:
    """任一证据的规模是否达到 min_scale。

    比较方式：取证据里的最大数字与门槛数字比较。
    门槛里没有数字时，退化为子串包含判断。
    """
    gate_nums = _NUM.findall(str(min_scale))
    if not gate_nums:
        return any(
            min_scale in str((ev.scale or {}).get("value", ""))
            or min_scale in (ev.result_quant or "")
            for ev in evidences
        )
    try:
        threshold = float(gate_nums[0])
    except ValueError:
        return False
    for ev in evidences:
        vals = _numeric_values(ev)
        if vals and max(vals) >= threshold:
            return True
    return False


# 否定前缀：出现在否定信号之前的这些字，说明该信号是被否定的
_NEGATION_PREFIXES = ("非", "不", "无", "未", "没有", "非全", "非统")


def _negated_by_prefix(haystack: str, needle: str) -> bool:
    """判断 needle 在 haystack 中的出现是否被否定词修饰。

    「全日制本科」出现在「非全日制本科」里时，这段简历说的是「非全日制」，
    应当命中的是「非全日制本科」这条否定信号，而不是「全日制本科」。
    """
    start = 0
    while True:
        idx = haystack.find(needle, start)
        if idx == -1:
            return False
        prefix = haystack[max(0, idx - 2):idx]
        if any(prefix.endswith(p) for p in _NEGATION_PREFIXES):
            return True
        start = idx + 1


def _build_reason(
    state: str, score: Optional[int], role: str,
    hit_count: int, best: MatchedEvidence,
    has_quant: bool, scale_ok: bool,
) -> str:
    """判定理由 —— 文案必须符合 PRD §文案规范"""
    if state == "简历未证明":
        return "简历中未找到相关描述，可展开查看检索范围"
    if state == "满足":
        if score == 5:
            return f"有明确证据支持：{role}且有量化成果，命中 {hit_count} 项信号"
        return f"有明确证据支持：{role}，命中 {hit_count} 项信号"
    # 部分满足
    if hit_count <= 1:
        return f"有相关经历，但只命中 {hit_count} 项信号，证据不足"
    if role == "旁观":
        return "有相关经历，但以旁观角色接触，缺少主导或参与的动作证据"
    return "有相关经历，但使用时间在 3–5 年前，时效性不足"


def _build_missing(
    requirement: StructuredRequirement,
    state: str, score: Optional[int], hit_count: int, role: str,
) -> str:
    """缺失点，一句话"""
    if state == "满足":
        if score == 5:
            return ""
        return "缺少可量化的成果或达标的规模证明"
    if state == "部分满足":
        if hit_count <= 1:
            return "缺少第二个证据信号"
        if role == "旁观":
            return "缺少主导或参与的动作证据"
        return "缺少近 3 年内的使用证据"
    return ""
