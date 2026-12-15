"""落库 —— 把分析结果写入快照表

PRD §数据表 与 §权重第 4 条：
- 权重按 jd_hash 全局共享，同一 jd_hash 只允许一条记录，重复提交命中即返回既有权重，**不重算**
- 结构化结果与权重原子写入同一次落库
- 用户调整的系数单独存储，不写回基础权重
- report_snapshot.weight_profile 记录本次实际使用的权重档案版本

可复现性：给定 (jd_hash, resume_hash, config_version, model_ver, prompt_ver)，
分数可完全复现；任一参与计算的输入发生变化，都必须生成新的快照而不是复用旧的。
"""

import json
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.analysis import (
    Evidence,
    Judgement,
    ReportSnapshot,
    Requirement,
    UserWeightAdjust,
    WeightProfile,
)
from app.models.snapshot import JobSnapshot, ResumeSnapshot
from app.services.analysis import AnalysisResult
from app.services.judging import degrade_to_unproven
from app.services.scoring import (
    JudgementResult,
    aggregate,
    apply_must_floor,
    apply_user_coefficients,
    assign_band,
    must_ratio,
    validate_state_score,
)

CONFIG_VERSION = "3.1.0"
PROMPT_VER = "v31-structuring-1"
MODEL_VER = settings.LLM_MODEL

# ⚠️ **档位线不在这里** ✓ ✓ ——
# 唯一来源是 `app/core/config.py` 的 `settings` 里的那一份 ✓ ✓
# （原先这里留过一份副本 ⇒ 改一处忘一处 ⇒ 档位线对不上 ✓ ✗ ⇒ 已删 ✓ ✓）。


def extract_profile_weights(profile) -> Optional[Tuple[Dict[str, float], str]]:
    """从权重档案行取出可复用的权重与要求集哈希。

    PRD §权重第 4 条：命中 jd_hash 已有档案就直接复用、不重算。
    调用方（API 层）在跑分析**之前**就要用到它 —— 所以这一步得独立出来，
    不能藏在 `persist_analysis` 里（那已经是落库之后了）。

    返回 (权重映射, 要求集哈希)；档案不存在或内容不合法时返回 None。
    """
    if profile is None:
        return None
    data = getattr(profile, "weight_profile", None)
    if not isinstance(data, dict) or not data:
        return None

    weights: Dict[str, float] = {}
    for code, entry in data.items():
        if not isinstance(entry, dict):
            continue
        try:
            weights[code] = float(entry.get("weight", 0.0))
        except (TypeError, ValueError):
            continue
    if not weights:
        return None

    return weights, getattr(profile, "requirement_set_hash", "") or ""


def is_rerun_cache_hit(snapshot, window_start: float) -> bool:
    """这份快照能不能当缓存直接返回。

    PRD §性能与成本：单次评分调用超过 40 次（`high_cost`）时，
    **该次评分不写缓存** —— 所以这种快照不进缓存命中，
    下次同样的输入要重新算。

    报告快照本身照写（PRD 要求它带上 `high_cost=true` 标记），
    只是不再被当成缓存命中直接返回。

    纯函数，不碰数据库 —— 这样不起数据库基座也能测。
    """
    if snapshot is None:
        return False
    created = snapshot.created_at
    if created is None:
        # 老快照没有时间戳 —— 判不出在不在窗口内，不能算命中。
        return False
    created_ts = created.timestamp()
    if created_ts < window_start:
        return False
    if getattr(snapshot, "high_cost", 0):
        return False
    return True


def persist_analysis(
    db: Session,
    user_id: int,
    result: AnalysisResult,
    jd_text: str,
    resume_text: str,
    job_name: Optional[str] = None,
    company_name: Optional[str] = None,
    resume_name: Optional[str] = None,
    job_snapshot_id: Optional[int] = None,
) -> int:
    """把一次分析完整落库，返回 report_id。

    全部写入包在一次事务里 —— PRD §权重：结构化结果与权重原子写入。

    ⚠️ **`job_snapshot_id`** ✓ ✓ —— 提交时就建好的那条 JD 快照 ✓ ✓
    → **复用它**，不新建 ✓ ✓
    → 因为**报告页的 URL id 就是它** ✓ ✓
    → 新建一条的话，提交返回的 id 就**对不上报告**了 ✓ ✗
    → （这是 V3.1 里 `jobs.id` 与 `job_snapshots.id` **两个 id 空间**的根源 ✓ ✗）
    """
    # ---- 1. 权重档案（按 jd_hash 全局共享）
    profile = (
        db.query(WeightProfile)
        .filter(WeightProfile.jd_hash == result.jd_hash)
        .first()
    )
    weight_profile_data = {
        r.req_code: {
            "weight": w,
            "level": r.level,
            "detail": r.weight_detail,
            "is_gate": r.is_gate,
        }
        for r, w in zip(result.requirements, result.weights)
    }

    if profile is None:
        profile = WeightProfile(
            jd_hash=result.jd_hash,
            requirement_set_hash=result.requirement_set_hash,
            weight_profile=weight_profile_data,
            alpha_used=result.alpha_used,
            prior_version=None,
            config_version=CONFIG_VERSION,
        )
        db.add(profile)
    else:
        # PRD：同一 jd_hash 只允许一条记录，命中即返回既有权重，不重算。
        # 但要求集变了（结构化版本变化）时必须更新 —— 可复现性要求。
        if profile.requirement_set_hash != result.requirement_set_hash:
            profile.requirement_set_hash = result.requirement_set_hash
            profile.weight_profile = weight_profile_data
            profile.alpha_used = result.alpha_used
            profile.config_version = CONFIG_VERSION

    db.flush()

    # ---- 1.5 模型输入缓存（要求集 / 证据集）
    #
    # ⚠️ **只缓存模型跑出来的** ✓ ✓ ——
    # 结构化/抽证**降级兜底**出来的结果不进缓存 ✓ ✓：
    # 兜底是模型调用失败时的临时结果，缓存它 ⇒ 以后永远不再重试模型 ✓ ✗。
    #
    # ⚠️ **要求集缓存的是「对齐前」的那一份** ✓ ✓ ——
    # 见 `app/services/input_cache.py` 的模块说明 ✓ ✓。
    #
    # ⚠️ **这里用 `publish_*`（先到先得）而不是 `store_*`（覆盖写）** ✓ ✓ ——
    # 生产链路已经在**结构化跑完那一刻**发布过正本了 ✓ ✓；
    # 到这里再覆盖写 ⇒ 把正本换掉 ⇒ 并发跑的那几条又各算各的 ✓ ✗。
    # （`publish_*` 遇到已有正本会**保留它** ✓ ✓ ⇒ 这里只是幂等兜底 ✓ ✓。）
    from app.services.input_cache import (
        publish_jd_requirements,
        publish_resume_evidences,
    )
    from app.services.structuring import StructuredRequirement

    if result.structure_cacheable and result.structured_requirements:
        publish_jd_requirements(
            db,
            result.jd_hash,
            [
                StructuredRequirement(**row)
                for row in result.structured_requirements
            ],
        )
    if result.evidence_cacheable and result.evidences:
        publish_resume_evidences(db, result.resume_hash, result.evidences)

    # ---- 2. 输入快照
    #
    # ⚠️ **优先复用提交时建好的那条** ✓ ✓ —— 见函数说明 ✓ ✓
    job_snap = None
    if job_snapshot_id is not None:
        job_snap = (
            db.query(JobSnapshot)
            .filter(
                JobSnapshot.id == job_snapshot_id,
                JobSnapshot.user_id == user_id,
            )
            .first()
        )
    if job_snap is None:
        job_snap = JobSnapshot(
            user_id=user_id,
            job_name=job_name,
            company_name=company_name,
            content=jd_text,
            jd_hash=result.jd_hash,
        )
        db.add(job_snap)
        db.flush()
    else:
        # 复用时把可能变了的字段补上 ✓ ✓
        # （提交时快照里的 jd_hash 与这里算出来的是同一个值 ✓ ✓ —— 同一个函数 ✓ ✓）
        job_snap.jd_hash = result.jd_hash
        if job_name:
            job_snap.job_name = job_name
        if company_name:
            job_snap.company_name = company_name

    resume_snap = ResumeSnapshot(
        user_id=user_id,
        name=resume_name,
        content=resume_text,
        resume_hash=result.resume_hash,
    )
    db.add(resume_snap)
    db.flush()

    # ---- 3. 报告快照
    agg = result.aggregate
    report = ReportSnapshot(
        user_id=user_id,
        job_snapshot_id=job_snap.id,
        resume_snapshot_id=resume_snap.id,
        jd_hash=result.jd_hash,
        resume_hash=result.resume_hash,
        weight_profile=weight_profile_data,
        config_version=CONFIG_VERSION,
        requirement_set_hash=result.requirement_set_hash,
        score=agg.score if agg else None,
        coverage=agg.coverage if agg else 0.0,
        band=result.band,
        stability=result.stability.to_dict() if result.stability else None,
        high_cost=1 if result.high_cost else 0,
        degraded=1 if result.degraded else 0,
        version="3.1",
        llm_calls=result.llm_calls,
        # ⚠️ **拦截/降级日志落库** ✓ ✓ —— PRD §上线门槛第 3 条：「拦截日志可查」。
        # 以前这批 notes 只活在内存里 ⇒ 拦截了却查不到 ✓ ✗。
        # ⚠️ **有上限** ✓ ✓ —— notes 是无界的（每条证据都可能产生一条）✓ ✗
        # → 全存会把快照撑大 ✓ ✗。前 50 条 ✓ ✓（够看出「哪条被拦了」✓ ✓）。
        notes=(result.notes or [])[:50],
        # 阶段级耗时 ✓ ✓ —— 没有分解就优化不了 90 秒那条目标 ✓ ✗
        stage_timings=result.stage_timings or None,
    )
    db.add(report)
    db.flush()

    job_snap.report_id = report.id
    resume_snap.report_id = report.id

    # ---- 4. 要求项
    req_ids: Dict[str, int] = {}
    for r, w in zip(result.requirements, result.weights):
        row = Requirement(
            job_snapshot_id=job_snap.id,
            req_code=r.req_code,
            text=r.text,
            capability=r.capability,
            capability_tag_id=r.capability_tag_id,
            family_id=r.family_id,
            level=r.level,
            weight_raw=r.weight_detail,
            weight=w,
            rubric=r.rubric,
            substitutes=r.substitutes,
            signals=r.signals,
            gate_rule=r.gate_rule,
            source_span=r.source_span,
            conflict=r.conflict,
        )
        db.add(row)
        db.flush()
        req_ids[r.req_code] = row.id

    # ---- 5. 证据
    ev_ids: Dict[str, int] = {}
    for e in result.evidences:
        row = Evidence(
            resume_snapshot_id=resume_snap.id,
            ev_code=e.ev_code,
            source=e.source,
            time_range=e.time_range,
            role=e.role,
            action=e.action,
            tech=e.tech,
            scale=e.scale,
            result_quant=e.result_quant,
            raw_quote=e.raw_quote,
            span=e.span,
            confidence=e.confidence,
            verified=e.verified,
            signals=e.signals,
        )
        db.add(row)
        db.flush()
        ev_ids[e.ev_code] = row.id

    # ---- 6. 判定留痕
    for r, j in zip(result.requirements, result.judgements):
        state, score = j.state, j.score
        # **文案默认跟判定结果走** —— 降级时才会被换掉（见下）。
        reason, missing = j.reason, j.missing
        trace = j.search_trace

        # **落库校验器强制检查**（PRD §三态判定：
        # 「state 与 score 一一对应，落库校验器强制检查
        # （满足↔{3,4,5}，部分满足↔{1,2}，未证明↔null）」）。
        #
        # **今天以前生产路径一次都没调过它**（终审 I-4）——
        # `analysis.py` 里那句「否则落库校验器会拦下」的注释，
        # 引用的是一个**不存在的守卫**。
        #
        # **不匹配时降级，不抛异常** ——
        # 抛异常会让整份分析失败，用户什么都看不到；
        # 降级丢掉分数但保住报告（终审 I-4 给的取舍）。
        # 降级要**留痕**：写进检索轨迹，事后查得到这一条被改过。
        try:
            validate_state_score(state, score)
        except ValueError:
            # **状态、分数、文案一起降**（终审复审 N-1）——
            # 只降状态不降文案，落库行就是
            # 「简历未证明」配「有明确证据支持：主导，命中 4 项信号」，
            # 报告页上三处自相矛盾。
            # 降级文案只有一份（`judging.degrade_to_unproven` 用的是
            # `UNPROVEN_REASON` / `UNPROVEN_MISSING` 那两句固定文案）。
            state, score, reason, missing = degrade_to_unproven(
                state, score, j.reason, j.missing)
            trace = {
                **(trace or {}),
                "state_score_degraded": (
                    f"状态与分数不匹配（{j.state}/{j.score}），"
                    "已降级为「简历未证明」"
                ),
            }

        row = Judgement(
            requirement_id=req_ids[r.req_code],
            state=state,
            score=score,
            cited_ev=j.cited_ev,
            reason=reason,
            missing=missing,
            search_trace=trace,
            gate_state=j.gate_state,
            gate_reason=j.gate_reason,
            model_ver=MODEL_VER,
            prompt_ver=PROMPT_VER,
            sample_round=0,
        )
        db.add(row)

    db.commit()
    return report.id


def recompute_aggregate(
    db: Session,
    report: ReportSnapshot,
    user_id: int,
) -> dict:
    """按当前用户系数重算聚合。

    PRD 用例 13：调整后重新归一化，并重新施加一次 must 地板。
    门槛项与 must 项不可调。
    """
    reqs = (
        db.query(Requirement)
        .filter(Requirement.job_snapshot_id == report.job_snapshot_id)
        .order_by(Requirement.req_code)
        .all()
    )
    judgements = {
        j.requirement_id: j
        for j in db.query(Judgement)
        .filter(Judgement.requirement_id.in_([r.id for r in reqs]))
        .all()
    }

    levels = [r.level for r in reqs]
    is_gate = [r.gate_rule is not None for r in reqs]
    codes = [r.req_code for r in reqs]
    weights = [r.weight or 0.0 for r in reqs]

    # 取用户系数
    adjusts = (
        db.query(UserWeightAdjust)
        .filter(UserWeightAdjust.user_id == user_id, UserWeightAdjust.jd_hash == report.jd_hash)
        .all()
    )
    coeffs = {a.req_code: a.coefficient for a in adjusts}

    if coeffs:
        weights = apply_user_coefficients(levels, weights, coeffs, is_gate, req_codes=codes)
        weights, k, _ = apply_must_floor(levels, weights)
    else:
        weights, k, _ = apply_must_floor(levels, weights)

    jresults = []
    for r, w in zip(reqs, weights):
        j = judgements.get(r.id)
        if j is None:
            continue
        jresults.append(JudgementResult(
            req_code=r.req_code,
            level=r.level,
            weight=w,
            state=j.state,
            score=j.score,
            gate_state=j.gate_state,
            is_gate=r.gate_rule is not None,
        ))

    agg = aggregate(jresults, weights, levels, coverage_floor=settings.COVERAGE_FLOOR,
                    scale_recal_variant=settings.SCALE_RECAL_VARIANT)

    # 写回要求项的实际权重
    for r, w in zip(reqs, weights):
        r.weight = w

    # 更新报告快照
    report.score = agg.score
    report.coverage = agg.coverage

    db.commit()

    return {
        "score": agg.score,
        "coverage": agg.coverage,
        "must_weight_ratio": must_ratio(levels, weights),
        "weights": {r.req_code: w for r, w in zip(reqs, weights)},
        "gate_conclusion": agg.gate_conclusion,
    }
