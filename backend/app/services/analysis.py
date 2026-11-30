"""统一评分内核 —— 一次 run_analysis 走完整条链路

V2.0 的偏差 #10：JD 评分与简历评分各写了一套「提取 → 对齐 → 打分」，
两套逻辑会漂移。V3.1 只有一条链路。

链路：
    结构化 JD → 抽取简历证据 → 逐项判定 → 聚合 → 快照

进度按**真实完成的维度**上报（PRD §流程与状态）：
判定本身并行执行，进度取完成数即可，不允许用假动画拖时长。
"""

import hashlib
import json
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence

from app.core.config import settings
from app.services.alignment import align_requirements
from app.services.evidence import EvidenceBlock, extract_evidence
from app.services.judging import JudgementOutcome, judge_requirement
from app.services.llm import LLMClient, CallMeter
from app.services.scoring import (
    COVERAGE_FLOOR,
    MUST_WEIGHT_FLOOR,
    JudgementResult,
    aggregate,
    apply_must_floor,
    apply_user_coefficients,
    assign_band,
    must_ratio,
    normalize,
)
from app.services.structuring import (
    StructuredRequirement,
    compute_weights,
    detect_conflicts,
    jd_hash,
    requirement_set_hash,
    structure_jd,
    structure_jd_by_rules,
)
from app.services.stability import (
    StabilityReport,
    run_stability,
    select_sampled_codes,
)
from app.services.vocabulary import TagEntry, VocabularyIndex

# 进度回调：(阶段, 已完成, 总数, 提示)
ProgressFn = Callable[[str, int, int, str], None]


def _state_from_score(score: Optional[int]) -> str:
    """由分数反推状态。

    PRD §三态判定要求 state 与 score 一一对应（满足↔{3,4,5}，
    部分满足↔{1,2}，未证明↔null），所以两处必须同步改。
    """
    if not score:
        return "简历未证明"
    return "满足" if score >= 3 else "部分满足"


@dataclass
class AnalysisResult:
    """一次分析的完整结果"""
    requirements: List[StructuredRequirement] = field(default_factory=list)
    weights: List[float] = field(default_factory=list)
    weight_details: List[Dict] = field(default_factory=list)
    evidences: List[EvidenceBlock] = field(default_factory=list)
    judgements: List[JudgementOutcome] = field(default_factory=list)
    aggregate: object = None                       # AggregateResult
    band: Optional[str] = None
    band_enabled: bool = False
    alpha_used: float = 0.0
    jd_hash: str = ""
    resume_hash: str = ""
    requirement_set_hash: str = ""
    stability: Optional[StabilityReport] = None
    llm_calls: int = 0
    high_cost: bool = False
    degraded: bool = False
    notes: List[str] = field(default_factory=list)
    unparsed_note: Optional[str] = None


def resume_hash(text: str) -> str:
    """简历哈希，与 jd_hash 同规则"""
    norm = "".join((text or "").split())
    norm = norm.replace("（", "(").replace("）", ")")
    norm = norm.replace("，", ",").replace("。", ".")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def run_analysis(
    jd_text: str,
    resume_text: str,
    llm: LLMClient,
    index: Optional[VocabularyIndex] = None,
    user_coefficients: Optional[Dict[str, float]] = None,
    alpha: float = 0.0,
    band_thresholds: Optional[Dict[str, float]] = None,
    band_enabled: bool = False,
    stability_enabled: bool = True,
    progress: Optional[ProgressFn] = None,
    stored_weights: Optional[Dict[str, float]] = None,
    stored_requirement_set_hash: Optional[str] = None,
) -> AnalysisResult:
    """跑完整条评分链路。

    参数：
    - user_coefficients: {req_code: 系数}，用户对权重的调整（只作用于非门槛非 must）
    - alpha: 岗位族先验的混入系数。锚定集未达标时恒为 0（PRD §权重第 1 条）
    - band_enabled: 分档开关。锚定集达标前必须为 False
    - stability_enabled: 是否跑稳定性采样（PRD §稳定性）
    - stored_weights / stored_requirement_set_hash: 已落库的权重档案。
      PRD §权重第 4 条：「同一 jd_hash 只允许一条记录，重复提交命中即返回既有权重，
      **不重算**」。命中且要求集没变，就直接用档案里的权重 ——
      否则用户甲乙评同一份 JD，权重会随各自那次模型输出的细微差别而不同。
    """
    def report(stage: str, done: int, total: int, msg: str = ""):
        if progress:
            progress(stage, done, total, msg)

    result = AnalysisResult()
    result.alpha_used = alpha

    # ---- 1. 结构化 JD
    report("structuring", 0, 1, "正在拆解 JD 要求")
    try:
        requirements, notes = structure_jd(jd_text, llm)
    except Exception as e:  # noqa: BLE001
        # PRD §错误码 E_SCHEMA_INVALID：「无需操作，系统降级」
        # 模型输出不合契约不是用户的错，不该把错误甩回给用户。
        requirements, notes = structure_jd_by_rules(jd_text)
        notes.append(f"结构化失败（{e}），已降级为规则匹配")
        result.degraded = True
    result.requirements = requirements
    result.notes.extend(notes)
    report("structuring", 1, 1, f"已拆出 {len(requirements)} 条要求")

    # ---- 2. 计算权重（纯计算，可复现）
    weights, details, wnotes = compute_weights(requirements)
    result.notes.extend(wnotes)
    for r, d in zip(requirements, details):
        r.weight_detail = d
        r.weight = d.get("normalized_weight", 0.0)

    # ---- 2.5 能力对齐：挂靠标准标签，回填证据信号
    alignment = align_requirements(requirements, index)
    result.notes.append(
        f"能力对齐：{alignment.aligned} / {len(requirements)} 条挂靠到标准标签"
    )
    if alignment.unaligned:
        result.notes.append(
            f"未挂靠标准的 {len(alignment.unaligned)} 条已改用原文派生信号："
            f"{'、'.join(alignment.unaligned[:5])}"
        )

    # ---- 2.6 JD 内部矛盾检测
    # 必须在能力对齐之后 —— 冲突要按「同一条能力」分组，
    # 而「是哪条能力」正是对齐这一步定下来的。
    conflict_notes = detect_conflicts(requirements)
    result.notes.extend(conflict_notes)

    # ---- 3. 用户系数 → 重新归一化 → 重新施加 must 地板
    levels = [r.level for r in requirements]
    is_gate = [r.is_gate for r in requirements]
    if user_coefficients:
        adjusted = apply_user_coefficients(
            levels, weights, user_coefficients, is_gate,
            req_codes=[r.req_code for r in requirements],
        )
        weights, k, anomaly = apply_must_floor(levels, adjusted)
        if k is not None:
            result.notes.append(f"must 权重地板生效，压缩系数 k={k:.4f}")
        if anomaly:
            result.notes.append("must_floor_anomaly：单个 must 项压倒了全部其余要求，本次不出档位")
            band_enabled = False
    else:
        weights, k, anomaly = apply_must_floor(levels, weights)
        if k is not None:
            result.notes.append(f"must 权重地板生效，压缩系数 k={k:.4f}")
        if anomaly:
            result.notes.append("must_floor_anomaly：单个 must 项压倒了全部其余要求，本次不出档位")
            band_enabled = False

    for r, w in zip(requirements, weights):
        r.weight = w
    result.weights = weights
    result.weight_details = details

    # ---- 3.5 命中已落库的权重档案 → 直接复用，不重算
    # PRD §权重第 4 条：「同一 jd_hash 只允许一条记录，
    # 重复提交命中即返回既有权重，**不重算**」。
    #
    # 为什么非复用不可：权重虽然由纯函数算出，但输入（要求集）来自模型。
    # 同一份 JD 两次结构化，措辞差一个字，层级或措辞强度就可能变，
    # 权重跟着变 —— 用户甲乙评同一份 JD 看到的分数对不上，
    # 而 PRD 明确要求「权重与分数与甲完全一致」。
    #
    # 要求集变了就重算：档案里的权重对应的是旧要求集，对不上就是错的。
    result.requirement_set_hash = requirement_set_hash(requirements)
    if stored_weights and stored_requirement_set_hash == result.requirement_set_hash:
        reused = []
        for r in requirements:
            w = stored_weights.get(r.req_code)
            if w is None:
                reused = []
                break
            reused.append(w)
        if reused and len(reused) == len(requirements):
            weights = reused
            for r, w in zip(requirements, weights):
                r.weight = w
            result.weights = weights
            result.notes.append("已复用该 JD 的权重档案（要求集未变），权重不重算")
        else:
            result.notes.append("权重档案要求集对不上，本次重算权重")
    elif stored_weights:
        result.notes.append("权重档案的要求集已变，本次重算权重")

    # ---- 4. 抽取证据
    report("evidence", 0, 1, "正在抽取简历证据")
    try:
        evidences, enotes = extract_evidence(resume_text, llm)
    except Exception as e:  # noqa: BLE001
        # 简历里抽不出可验证的证据（如只写了姓名与联系方式），
        # **不是失败**，是「证据不足」——
        # PRD 验收用例 3 明确要求这种情况只出矩阵、不出分数。
        # 抛出去会让整次评分失败，用户看到一句看不懂的报错。
        evidences, enotes = [], [f"证据抽取失败或无有效证据（{e}）"]
        result.degraded = True
    result.notes.extend(enotes)
    result.evidences = evidences
    report("evidence", 1, 1, f"已抽取 {len(evidences)} 条证据")

    # ---- 5. 逐项判定
    total = len(requirements)
    report("judging", 0, total, "正在逐项核对")
    judgements: List[JudgementOutcome] = []
    for i, r in enumerate(requirements):
        outcome = judge_requirement(
            r, evidences,
            required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
        )
        judgements.append(outcome)
        report("judging", i + 1, total, f"正在核对第 {i + 1} 项，共 {total} 项")
    result.judgements = judgements

    # ---- 6. 稳定性采样（PRD §稳定性）
    # must 项与权重前三项采样三次取中位数；分数近档位线时加采到五次；
    # 极差超 8 分标低稳定、档位改区间。
    if stability_enabled:
        report("stability", 0, 1, "正在做稳定性采样")

        def aggregate_fn(sample_scores: Dict[str, int]) -> float:
            """用某一轮采样的 s 聚合出总分（采样层不必知道聚合规则）"""
            jr = [
                JudgementResult(
                    req_code=r.req_code,
                    level=r.level,
                    weight=w,
                    state=_state_from_score(sample_scores.get(r.req_code, 0)),
                    score=sample_scores.get(r.req_code) or None,
                    gate_state=j.gate_state,
                    is_gate=r.is_gate,
                )
                for r, w, j in zip(requirements, weights, judgements)
            ]
            a = aggregate(jr, weights, levels, coverage_floor=settings.COVERAGE_FLOOR)
            return a.score if a.score is not None else 0.0

        sampled_codes = select_sampled_codes(requirements, weights)

        stab_report, median_scores = run_stability(
            requirements,
            evidences,
            aggregate_fn=aggregate_fn,
            sampled_codes=sampled_codes,
            band_thresholds=band_thresholds,
            band_enabled=band_enabled,
            required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
        )
        result.stability = stab_report
        result.notes.append(stab_report.note)

        # 用采样后的分数替换判定结果 —— 这才是「实际采用」的那一份。
        # 只替换 PRD 点名的项：must 项与权重前三项。
        for j in judgements:
            if j.req_code not in set(sampled_codes):
                continue
            m = median_scores.get(j.req_code)
            if m is None or m == j.score:
                continue
            # 分数变了，状态必须跟着变，否则落库校验器（state↔score 一一对应）会拦下。
            # 采样用 0 表示「未证明」，落库要用 None —— PRD §三态判定要求未证明 ↔ null。
            j.score = m if m > 0 else None
            j.state = _state_from_score(m)
    else:
        result.stability = StabilityReport(note="未启用稳定性采样")

    # ---- 7. 聚合
    report("aggregating", 0, 1, "正在生成结论")
    jresults = [
        JudgementResult(
            req_code=r.req_code,
            level=r.level,
            weight=w,
            state=j.state,
            score=j.score,
            gate_state=j.gate_state,
            is_gate=r.is_gate,
        )
        for r, w, j in zip(requirements, weights, judgements)
    ]
    agg = aggregate(jresults, weights, levels, coverage_floor=settings.COVERAGE_FLOOR)
    result.aggregate = agg
    result.band = assign_band(agg.score, band_thresholds or {}, band_enabled)
    result.band_enabled = band_enabled and agg.score is not None
    report("aggregating", 1, 1, "结论已生成")

    # ---- 8. 哈希
    result.jd_hash = jd_hash(jd_text)
    result.resume_hash = resume_hash(resume_text)
    # requirement_set_hash 已在权重复用那一步算好（要在算权重之前拿到）

    # ---- 9. 成本
    meter = getattr(llm, "meter", None)
    if meter:
        result.llm_calls = meter.calls
        # PRD §性能与成本：超过 40 次就标 high_cost（该标记会写进报告快照）。
        # 之前取的是 over_budget（>60），于是这个标记在正常跑时永远不亮。
        result.high_cost = meter.high_cost
        if meter.over_budget:
            result.degraded = True
            result.notes.append(
                f"LLM 调用 {meter.calls} 次（预算 {meter.budget}），"
                f"预算已耗尽，本次结果标记为降级"
            )

    return result
