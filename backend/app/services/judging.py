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
| 1 | 命中信号=0（检索范围内有候选证据，但一条都没算数）；或命中信号=1 且无近期接触证据；或全部证据来自 5 年前；或角色=旁观且无主导/参与动作证据 |

**这张表的实现在 `anchors.py`** —— 纯计算路径与模型路径共用同一份代码，
否则「降级」就变成「换了一套口径」。

门槛三态：通过 / 不通过 / 未提及 —— **只有「不通过」触发不可投**。

设计要点：判定按项独立执行，不合并成一次调用（PRD §三态判定末段）。
"""

import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from app.core.config import settings
from app.services.anchors import (
    DEFAULT_ANCHOR_ORDER,  # noqa: F401  —— 供 stability.py 从这里导入
    AcceptedEvidence,
    AnchorFacts,
    apply_anchor_table,
    compute_anchors,
    select_best,
)
from app.services.evidence import EvidenceBlock
from app.services.structuring import StructuredRequirement
from app.services.vocabulary import (
    contains_signal,
    covered_ratio,
    normalize_for_match,
    query_terms,
    retrieval_query,
    signal_matches,
)
from app.services.year_verify import (
    YEAR_VERIFY_TRACE_KEY,
    parse_min_years,
    verdict_from_years,
    year_channel_probe,
)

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


# ---------------------------------------------------------------- 判定层语义绑定
#
# 立项卡 D（`exp/packs/立项卡D_判定层语义绑定_20261214.md`）——
# 治治理后 γ=0.1 重扫残余的 4 条假升，**根因都在判定层的蹭证**：
#
# | 靶组 | 假升的样子 |
# |---|---|
# | 软件测试_04 | R19「熟悉接口测试」被「接口」二字喂到满足/5 |
# | UI-UX设计_04 | R06/R07/R08 被「使用规范」喂到满足/4 |
# | 软件测试_05 | 3 条 must 被「可用性测试 8 轮」喂到满足/5 |
# | 产品经理_05 | R01「产品需求分析」被「需求评审」喂到满足/3 |
#
# **一句话的治法**：**要求要的语义不在证据里 ⇒ 这条证据不算数（抽证）** ✓✓
#
# ⚠️ **默认 None = 现制逐位不变** ✓✓ —— 旗关时下面每一步都不执行。
# ⚠️ **四个子项独立可开关**（卡 §2.4）：`a1` / `a2r` / `t` / `q`，用 `+` 组合。
# ⚠️ **未知旗名抛错**（不静默）—— 与 `SCALE_RECAL_VARIANT` / `ALIGN_SCORE_VARIANT` 同款纪律。
# ⚠️ **不与 γ 旗耦合**（本旗与 `SCALE_RECAL_VARIANT` 各走各的）⇒ 回滚 = 本旗改回 None。
#    （2026-12-15 签字后两者默认都开着：六件 + γ=0 ⇒ 那是**同窗验收过**的一组，
#      不是「互相耦合」——「耦合」指的是**不能单独改一个**，不是「不能同时开」）✓ ✓
# ⚠️ **不改锚定表公式与聚合语义**（卡 §2.2）—— 只动「哪些证据算数」。
#
# **信号集在 JSON、触发规则在代码** ✓✓：
# 信号集落在既有覆盖层文件的保留段 `app/data/tag_signal_overrides.json`
# 的 `@requirement_signals`（卡 §2.3：不新增表、不改 schema），
# 判定层由 `app/data/build_vocabulary.py` 的读取器取用 ⇒ **数据可审、逻辑可测** ✓✓。

#: 判定层语义绑定的合法旗名（卡 §2.4：四个子项独立可开关）
JUDGE_BINDING_KEYS = ("a1", "a2r", "t", "q", "a5", "a6", "x1", "x2", "x3")

#: 旗名 ⇒ 它管的语义（`a2r` 一个旗管三个语义，各自带自己的触发信号）
JUDGE_BINDING_SEMANTICS: Dict[str, Tuple[str, ...]] = {
    "a1": ("测试语义",),
    "t": ("测试场景语义",),
    "q": ("需求分析语义",),
    "a2r": ("设计组件", "设计栅格", "视觉变量"),
    # ---- A5 / A6（卡 D §6.7 设计，2026-12-15 实装）✓ ✓
    # 「毒词与真证同源」⇒ **不许摘词**（治理批已证：摘词 = 假杀 5 组真证）
    # ⇒ 只能走**判定层抽证**：要求要的语义不在证据里 ⇒ 那条证据不算数 ✓ ✓
    "a5": ("云原生框架语义",),      # Spring Cloud ≠ Spring Boot ✓ ✓
    "a6": ("订单域语义",),          # 「后端」「测试」不算订单域证据 ✓ ✓
    # ---- 靶子 A · 抽证绑定（2026-12-16）✓ ✓
    # 「数仓/数据开发这一类要求 ⇒ 证据必须真在讲建模/调度/批处理/质量/资产」
    # ⇒ 治「name 字面挂靠『数据』⇒ 挂『数据运营』⇒ 靠看板/指标判满足 ⇒ 连门槛项都放行」
    # （留出_76：JD=数仓开发 / 简历=数据分析师）✓ ✓
    "x1": ("数据工程语义",),
    # ---- 靶子 A · 抽证绑定 x2（2026-12-16）✓ ✓
    # 「x1 把「数据工程」当一坨 ⇒ 一条要求要批量处理时，会拿建模/血缘的证据去顶，
    #  也会把分析师的 pandas 日志清洗（真·批量加工）一起抽掉 ⇒ 留出_77 假杀」
    # ⇒ x2 按**要求类型**拆成四条 ⇒ 一条要求只命中一条 ⇒ 语义边界清楚 ✓ ✓
    "x2": ("数仓建模语义", "批量处理语义", "数据质量语义", "数据血缘语义"),
    # ---- 靶子 A · 抽证绑定 x3（2026-12-16 深夜）✓ ✓
    # 「x2 的『数据血缘语义』把 血缘/元数据/标准/资产/指标口径 一锅端 ⇒
    #  证据侧信号表太宽 ⇒ 分析师的『搭建产品指标体系』被当成资产证据 ⇒ 过抽
    #  （DW40：dw19_04 / dw19_07 / dw15_07 / dw19_23 四组假杀都出在这）✓ ✓」
    # ⇒ x3 把那一族再拆成**资产 / 指标口径 / 元数据血缘**三条 ⇒
    #  「指标体系」只在**指标口径**这一族算数、在**资产**那一族不算数 ✓ ✓
    # ⚠️ **x2 与 x3 互斥**（同时开会 AND 成极严条件）⇒ 只开其一 ✓ ✓
    "x3": ("数仓建模语义", "批量处理语义", "数据质量语义",
           "数据资产语义", "指标口径语义", "元数据血缘语义"),
}

#: 检索轨迹里留痕的键（抽证要看得见 —— 静默抽证 = 查不出来源）
JUDGE_BINDING_TRACE_KEY = "judge_semantic_binding"


def resolve_semantic_binding(name: Optional[str]) -> frozenset:
    """旗名 ⇒ 生效的子项集合。None/空 ⇒ 空集（现制逐位不变）。

    **未知子项直接抛错**（不静默忽略）——
    静默的后果是「以为治了、其实没治」，与 `resolve_scale_recal` 同款纪律 ✓✓。
    """
    if name is None:
        return frozenset()
    text = str(name).strip()
    if not text:
        return frozenset()
    parts = {p.strip().lower() for p in text.split("+") if p.strip()}
    unknown = sorted(parts - set(JUDGE_BINDING_KEYS))
    if unknown:
        raise ValueError(
            f"未知的 JUDGE_SEMANTIC_BINDING 子项：{unknown}；"
            f"合法取值：{list(JUDGE_BINDING_KEYS)}（可用 '+' 组合）"
        )
    return frozenset(parts)


#: 绑定信号集的缓存 —— 按 (路径, mtime) 失效，改了 JSON 立刻生效 ✓✓
_BINDING_SPEC_CACHE: Optional[Tuple[str, float, Dict[str, Dict[str, List[str]]]]] = None


def _binding_specs() -> Dict[str, Dict[str, List[str]]]:
    """取绑定信号集（触发/排除/要求侧/证据侧）✓✓

    ⚠️ **读不到文件 / 段落缺失 ⇒ 空** ⇒ 等价于「没有绑定任何要求」✓✓；
    ⚠️ **段落结构不对 ⇒ 抛错**（不静默当空）✓✓。
    """
    global _BINDING_SPEC_CACHE
    from app.data.build_vocabulary import (
        DEFAULT_OVERRIDES_PATH,
        load_requirement_signal_overrides,
    )

    try:
        mtime = os.path.getmtime(DEFAULT_OVERRIDES_PATH)
    except OSError:
        mtime = -1.0
    cached = _BINDING_SPEC_CACHE
    if cached and cached[0] == DEFAULT_OVERRIDES_PATH and cached[1] == mtime:
        return cached[2]

    specs = load_requirement_signal_overrides(DEFAULT_OVERRIDES_PATH)
    _BINDING_SPEC_CACHE = (DEFAULT_OVERRIDES_PATH, mtime, specs)
    return specs


def requirement_semantics(
    requirement: StructuredRequirement,
) -> List[str]:
    """这条要求命中哪些绑定语义（旗关 ⇒ 空列表 ⇒ 现制逐位不变）✓✓

    命中 = 语义所属的旗开着 **且** 要求文本命中该语义的「触发信号」
    **且** 没命中「排除信号」。

    ⚠️ **只看要求文本** —— 绑定是**要求侧**的属性，
    不看证据 ⇒ 同一条要求在不同简历上的绑定一致 ✓✓（可解释、可复现）。
    """
    flags = resolve_semantic_binding(settings.JUDGE_SEMANTIC_BINDING)
    if not flags:
        return []
    specs = _binding_specs()
    if not specs:
        return []
    text = requirement.text or ""
    out: List[str] = []
    for flag, names in JUDGE_BINDING_SEMANTICS.items():
        if flag not in flags:
            continue
        for name in names:
            spec = specs.get(name)
            if not spec:
                continue
            if not any(t in text for t in spec.get("触发信号") or []):
                continue
            if any(x in text for x in spec.get("排除信号") or []):
                continue
            out.append(name)
    return out


def evidence_carries_semantics(
    evidence: EvidenceBlock,
    semantics: Sequence[str],
    specs: Dict[str, Dict[str, List[str]]],
) -> bool:
    """这条证据带不带这些语义（**子串口径**，大小写不敏感）✓✓

    ⚠️ 口径与匹配层**故意不同**：
    匹配层判的是「信号命中」（词项级），这里判的是「这段话有没有在说这件事」
    —— 蹭证正是「命中了词、但说的不是这件事」✓✓。
    """
    hay = evidence_haystack(evidence).lower()
    for name in semantics:
        markers = (specs.get(name) or {}).get("证据侧信号") or []
        if not any(m.lower() in hay for m in markers):
            return False
    return True


def _semantics_by_caliber(
    semantics: Sequence[str],
    specs: Dict[str, Dict[str, List[str]]],
) -> Tuple[List[str], List[str]]:
    """⇒ (行级语义, 证据级语义) ✓✓

    **两种口径**（卡 §2 对四个子项的措辞不同 ⇒ 机制也不该一刀切）：

    | 口径 | 含义 | 用在 |
    |---|---|---|
    | **行级** | 这一行**整体**成立与否：所有命中证据里**没有一条**带该语义 ⇒ 整行不成立（全部抽掉 ⇒ 简历未证明） | **A1**（卡 §1：「要求…**方成立**」⇒ 行级） |
    | **证据级** | **逐条**证据算不算数：不带该语义的证据**单独**抽掉 | **T / Q / A2r**（卡 §1/§2：「证据须含…」「排除共现假命中」） |
    """
    row_level: List[str] = []
    ev_level: List[str] = []
    for name in semantics:
        spec = specs.get(name) or {}
        if (spec.get("口径") or "证据级") == "行级":
            row_level.append(name)
        else:
            ev_level.append(name)
    return row_level, ev_level


def _write_binding_trace(
    requirement: StructuredRequirement,
    semantics: Sequence[str],
    dropped: Sequence[str],
) -> None:
    """把「抽掉了哪几条证据」写进要求的检索轨迹 ✓✓

    抽证必须留痕 —— 静默抽证等于换了一套口径却不说。
    """
    trace = requirement.search_trace
    if not isinstance(trace, dict):
        trace = {}
        requirement.search_trace = trace
    trace[JUDGE_BINDING_TRACE_KEY] = {
        "语义": list(semantics),
        "抽掉证据": list(dropped),
    }


def effective_signals(requirement: StructuredRequirement) -> List[str]:
    """这条要求判定时实际可用的信号全集。

    **两条路径必须用同一份。** 纯计算路径（`match_evidence`）与模型路径
    （把模型报来的信号映射回规范写法）如果用不同的信号列表，
    同一次评分里「模型判的」和「降级判的」会给出不同的命中数 ——
    那不是降级，那是换了一套口径。

    三部分：
    1. 词表回填的 `signals`（对齐阶段写的）
    2. 门槛的 `required_signals` —— 门槛项的正向信号也参与匹配，
       否则门槛要求的证据（如「本科学历」）永远匹配不上，门槛恒为「未提及」
    3. 能力名 —— 也算一条待证明的信号

    **第四部分（立项卡 D · A2r）**：绑定语义的**要求侧信号** ——
    「这条要求要的是设计栅格，可词表里只有『规范』」时，
    加上要求侧信号才能把**真证据**（如「栅格系统」）检索出来 ✓✓。
    ⚠️ **只加信号、不动计数口径**（细项/身份仍来自词表）⇒ 命中数口径不变 ✓✓。
    """
    signals: List[str] = []
    for s in (requirement.signals or []):
        if s and s not in signals:
            signals.append(s)
    if requirement.is_gate and requirement.gate_rule:
        for s in requirement.gate_rule.get("required_signals") or []:
            if s and s not in signals:
                signals.append(s)
    cap = requirement.capability
    if cap and cap not in signals:
        signals.append(cap)
    semantics = requirement_semantics(requirement)
    if semantics:
        # ⚠️ **只有旗开着才读信号集** —— 旗关时连文件都不读 ⇒ 现制逐位不变 ✓✓
        specs = _binding_specs()
        for name in semantics:
            for s in (specs.get(name) or {}).get("要求侧信号") or []:
                if s and s not in signals:
                    signals.append(s)
    return signals



def evidence_haystack(evidence: EvidenceBlock) -> str:
    """这条证据用于信号匹配的全部文本。

    **两条路径必须调同一个函数** —— 纯计算路径（`match_evidence`）
    与模型路径（`validate_citations`）匹配的对象一旦不同，
    命中数就会系统性偏差：那不是判断差异，是口径差异。

    拼三样：原文、动作、技术。抽取阶段模型会把原文里出现过的技术
    整理进 `tech`（原文「用 Java 与 Spring Cloud 开发订单系统」，
    `tech` 可能是「Java, Spring Cloud, MySQL」），
    纯计算路径认这些，模型路径也得认。
    """
    return " ".join(filter(None, [
        evidence.raw_quote, evidence.action or "", evidence.tech or "",
    ]))


def matcher_hit_signals(
    requirement: StructuredRequirement,
    evidence: EvidenceBlock,
) -> List[str]:
    """这条证据命中了哪些规范信号 —— **匹配器算的**。

    **两条路径必须用这一个函数** ✓ ✓：
    纯计算路径（`match_evidence`）与模型路径（落档时的命中数）
    各拼一份 ⇒ 拼装口径一漂，两条路径的命中数就不可比 ✓ ✗。

    ⚠️ **这里算的是「证据里能匹配上的信号」，不是「模型报上来的信号」** ✓ ✓
    —— 两者的差别就是 `docs/V3.1-稳定性实测报告.md` §2.2 那 27% 翻转的来源：
    模型报的信号清单每次跑都不一样（少报、报花、报到对不上的证据上），
    拿它当命中数 ⇒ 同一条要求在三连跑里能落三个档 ✓ ✗。

    信号全集用 `effective_signals`，匹配对象用 `evidence_haystack`
    —— **与模型路径校验信号时用的是同一份** ✓ ✓。
    """
    signals = effective_signals(requirement)
    if not signals:
        return []
    return hit_signals(evidence_haystack(evidence), signals)


def match_evidence(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
) -> List[MatchedEvidence]:
    """把要求与证据对上。

    命中判据：证据的原文／动作／技术里能匹配上要求的**规范信号**
    （信号全集统一由 `effective_signals` 给）。

    **命中集恒为有效信号全集的子集。** 没有任何兜底分支能产出
    全集之外的信号 —— 兜底用的都是另一套匹配规则（裸子串），
    会把「Java」命中到「JavaScript」、「Go」命中到「Golang」，
    于是纯计算路径比模型路径更松，两条路径的命中数不可比。
    模型路径产不出集外的信号，纯计算路径也不该产得出。

    信号全集统一由 `effective_signals` 给 —— 与模型路径共用一份。
    拼串统一由 `evidence_haystack` 给 —— 与模型路径共用同一份匹配对象。
    命中怎么算统一由 `matcher_hit_signals` 给 ✓ ✓
    —— 两条路径**不许各算一份** ✓ ✗。

    ⚠️ **判定层语义绑定（立项卡 D）**：旗开着且这条要求绑定了语义时，
    **证据里没有该语义 ⇒ 这条证据不算数**（蹭证：命中了词、说的却不是这件事）
    ⇒ 抽完一条不剩 ⇒ 走「简历未证明」（`judge_requirement` 的空匹配分支）✓✓。
    ⚠️ **两种口径**（`_semantics_by_caliber`）：
    **行级**（A1）—— 所有命中证据里没有一条带该语义 ⇒ **整行抽掉**；
    **证据级**（T / Q / A2r）—— **逐条**抽掉 ✓✓。
    ⚠️ **旗关时这段代码不执行 ⇒ 现制逐位不变** ✓✓。
    """
    matched: List[MatchedEvidence] = []
    semantics = requirement_semantics(requirement)
    specs = _binding_specs() if semantics else {}
    dropped: List[str] = []
    for ev in evidences:
        hits = matcher_hit_signals(requirement, ev)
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

    if semantics:
        row_level, ev_level = _semantics_by_caliber(semantics, specs)
        # ---- 证据级：逐条抽（不带该语义的证据不算数）✓✓
        if ev_level:
            keep: List[MatchedEvidence] = []
            for m in matched:
                if evidence_carries_semantics(m.evidence, ev_level, specs):
                    keep.append(m)
                else:
                    dropped.append(m.evidence.ev_code)
            matched = keep
        # ---- 行级：整行成立与否（一条都不带 ⇒ 这一行不成立）✓✓
        if row_level and matched:
            missing = [
                name for name in row_level
                if not any(evidence_carries_semantics(m.evidence, [name], specs)
                           for m in matched)
            ]
            if missing:
                dropped.extend(m.evidence.ev_code for m in matched)
                matched = []
    if dropped:
        _write_binding_trace(requirement, semantics, dropped)
    return matched


# 相似召回的条数上限。
#
# 5 条是权衡出来的：太少救不回「差一点」的证据，
# 太多会把不相关的经历塞给模型，模型要一条条否，提示词也变长。
SIMILAR_RECALL_K = 5


@dataclass
class CandidateSet:
    """候选证据集 —— 送进模型判定的范围

    **两个来源，分开记**

    - `strict`：信号词面命中的（`match_evidence` 的结果）
    - `similar`：词面相似度召回的

    分开记是因为检索轨迹要诚实：
    用户要能看到「哪些是搜到的、哪些是相似召回的、模型自己否了哪些」。
    """

    strict: List[MatchedEvidence] = field(default_factory=list)
    similar: List[MatchedEvidence] = field(default_factory=list)

    @property
    def all(self) -> List[MatchedEvidence]:
        return self.strict + self.similar

    def codes(self) -> List[str]:
        return [m.evidence.ev_code for m in self.all]


def build_candidates(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
    similar_k: int = SIMILAR_RECALL_K,
) -> CandidateSet:
    """组候选集：严格命中 ∪ 词面相似 Top-K。

    **为什么要有相似召回**
    判定层的信号匹配是词项级的（`signal_matches` 第三条路径：
    信号包含查询的某个词项）—— 所以「Java开发」这类复合信号
    严格匹配**能**捞到（词项 `java` 落在信号 `java开发` 里）。

    相似召回真正要救的缺口是：**信号词项与证据毫无重叠，
    但要求与证据有字面重叠**。

    ⚠️ 相似召回用的查询串与对齐检索**同源**：
    **`retrieval_query(requirement.capability, requirement.text)`**
    （归一化后取词项），**不是信号全集** ——
    能力名在信号全集里，但要求原文不在。
    文档里写「要求原文」时，指的正是这个查询串的结果。

    相似召回把「差一点」的证据送到模型面前，模型仍然可以否掉它 ——
    候选集不是「放宽标准」，只是「把门开大一点，让模型自己判」。
    """
    strict = match_evidence(requirement, evidences)
    strict_codes = {m.evidence.ev_code for m in strict}

    query = normalize_for_match(
        retrieval_query(requirement.capability, requirement.text)
    )
    terms = query_terms(query)

    scored: List[Tuple[float, MatchedEvidence]] = []
    for ev in evidences:
        if ev.ev_code in strict_codes:
            continue
        hay = normalize_for_match(evidence_haystack(ev))
        ratio = covered_ratio(query, hay, terms)
        if ratio <= 0:
            continue
        tr = ev.time_range or {}
        scored.append((ratio, MatchedEvidence(
            evidence=ev,
            # 相似召回只负责把证据送到模型面前 —— 到底命中哪几个信号，
            # 由模型判。字符串匹配器说了不算。
            hit_signals=[],
            signal_count=0,
            is_recent=bool(tr.get("recent_3y")),
            is_stale=bool(tr.get("all_before_5y")),
        )))

    # 排序：覆盖率高的在前；同分按 ev_code 排，保证可复现
    scored.sort(key=lambda pair: (-pair[0], pair[1].evidence.ev_code))
    similar = [m for _ratio, m in scored[:similar_k]]
    return CandidateSet(strict=strict, similar=similar)


def compute_tier_from_matched(
    requirement: StructuredRequirement,
    matched: Sequence[MatchedEvidence],
    required_signals_hit: int = 2,
    anchor_order: Optional[Sequence[str]] = None,
) -> Tuple[str, Optional[int], int, str, AnchorFacts]:
    """候选集 → 状态与分数 —— **两条路径共用这一份** ✓ ✓

    ⚠️ **口径 ③（主理人 2026-12-02 拍板）** ✓ ✓ ——
    **命中数与档位一律按「候选集」算** ✓ ✓：
    模型只写证据与推理，**不决定分数** ✓ ✓。
    ⇒ 给定同一份证据集，状态与分数**逐位可复现** ✓ ✓
    （`docs/V3.1-稳定性实测报告.md` §6.5 · `docs/V3.1-上线门槛推进方案.md` §6 决策 ③）。

    **纯计算路径与模型路径都从这里取档位** ✓ ✓ ——
    各算一份 ⇒ 两条路径会漂 ⇒ 「降级」就变成「换了一套口径」✓ ✗。

    `anchor_order` 是锚点属性的查阅顺序 —— 命中多条证据时按它挑最优证据 ✓ ✓。
    """
    accepted = [
        AcceptedEvidence(evidence=m.evidence, hit_signals=list(m.hit_signals))
        for m in matched
    ]
    best = select_best(accepted, anchor_order)
    role = (best.evidence.role or "参与") if best else "参与"
    facts = compute_anchors(requirement, accepted, role)
    state, score = apply_anchor_table(facts, required_signals_hit)
    return state, score, facts.hit_signal_count, role, facts


def _write_year_trace(requirement: StructuredRequirement, row: Dict) -> None:
    """把年限通道的观测行写进要求的检索轨迹（`search_trace` 本来就是 JSON 列）。

    与 `anchors.mark_counting_basis` 同一个落点：要求的轨迹对象可能为 None，
    先补成 dict 再写 —— 两条判定路径都会把 `requirement.search_trace`
    抄进判定结果（模型路径是 dict 拷贝），落库是白拿。
    """
    trace = requirement.search_trace
    if not isinstance(trace, dict):
        trace = {}
        requirement.search_trace = trace
    trace[YEAR_VERIFY_TRACE_KEY] = row


def year_channel_attempt(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
) -> Optional[Dict]:
    """年限验真通道的**统一接线** —— 两条判定路径共用这一份。

    （波 2 Task 3 接线；波 2 Task 4.5 按控制器裁决修正输入口径。）

    - 开关关 / 抽不出 N ⇒ None 且**不写轨迹**（与现状逐位一致）；
    - 抽得出 N ⇒ 无论接管与否都写 `search_trace["year_verify"]`
      （行为规格第 7 条的键形状，`took_over` 区分接管与退回）；
    - 接管 ⇒ 返回 `verdict_from_years` 的裁决 dict（state / score / reason /
      missing_points / cited_ev / year_verify_basis）；
    - 守卫退回（缺时间数据等）⇒ None，现状口径原样。

    **输入口径（Task 4.5）**：`evidences` 是**简历级**证据全集（两个接线点
    都拿得到它）—— U 的并集吃全部 `source=工作经历` 的块（候选集漏掉
    qualifying 块会把真满足杀成部分，Task 4 实测 1 条假杀）；
    「相关」判据 = 对每块直接做 `matcher_hit_signals` 信号命中测试
    （与 `match_evidence`/模型路径同一个匹配函数，不许另写一份），
    不再要求块在候选集里、也不再消费 `MatchedEvidence.hit_signals`。
    ⚠️ **判定层语义绑定（立项卡 D）**：绑定生效时「相关」还要过一遍
    **证据侧语义**（与 `match_evidence` 的抽证同一把尺子）——
    否则被抽掉的蹭证会从年限通道复活（假证照样拿满足）
    ⇒ **一个口径不许两把尺子** ✓✓。
    """
    if not settings.YEAR_VERIFY_ENABLED:
        return None
    text = requirement.text or ""
    if parse_min_years(text) is None:
        return None
    blocks = list(evidences or [])
    semantics = requirement_semantics(requirement)
    specs = _binding_specs() if semantics else {}
    related_flags = [
        bool(matcher_hit_signals(requirement, b))
        and (not semantics
             or evidence_carries_semantics(b, semantics, specs))
        for b in blocks
    ]

    verdict = verdict_from_years(text, blocks, related_flags,
                                 role_of=lambda b: getattr(b, "role", None))
    if verdict is not None:
        basis = verdict["year_verify_basis"]
        row = {
            "n": basis["n"],
            "union_years": basis["union_years"],
            "related_years": basis["related_years"],
            "blocks_dated": basis["blocks_dated"],
            "blocks_total": basis["blocks_total"],
            "took_over": True,
        }
    else:
        # 守卫退回 —— 观测行由探针给（同一批纯函数，不会算出两套数）。
        row = year_channel_probe(text, blocks, related_flags)
        row["took_over"] = False
    _write_year_trace(requirement, row)
    return verdict


def _year_channel_outcome(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
    matched: Sequence[MatchedEvidence],
    required_signals_hit: int,
    anchor_order: Optional[Sequence[str]],
) -> Optional[JudgementOutcome]:
    """纯计算路径的年限通道判定结果。None = 通道不接管（现状口径原样）。

    触发与守卫在 `year_channel_attempt`（与模型路径共用）；这里只做：
    按裁决构造判定结果、补门槛三态。U/R 的输入口径见该函数 docstring
    （Task 4.5 起吃简历级证据全集，不再经候选集）。
    **挂点前提**（`judge_requirement` 里）：严格命中非空 —— 检索都没找到
    对应证据的要求，年限通道不许把它救成满足
    （PRD：「简历未证明 = 完成等价检索后仍无任何对应证据」）。

    **现行档位照算**：接管时也照样跑一遍 `compute_tier_from_matched` ——
    不是为了取它的档位（state/score 由年限裁决说了算），而是为了
    `hit_signal_count` 与 `counting_basis` 等轨迹键与现状**同源**：
    通道接管只换「年限说了算」的那几个字段，不换观测口径。
    """
    verdict = year_channel_attempt(requirement, evidences)
    if verdict is None:
        return None

    _state, _score, hit_count, _role, _facts = compute_tier_from_matched(
        requirement, matched, required_signals_hit, anchor_order)

    outcome = JudgementOutcome(
        req_code=requirement.req_code,
        state=verdict["state"],
        score=verdict["score"],
        cited_ev=list(verdict.get("cited_ev") or []),
        reason=verdict["reason"],
        missing=verdict["missing_points"],
        hit_signal_count=hit_count,
        search_trace=requirement.search_trace,
        conflict=bool(requirement.conflict),
    )
    if requirement.is_gate:
        # 门槛三态不受通道影响 —— 与现状同款：扫全部证据
        # （负向信号、规模下限都在全部证据里，不在候选集里）。
        outcome.gate_state, outcome.gate_reason = judge_gate(
            requirement, evidences, matched)
    return outcome


def judge_requirement(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
    required_signals_hit: int = 2,
    anchor_order: Optional[Sequence[str]] = None,
) -> JudgementOutcome:
    """对一条要求做判定（**纯计算路径**）。

    这是模型不可用时的兜底，也是稳定性采样里不重调模型时走的路。

    `anchor_order` 是**锚点属性的查阅顺序**。
    命中多条证据时按这个顺序挑最优证据；顺序不同可能挑到不同的证据，
    进而给出不同的档位。稳定性采样会传入**扰动过的**顺序 —— 那是有意的：
    如果换个顺序结论就变了，说明判定对内部顺序敏感，
    用户看到的分数会随实现细节漂移。这种敏感必须被测出来。
    """
    matched = match_evidence(requirement, evidences)

    if not matched:
        return _unproven_outcome(requirement, evidences)

    # ---- 年限验真通道（波 2 Task 3，默认关）----
    #
    # `YEAR_VERIFY_ENABLED` 关 ⇒ 这一整块不执行 ⇒ 与旧路径**逐位一致**；
    # 开且抽得出「N 年以上」⇒ 通道尝试接管：真数工作经历起止（并集年限）
    # 来裁决「N 年以上经验」这类要求，缺时间数据自动退回现状口径
    # （spec §3 保守条款：单向引入、缺数据不瞎判）。
    # 挂点在「严格命中非空」之后 —— 检索没找到对应证据的要求
    # 照旧走 `_unproven_outcome`，年限通道无权把它救成满足。
    if settings.YEAR_VERIFY_ENABLED:
        channel_outcome = _year_channel_outcome(
            requirement, evidences, matched, required_signals_hit, anchor_order)
        if channel_outcome is not None:
            return channel_outcome

    # ⚠️ **档位从共用那份算** ✓ ✓ —— 口径 ③（2026-12-02 拍板）
    state, score, hit_count, role, _facts = compute_tier_from_matched(
        requirement, matched, required_signals_hit, anchor_order)

    # **候选证据条数** —— 「命中 0 项」时要说的那句「检索范围内找到 N 条，
    # 但都不足以证明本条要求」里的 N 就是它。
    #
    # 纯计算路径此前不传这个数 → `compose_reason` 的 n==0 分支进不去
    # → 落回「只命中 0 项信号，证据不足」（终审 I-5：与事实相反）。
    # 命中数不为 0 时这个数用不上（文案走别的分支），传 0 也一样 ——
    # 但**统一传真实的数**更诚实：轨迹与文案说的是同一件事。
    n_candidates = len(matched)

    outcome = JudgementOutcome(
        req_code=requirement.req_code,
        state=state,
        score=score,
        # 引用按**证据顺序**取前 5 —— 与改动前一致。
        # 证据顺序是稳定性采样扰动的对象之一，
        # 引用顺序跟着变正是「顺序敏感」的表现。
        cited_ev=[m.evidence.ev_code for m in matched[:5]],
        reason=compose_reason(state, score, role, hit_count,
                              rejected_count=n_candidates),
        missing=build_missing(requirement, state, score, hit_count, role,
                              rejected_count=n_candidates),
        hit_signal_count=hit_count,
        search_trace=requirement.search_trace,
        conflict=bool(requirement.conflict),
    )

    if requirement.is_gate:
        outcome.gate_state, outcome.gate_reason = judge_gate(requirement, evidences, matched)
    return outcome


def _unproven_outcome(
    requirement: StructuredRequirement,
    evidences: Sequence[EvidenceBlock],
) -> JudgementOutcome:
    """简历未证明 —— 完成等价检索后仍无任何对应证据。

    检索轨迹照样落库：PRD §三态判定要求「判定前必须跑等价检索，
    检索轨迹落库」，而「未证明」恰恰是用户最需要看轨迹的状态 ——
    文案里那句「可展开查看检索范围」指的就是它。
    """
    outcome = JudgementOutcome(
        req_code=requirement.req_code,
        state="简历未证明",
        score=None,
        reason=UNPROVEN_REASON,
        missing=UNPROVEN_MISSING,
        hit_signal_count=0,
        search_trace=requirement.search_trace,
        conflict=bool(requirement.conflict),
    )
    if requirement.is_gate:
        # 门槛独立判定 —— 即使没有正向命中，
        # 简历里的冲突表述本身就能判「不通过」。
        outcome.gate_state, outcome.gate_reason = judge_gate(requirement, evidences, [])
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


# 「简历未证明」的固定文案 —— **只有一份**（终审 M-9）。
#
# 这两句以前散在 5 处（`_unproven_outcome` 的 reason/missing、
# `_build_reason` 的未证明分支、`compose_reason` 的底、
# `build_missing` 的未证明分支）——
# PRD 改一次文案要改五处，必漂。收成两个常量。
UNPROVEN_REASON = "简历中未找到相关描述，可展开查看检索范围"
UNPROVEN_MISSING = "简历中未找到相关描述"

# 「命中 0 项」的缺失点 —— **只有一份**。
#
# 「缺少第二个证据信号」是在说「已经有一个、缺第二个」——
# 事实是「一个都没算数」。命中 0 项与命中 1 项是**两件事**，
# 文案必须分开（终审 I-5 / 拍板 5）。
MISSING_ZERO_HITS = "缺少能直接证明本条要求的相关描述"


def degrade_to_unproven(
    state: str, score: Optional[int], reason: str, missing: str,
) -> Tuple[str, Optional[int], str, str]:
    """state ↔ score 不匹配时的降级 —— **状态、分数、文案一起降**。

    **为什么文案也要降**（终审复审 N-1）：

    只改状态不改文案，报告页就会出现这样一行 ——
    状态标签「简历未证明」/ 正文「有明确证据支持：主导，命中 4 项信号」/
    缺失「缺少可量化的成果或达标的规模证明」——
    **三处自相矛盾**，与 I-3 修掉的那一类一模一样。

    **降级之后文案必须是「未证明」那一份** ——
    状态写的是「简历未证明」，正文就必须说「简历中未找到相关描述」，
    不许留着原来那档的「有明确证据支持」。

    **文案不新造** —— 用的是 `UNPROVEN_REASON` / `UNPROVEN_MISSING`
    这**同一份**固定文案（全仓只有这一处）。

    返回 `(state, score, reason, missing)`。
    """
    return "简历未证明", None, UNPROVEN_REASON, UNPROVEN_MISSING


def _build_reason(
    state: str, score: Optional[int], role: str, hit_count: int,
    rejected_count: int = 0, accepted_count: int = 0,
) -> str:
    """锚定表的摘要 —— 一句话说明为什么落到这一档。

    文案必须符合 PRD §文案规范。
    """
    if state == "简历未证明":
        return UNPROVEN_REASON
    if state == "满足":
        if score == 5:
            return f"有明确证据支持：{role}且有量化成果，命中 {hit_count} 项信号"
        return f"有明确证据支持：{role}，命中 {hit_count} 项信号"
    # 部分满足
    if hit_count == 0:
        # **命中 0 项** —— 检索找到了候选证据，但一条都没算数。
        #
        # 与「命中 1 项」必须分开说（终审 I-5）：
        # 前者是「找到了，都没算数」，后者是「有，但只中了一个」。
        # 写「只命中 0 项信号，证据不足」读来像「系统什么都没找到」，
        # 与事实相反 —— 纯计算路径此前就落在这里。
        #
        # **与模型路径共用同一份文案**（`_rejected_note`）——
        # 抄第二份就是 Task 12 的 M1 刚踩过的坑。
        return _rejected_note(rejected_count, accepted_count)
    if hit_count == 1:
        return f"有相关经历，但只命中 {hit_count} 项信号，证据不足"
    if role == "旁观":
        return "有相关经历，但以旁观角色接触，缺少主导或参与的动作证据"
    return "有相关经历，但使用时间在 3–5 年前，时效性不足"


# PRD §文案规范禁词 —— **报告文案不许出现的表述**。
#
# 「你不具备」「缺失该能力」这类话把简历说成不及格，
# PRD 规定报告只陈述「简历里找到了什么／没找到什么」，
# 不替招聘方下否定结论。
#
# **这份清单住在生产代码里，不住在测试里。**
# 模型路径把外部模型的自由文本直接放进报告 ——
# 清单若只在测试里守着，纯计算路径受保护，模型路径没人管。
# 测试 import 这一份，不许再抄一份（抄两份就会漂）。
BANNED_PHRASES: List[str] = [
    "你不具备", "缺失该能力", "能力不足", "未达到要求", "不可投",
]


def sanitize_model_reasoning(text: str) -> Tuple[str, List[str]]:
    """模型自由文本 → 可以进报告的文本 + 命中的禁词。

    **命中禁词就整段拦下**（返回空串），不是就地替换 ——
    就地替换要按状态选替换词，而模型文本的状态归属无从判断；
    拦下之后报告里只剩系统摘要（那份永远符合 PRD 文案规范）。

    **被拦下的原文要记进检索轨迹**（不进报告），否则就查不到了。

    模型偶尔胡说 → 系统不能跟着胡说。
    """
    if not text:
        return "", []
    blocked = [w for w in BANNED_PHRASES if w in text]
    if blocked:
        return "", blocked
    return text, []


def compose_reason(
    state: str,
    score: Optional[int],
    role: str,
    hit_count: int,
    model_reasoning: str = "",
    rejected_count: int = 0,
    accepted_count: int = 0,
) -> str:
    """报告里显示的判定理由。

    - 纯计算路径：就是锚定表的摘要（模板）
    - 模型路径：模型写的推理 + 锚定表的摘要

    **未证明用 PRD 的固定文案。** PRD §文案规范规定了这个状态的措辞
    （「简历中未找到相关描述，可展开查看检索范围」），
    模型的话不替换它 —— 但要补一句「检索到几条但都不算数」，
    因为那是用户最想知道的信息。

    **「命中 0 项但检索到了经历」不能写成「只命中 0 项信号，证据不足」。**
    那句话在用户读来是「系统没找到」，而事实是「找到了，都没算数」——
    两件事。文案与事实打架，用户只会觉得系统坏了。
    这种情形用 `_rejected_note` 那句（与未证明分支共用一份，不抄第二份）。
    **那条分支在 `_build_reason` 里** —— 纯计算路径与模型路径都从那里走，
    两条路径同一件事、同一句话。

    `rejected_count` 是**被模型否决的候选数**，`accepted_count` 是
    **被模型采纳的候选数** —— 两个数分开，文案才说得准
    （Task 12 修复轮 M1：数字与措辞不许自相矛盾）。
    """
    if state == "简历未证明":
        base = UNPROVEN_REASON
        if rejected_count:
            base += "\n" + _rejected_note(rejected_count, accepted_count)
        return base
    summary = _build_reason(
        state, score, role, hit_count, rejected_count, accepted_count)
    if model_reasoning:
        # **模型那段加标签。** 没有标签时，用户在同一段里读到
        # 「简历里主导过 Java」与「证据不足」这样的两句打架的话，
        # 分不清哪句是模型说的、哪句是系统判的。
        # 纯计算路径不传 `model_reasoning` —— 那一路的文案一个字都不动。
        return f"模型推理：{model_reasoning}\n{summary}"
    return summary


def _rejected_note(rejected_count: int, accepted_count: int = 0) -> str:
    """「检索范围内找到 N 条相关经历，但都不足以证明本条要求」。

    **这一句只有一份。** 「简历未证明」分支与「模型全否但检索有结果」
    分支说的是同一件事 —— 检索找到了证据，证据没算数 ——
    抄两份就会漂：改了一处，报告里两种状态的话就不一样了。

    **有被采纳的证据时不能说「都不足以证明」**（Task 12 修复轮 M1）：
    数字与措辞必须对得上。模型采纳了 1 条、否了 2 条时，
    旧口径写成「找到 3 条，但都不足以证明」—— 与事实相反
    （那 1 条被采纳了，只是它的信号没在原文里核验上）。
    """
    if accepted_count:
        return (
            f"检索范围内找到 {rejected_count + accepted_count} 条相关经历，"
            f"其中被采纳的 {accepted_count} 条未产生命中项，"
            f"其余 {rejected_count} 条不足以证明本条要求"
        )
    if not rejected_count:
        # **一条都没检索到** —— 这不该走到「部分满足」分支
        # （真走到了，说明上游把「检索为空」写成了「命中 0 项」）。
        # 不编一个「找到 0 条」出来 —— 那句话读着像系统坏了。
        return "有相关经历，但都不足以证明本条要求"
    return f"检索范围内找到 {rejected_count} 条相关经历，但都不足以证明本条要求"


def build_missing(
    requirement: StructuredRequirement,
    state: str, score: Optional[int], hit_count: int, role: str,
    rejected_count: int = 0, accepted_count: int = 0,
) -> str:
    """缺失点，一句话。

    **为什么是公开的**：模型路径（`model_judging.py`）也要用「缺失点」文案。
    跨模块 import 一个下划线开头的私有名在本项目里不合适，
    而且 linter 会报。

    **「简历未证明」的文案与纯计算路径逐字相同。**
    纯计算路径在检索为空时提前 `return _unproven_outcome(...)`，
    写的是「简历中未找到相关描述」；模型路径走到这里。
    两条路径同一个逻辑结果（未证明）却给出不同的「缺失」文案，
    用户看到的就是「模型调通了报告里没有缺失行，模型没调成就有」——
    同一个逻辑结果，长出两种样子。

    **「命中 0 项但检索到了经历」不能说「缺少第二个证据信号」** ——
    那是在说「已经有一个、缺第二个」，事实是「一个都没算数」。
    """
    if state == "简历未证明":
        return UNPROVEN_MISSING
    if state == "满足":
        if score == 5:
            return ""
        return "缺少可量化的成果或达标的规模证明"
    if state == "部分满足":
        if hit_count == 0:
            # **命中 0 项** —— 「一个都没算数」，不是「缺第二个」。
            # 缺失点这一句**只有一份**（与模型路径共用）。
            return MISSING_ZERO_HITS
        if hit_count <= 1:
            return "缺少第二个证据信号"
        if role == "旁观":
            return "缺少主导或参与的动作证据"
        return "缺少近 3 年内的使用证据"
    return ""
