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
    jd_hash,
    requirement_set_hash,
    structure_jd,
)
from app.services.vocabulary import TagEntry, VocabularyIndex

# 进度回调：(阶段, 已完成, 总数, 提示)
ProgressFn = Callable[[str, int, int, str], None]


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
    progress: Optional[ProgressFn] = None,
) -> AnalysisResult:
    """跑完整条评分链路。

    参数：
    - user_coefficients: {req_code: 系数}，用户对权重的调整（只作用于非门槛非 must）
    - alpha: 岗位族先验的混入系数。锚定集未达标时恒为 0（PRD §权重第 1 条）
    - band_enabled: 分档开关。锚定集达标前必须为 False
    """
    def report(stage: str, done: int, total: int, msg: str = ""):
        if progress:
            progress(stage, done, total, msg)

    result = AnalysisResult()
    result.alpha_used = alpha

    # ---- 1. 结构化 JD
    report("structuring", 0, 1, "正在拆解 JD 要求")
    requirements, notes = structure_jd(jd_text, llm)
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

    # ---- 4. 抽取证据
    report("evidence", 0, 1, "正在抽取简历证据")
    evidences, enotes = extract_evidence(resume_text, llm)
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

    # ---- 6. 聚合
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

    # ---- 7. 哈希
    result.jd_hash = jd_hash(jd_text)
    result.resume_hash = resume_hash(resume_text)
    result.requirement_set_hash = requirement_set_hash(requirements)

    # ---- 8. 成本
    meter = getattr(llm, "meter", None)
    if meter:
        result.llm_calls = meter.calls
        result.high_cost = meter.over_budget
        if meter.over_budget:
            result.degraded = True
            result.notes.append(
                f"LLM 调用 {meter.calls} 次，超出预算 {meter.budget}，本次结果标记为降级"
            )

    return result
