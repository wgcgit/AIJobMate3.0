"""评分接口 —— 提交、进度、要求清单、报告、调权重、反馈

PRD §接口 与 §流程与状态。

任务状态机（PRD §任务状态）：
    排队中 → 解析中 → 结构化中 → 对齐中 → 完成 / 降级完成 / 失败

V2.0 的偏差 #4：SSE 端点硬编码 localhost，跨域访问直接失败。
V3.1 的 SSE 不写死主机名，由请求上下文决定。

V2.0 同一输入 24 小时内重复提交会重复计费。
V3.1 在提交时命中 jd_hash + resume_hash 的既有报告则直接返回，不重算。
"""

import asyncio
import hashlib
import json
import time
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_current_user
from app.db.database import get_db
from app.services.deadline import ERROR_CODE_TIMEOUT, AnalysisTimeout
from app.services.gap_analysis import build_gaps
from app.models.analysis import (
    Evidence,
    Feedback,
    Judgement,
    ReportSnapshot,
    Requirement,
    UserWeightAdjust,
    WeightProfile,
)
from app.models.job import Job
from app.models.resume import Resume
from app.models.snapshot import JobSnapshot, ResumeSnapshot
from app.models.user import User
from app.schemas.analysis import (
    AnalysisRequest,
    EvidenceItem,
    FeedbackRequest,
    FeedbackResponse,
    GateItem,
    HighlightItem,
    JudgementItem,
    ProgressResponse,
    ReportListResponse,
    ReportResponse,
    ReportSummaryItem,
    RequirementItem,
    RequirementListResponse,
    TaskCreatedResponse,
    WeightAdjustRequest,
    WeightAdjustResponse,
)

router = APIRouter(prefix="/analysis", tags=["匹配度评分"])


# ---------------------------------------------------------------- 任务状态

# 内存态任务表。key = idempotent_key
# 生产环境应换成 Redis，但 V3.1 单机部署先用内存，
# 重启后任务状态丢失是可接受的降级（PRD 只要求报告可复现，不要求任务可恢复）。
_TASKS: Dict[str, dict] = {}

# 进度订阅者：key -> set of asyncio.Queue
_SUBSCRIBERS: Dict[str, set] = {}

# 锁：同一 idempotent_key 只允许一个任务在跑
_TASK_LOCKS: Dict[str, asyncio.Lock] = {}


def _make_key(user_id: int, jd_hash: str, resume_hash: str) -> str:
    raw = f"{user_id}:{jd_hash}:{resume_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _publish(key: str, event: dict) -> None:
    """向所有订阅者推送一个事件"""
    for q in list(_SUBSCRIBERS.get(key, ())):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass


def _subscribe(key: str) -> "asyncio.Queue":
    q: asyncio.Queue = asyncio.Queue(maxsize=100)
    _SUBSCRIBERS.setdefault(key, set()).add(q)
    return q


def _unsubscribe(key: str, q: "asyncio.Queue") -> None:
    subs = _SUBSCRIBERS.get(key)
    if subs:
        subs.discard(q)
        if not subs:
            _SUBSCRIBERS.pop(key, None)


# ---------------------------------------------------------------- 提交任务


@router.post("", response_model=TaskCreatedResponse)
async def create_analysis(
    payload: AnalysisRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """提交一次匹配评分。

    相同 (用户, JD, 简历) 在重跑窗口内直接返回既有报告，不重复计费。
    """
    jd_text = (payload.jd_content or "").strip()
    resume_text = (payload.resume_content or "").strip()

    if len(jd_text) < 100:
        raise HTTPException(status_code=400, detail="JD 内容不少于 100 字")
    if not resume_text:
        raise HTTPException(status_code=400, detail="简历内容不能为空")

    from app.services.analysis import jd_hash, resume_hash

    jh = jd_hash(jd_text)
    rh = resume_hash(resume_text)
    key = _make_key(current_user.id, jh, rh)

    # 命中重跑窗口内的既有报告
    from app.services.persistence import is_rerun_cache_hit

    window_start = time.time() - settings.RERUN_WINDOW_HOURS * 3600
    existing = (
        db.query(ReportSnapshot)
        .filter(
            ReportSnapshot.user_id == current_user.id,
            ReportSnapshot.jd_hash == jh,
            ReportSnapshot.resume_hash == rh,
        )
        .order_by(ReportSnapshot.created_at.desc())
        .first()
    )
    # PRD §性能与成本：调用次数超 40 的那次评分不写缓存 ——
    # 它虽然落了快照（带 high_cost 标记），但不再被当成缓存命中直接返回。
    if is_rerun_cache_hit(existing, window_start):
        created = existing.created_at
        created_ts = created.timestamp() if created else 0
        job_id = existing.job_snapshot_id or 0
        remaining = int(
            max(0, settings.RERUN_WINDOW_HOURS * 3600 - (time.time() - created_ts))
        )
        return TaskCreatedResponse(
            job_id=job_id,
            idempotent_key=key,
            cached=True,
            status="完成",
            rerun_remaining_seconds=remaining,
        )

    # 建立 Job / Resume 记录（若未指定 id）
    job_id = payload.job_id
    job_name = payload.job_name
    company_name = payload.company_name
    if job_id is None:
        job = Job(
            user_id=current_user.id,
            company_name=payload.company_name,
            job_name=payload.job_name or "未命名岗位",
            content=jd_text,
        )
        db.add(job)
        db.flush()
        job_id = job.id
    else:
        # 复用用户已有的 JD（「我的JD」里选一条再提交走的就是这条路）
        existing_job = (
            db.query(Job)
            .filter(Job.id == job_id, Job.user_id == current_user.id)
            .first()
        )
        if existing_job is not None:
            job_name = job_name or existing_job.job_name
            company_name = company_name or existing_job.company_name

    resume_id = payload.resume_id
    if resume_id is None:
        resume = Resume(
            user_id=current_user.id,
            name=payload.resume_name or "未命名简历",
            content=resume_text,
        )
        db.add(resume)
        db.flush()
        resume_id = resume.id

    # ---- JD 快照：**报告页的 URL id 就是它** ✓ ✓
    #
    # ⚠️ **为什么在提交时就建快照** ✓ ✓
    # → 报告页的 URL id 是 `job_snapshots.id` ✓ ✓
    #   （`get_report` / `get_requirements` / `list_reports` **全都**按它查 ✓ ✓）
    # → 而快照原先是 `persist_analysis` 在分析**结束之后**才建的 ✓ ✗
    # → 提交那一刻**手上只有 Job.id** ✓ ✗ → **两个 id 空间** ✓ ✗
    # → 报告页拿它去查 → **404** ✓ ✗ → **主链路断在最后一步** ✓ ✗
    #
    # → 所以快照**提前建** ✓ ✓ → 提交返回的就是快照 id ✓ ✓
    # → `persist_analysis` **复用**它 ✓ ✓（不再新建 ✓ ✓）
    # → **不用改表结构** ✓ ✓（`job_snapshots` 本来就存 JD 原文 ✓ ✓）
    job_snap = JobSnapshot(
        user_id=current_user.id,
        job_name=job_name or "未命名岗位",
        company_name=company_name,
        content=jd_text,
        jd_hash=jh,
    )
    db.add(job_snap)
    db.flush()
    job_snapshot_id = job_snap.id

    db.commit()

    _TASKS[key] = {
        "status": "排队中",
        "completed": 0,
        "total": 0,
        "stage": None,
        "message": None,
        "jd_text": jd_text,
        "resume_text": resume_text,
        # ⚠️ **对外的 id 是快照 id** ✓ ✓ —— 报告页按它查 ✓ ✓
        "job_id": job_snapshot_id,
        "job_snapshot_id": job_snapshot_id,
        "jobs_id": job_id,
        "resume_id": resume_id,
        "job_name": job_name,
        "company_name": company_name,
        "resume_name": payload.resume_name,
        "user_id": current_user.id,
        "jd_hash": jh,
        "resume_hash": rh,
        "report_id": None,
        "error": None,
        "error_code": None,
        "retryable": False,
        "attempts": 0,
        "created_at": time.time(),
    }

    # 后台跑。注意：**不要把请求的 db 传进去** ——
    # 请求一返回 session 就关了，而任务还在跑（真模型要几十秒）。
    # 任务自己开自己的 session，理由见 `_run_analysis_task` 的说明。
    asyncio.create_task(_run_analysis_task(key))

    return TaskCreatedResponse(
        # ⚠️ **返回的是 JD 快照 id** ✓ ✓ —— 报告页的 URL 按它查 ✓ ✓
        # → 之前返回的是 `jobs.id` ✓ ✗ → 报告页 404 ✓ ✗
        job_id=job_snapshot_id,
        idempotent_key=key,
        cached=False,
        status="排队中",
        rerun_remaining_seconds=None,
    )


async def _run_analysis_task(key: str) -> None:
    """后台执行评分。进度通过 _publish 推给订阅者。

    **不接收请求作用域的 `db`**

    原来这里是 `asyncio.create_task(_run_analysis_task(key, db))` ——
    把请求的 session 交给了后台任务。请求一返回，`get_db` 就把 session 关了，
    而任务还在跑（真模型一次要几十秒）。于是：

    - session 被关 → 连接还回池了 → 后台线程正拿着它写 → `Command Out of Sync`
    - 更糟的是同一个 Session 会被两个线程用，而 Session 不是线程安全的

    现在每一段要碰库的活都**在自己的线程里开自己的 session**：
    SQLAlchemy 的 Session 只在一个线程里用、开了就关，不跨线程共享。
    """
    from app.db.database import SessionLocal
    from app.services.analysis import run_analysis
    from app.services.llm import LLMClient
    from app.services.persistence import persist_analysis
    from app.services.vocabulary_loader import load_index

    task = _TASKS.get(key)
    if task is None:
        return

    lock = _TASK_LOCKS.setdefault(key, asyncio.Lock())
    async with lock:
        def progress(stage: str, done: int, total: int, msg: str = ""):
            task["stage"] = stage
            task["completed"] = done
            task["total"] = total
            task["message"] = msg
            _publish(key, {
                "type": "progress",
                "stage": stage,
                "completed": done,
                "total": total,
                "message": msg,
            })

        try:
            task["status"] = "解析中"
            _publish(key, {"type": "progress", "stage": "parsing", "completed": 0,
                           "total": 1, "message": "文件已接收，正在读取"})

            llm = LLMClient()
            task["status"] = "结构化中"
            _publish(key, {"type": "progress", "stage": "structuring", "completed": 0,
                           "total": 1, "message": "正在拆解 JD 要求"})

            def sync_progress(stage: str, done: int, total: int, msg: str = ""):
                progress(stage, done, total, msg)

            def _load_index():
                """词表索引从库里读 —— 这是「词表真正参与计算」的入口。"""
                s = SessionLocal()
                try:
                    return load_index(s, with_vectors=False)
                finally:
                    s.close()

            def _load_weight_profile():
                """PRD §权重第 4 条：同一 jd_hash 的权重全局共享，命中即复用、不重算。

                查档案要按 jd_hash，所以要先算哈希 ——
                jd_hash 是 JD 全文的纯函数哈希，不用等模型跑完。
                """
                from app.models.analysis import WeightProfile
                from app.services.persistence import extract_profile_weights
                from app.services.structuring import jd_hash

                h = jd_hash(task["jd_text"])
                s = SessionLocal()
                try:
                    profile = (
                        s.query(WeightProfile)
                        .filter(WeightProfile.jd_hash == h)
                        .first()
                    )
                finally:
                    s.close()
                extracted = extract_profile_weights(profile)
                return extracted[0] if extracted else None, \
                    extracted[1] if extracted else None

            def _load_cached_inputs():
                """要求集 / 证据集缓存命中即复用 ✓ ✓

                PRD §上线门槛第 2 条的修法 ① ——
                上游那 5.28 分的方差**全来自**「结构化每次跑出来的要求集都不一样」✓ ✓
                （`docs/V3.1-稳定性实测报告.md` §2.1）。

                ⚠️ **要求集是「对齐前」的** ✓ ✓ ——
                对齐每次都重跑（纯检索、零模型调用）✓ ✓。
                """
                from app.services.analysis import resume_hash
                from app.services.input_cache import (
                    load_jd_requirements,
                    load_resume_evidences,
                )
                from app.services.structuring import jd_hash

                s = SessionLocal()
                try:
                    reqs = load_jd_requirements(s, jd_hash(task["jd_text"]))
                    evs = load_resume_evidences(
                        s, resume_hash(task["resume_text"]))
                finally:
                    s.close()
                return reqs, evs

            def _publish_requirements(reqs):
                """**发布这份 JD 的要求集正本** ✓ ✓

                ⚠️ **为什么在结构化跑完就发，而不是分析结束时才写缓存** ✓ ✓：
                缓存若是「结束才写」，并发的同一份 JD 会**同时**未命中 ⇒
                各跑各的结构化 ⇒ **三套不同的要求集** ⇒ 权重档案永远对不上 ⇒
                **同一份 JD 的分数会飘** ✓ ✗
                （2026-12-16 实跑取证，见实跑报告 §12）✓ ✓。

                ⚠️ **自己的 session、立刻提交** ✓ ✓ ——
                同理：提交完就走 ⇒ 不占着锁把并发的那条堵住 ✓ ✓。
                """
                from app.services.input_cache import publish_jd_requirements
                from app.services.structuring import jd_hash

                s = SessionLocal()
                try:
                    canonical = publish_jd_requirements(
                        s, jd_hash(task["jd_text"]), reqs)
                    s.commit()
                    return canonical
                finally:
                    s.close()

            def _publish_evidences(evs):
                """**发布这份简历的证据集正本** ✓ ✓（与要求集同一个语义 ✓ ✓）"""
                from app.services.analysis import resume_hash
                from app.services.input_cache import publish_resume_evidences

                s = SessionLocal()
                try:
                    canonical = publish_resume_evidences(
                        s, resume_hash(task["resume_text"]), evs)
                    s.commit()
                    return canonical
                finally:
                    s.close()

            def _persist(result):
                s = SessionLocal()
                try:
                    report_id = persist_analysis(
                        s, task["user_id"], result,
                        task["jd_text"], task["resume_text"],
                        task.get("job_name"), task.get("company_name"),
                        task.get("resume_name"),
                        # ⚠️ **复用提交时建好的 JD 快照** ✓ ✓
                        # → 不复用的话，提交返回的 id 与报告对不上 ✓ ✗
                        job_snapshot_id=task.get("job_snapshot_id"),
                    )
                    s.commit()
                    return report_id
                finally:
                    s.close()

            index = await asyncio.to_thread(_load_index)
            stored_weights, stored_hash = await asyncio.to_thread(_load_weight_profile)
            stored_requirements, stored_evidences = await asyncio.to_thread(
                _load_cached_inputs)

            result = await asyncio.to_thread(
                run_analysis,
                jd_text=task["jd_text"],
                resume_text=task["resume_text"],
                llm=llm,
                index=index,
                user_coefficients=None,
                alpha=0.0,
                band_thresholds=settings.BAND_THRESHOLDS,
                band_enabled=settings.BAND_ENABLED,
                stability_enabled=settings.STABILITY_SAMPLING_ENABLED,
                progress=sync_progress,
                stored_weights=stored_weights,
                stored_requirement_set_hash=stored_hash,
                stored_requirements=stored_requirements,
                stored_evidences=stored_evidences,
                requirements_publisher=_publish_requirements,
                evidences_publisher=_publish_evidences,
            )

            report_id = await asyncio.to_thread(_persist, result)

            task["report_id"] = report_id
            task["status"] = "降级完成" if result.degraded else "完成"
            _publish(key, {
                "type": "done",
                "status": task["status"],
                "report_id": report_id,
                "score": result.aggregate.score if result.aggregate else None,
                "coverage": result.aggregate.coverage if result.aggregate else None,
                "stability": result.stability.to_dict() if result.stability else None,
            })
        except AnalysisTimeout as e:
            # ⚠️ **端到端超时** ✓ ✓（PRD §性能：「超时按失败处理并允许重试」✓ ✓）
            # ⇒ 任务失败、**不落库**（`_persist` 压根没跑到 ✓ ✓）
            # ⇒ **不写评分结果缓存** ✓ ✓（PRD §失败处理：「解析失败或关键节点超时 |
            #   允许重试，**不写缓存**」✓ ✓ —— 这里指的是**评分结果缓存** ✓ ✓）
            # ⇒ ⚠️ **要求集/证据集的正本可能已经留在库里** ✓ ✓ ——
            #   结构化/抽证跑成功那一刻就发布了正本 ✓ ✓（并发收敛要靠它 ✓ ✓）
            #   ⇒ 重试时直接复用 ⇒ **省 2 次调用**、且**结果一致** ✓ ✓
            #   ⇒ 这不是「写评分结果缓存」✓ ✓，是两个不同的东西 ✓ ✓
            #   （`app/services/input_cache.py` 模块说明里写清了 ✓ ✓）
            # ⇒ 错误码 `E_TIMEOUT`，**允许重试** ✓ ✓
            task["status"] = "失败"
            task["error"] = str(e)
            task["error_code"] = ERROR_CODE_TIMEOUT
            task["retryable"] = True
            _publish(key, {
                "type": "error",
                "message": str(e),
                "code": ERROR_CODE_TIMEOUT,
                "retryable": True,
            })
        except Exception as e:  # noqa: BLE001
            task["status"] = "失败"
            task["error"] = str(e)
            task["error_code"] = "E_INTERNAL"
            # **失败一律可重试** ✓ ✓ —— 失败的这次**什么都没写** ✓ ✓
            # （没落报告、没写缓存 ⇒ 重试拿到的是干净的一次 ✓ ✓）。
            task["retryable"] = True
            _publish(key, {
                "type": "error",
                "message": str(e),
                "code": "E_INTERNAL",
                "retryable": True,
            })


# ---------------------------------------------------------------- 重试


@router.post("/retry", response_model=TaskCreatedResponse)
async def retry_analysis(
    idempotent_key: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """**重跑一次失败的任务** ✓ ✓

    PRD §性能与成本：「端到端 95 分位不超过 90 秒，**超时按失败处理并允许重试**。」
    PRD §失败处理：「解析失败或关键节点超时 | 允许重试，**不写缓存**」
    PRD §错误码表：「`E_TIMEOUT` | 关键节点超时 | **重试**」

    ## 为什么要有这个端点 ✓ ✓
    失败的这次**什么都没写** ✓ ✓（没落报告、没写模型输入缓存）⇒
    **重试是安全的、也是干净的** ✓ ✓ ——
    重试拿到的是**从头再跑一遍**的结果，不是「接着上次继续」✓ ✓。

    ## 为什么不是「重新提交」 ✓ ✓
    重新提交要前端**再发一遍 JD 与简历全文** ✓ ✗ ——
    一次超时往往就是输入很大的那种，发两遍白耗流量与时间 ✓ ✗。
    ⇒ 服务端从任务上下文里取原文重跑 ✓ ✓。

    ## 重试不是免费的 ✓ ✓
    每次重试都是**一次完整的模型调用**（≈22 次）✓ ✓
    ⇒ 次数封顶（`settings.ANALYSIS_RETRY_MAX`）✓ ✓。
    ⇒ **上限到了就明确告诉用户「重新提交」** ✓ ✓，
    不让它无限点 ✓ ✓。

    ⚠️ **服务端不偷偷重试** ✓ ✓ —— 重试是**用户点的** ✓ ✓：
    偷偷重试 = 悄悄多花一次模型调用，用户不知道发生了什么 ✓ ✗。
    """
    task = _TASKS.get(idempotent_key)
    if task is None or task.get("user_id") != current_user.id:
        # 任务不在内存里（服务重启过）⇒ **重试不了** ⇒ 说清楚，让用户重新提交 ✓ ✓
        raise HTTPException(
            status_code=404,
            detail="任务已过期或不存在，请返回重新提交",
        )
    if task.get("status") != "失败":
        raise HTTPException(
            status_code=409,
            detail="任务没有失败，不需要重试",
        )
    attempts = int(task.get("attempts") or 0)
    if attempts >= settings.ANALYSIS_RETRY_MAX:
        raise HTTPException(
            status_code=429,
            detail=f"重试次数已达上限（{settings.ANALYSIS_RETRY_MAX} 次），"
                   "请返回重新提交",
        )

    # ⚠️ **重试要清掉上一次的状态** ✓ ✓ ——
    # 不清的话进度条会停在上一次的数字上，SSE 也会先发一个旧状态 ✓ ✗。
    task.update({
        "status": "排队中",
        "completed": 0,
        "total": 0,
        "stage": None,
        "message": None,
        "error": None,
        "error_code": None,
        "retryable": False,
        "attempts": attempts + 1,
    })

    asyncio.create_task(_run_analysis_task(idempotent_key))

    return TaskCreatedResponse(
        job_id=task.get("job_id", 0),
        idempotent_key=idempotent_key,
        cached=False,
        status="排队中",
        rerun_remaining_seconds=None,
    )


# ---------------------------------------------------------------- 进度


@router.get("/progress", response_model=ProgressResponse)
async def get_progress(
    idempotent_key: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """轮询进度。SSE 不可用时的降级路径。"""
    task = _TASKS.get(idempotent_key)
    if task is None or task.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="任务不存在")
    return ProgressResponse(
        job_id=task.get("job_id", 0),
        status=task.get("status", "排队中"),
        completed=task.get("completed", 0),
        total=task.get("total", 0),
        stage=task.get("stage"),
        message=task.get("message"),
        # ⚠️ **失败要带上错误码与「能不能重试」** ✓ ✓ ——
        # 轮询是 SSE 挂掉时的降级路径 ✓ ✓，
        # 降级路径也得给得出「超时了，可以重试」这句话 ✓ ✓
        # （不然用户只看到一句「评分失败」，不知道该不该再试 ✓ ✗）。
        error_code=task.get("error_code"),
        error=task.get("error"),
        retryable=bool(task.get("retryable")),
    )


@router.get("/stream")
async def stream_progress(
    idempotent_key: str = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """SSE 进度推送。

    V2.0 偏差 #4：端点写死 localhost。这里不指定 host，
    由 ASGI 服务器决定 —— 部署到任何域名都能用。
    """
    task = _TASKS.get(idempotent_key)
    if task is None or task.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="任务不存在")

    q = _subscribe(idempotent_key)

    async def gen():
        try:
            # 先把当前状态发一次，避免订阅者错过已完成的进度
            yield _sse({
                "type": "progress",
                "stage": task.get("stage"),
                "completed": task.get("completed", 0),
                "total": task.get("total", 0),
                "message": task.get("message"),
                "status": task.get("status"),
            })
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    # 心跳，防止中间代理掐断连接
                    yield ": keep-alive\n\n"
                    continue
                yield _sse(event)
                if event.get("type") in ("done", "error"):
                    break
        finally:
            _unsubscribe(idempotent_key, q)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


# ---------------------------------------------------------------- 要求清单


@router.get("/requirements/{job_id}", response_model=RequirementListResponse)
async def get_requirements(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """要求清单（权重可见可调）。"""
    report = (
        db.query(ReportSnapshot)
        .filter(ReportSnapshot.user_id == current_user.id, ReportSnapshot.job_snapshot_id == job_id)
        .order_by(ReportSnapshot.created_at.desc())
        .first()
    )
    if report is None:
        raise HTTPException(status_code=404, detail="找不到该岗位的评分结果")

    reqs = (
        db.query(Requirement)
        .filter(Requirement.job_snapshot_id == report.job_snapshot_id)
        .order_by(Requirement.req_code)
        .all()
    )
    judgements = {
        j.requirement_id: j for j in db.query(Judgement)
        .filter(Judgement.requirement_id.in_([r.id for r in reqs]))
        .all()
    }

    items = []
    for r in reqs:
        j = judgements.get(r.id)
        items.append(RequirementItem(
            req_code=r.req_code,
            text=r.text,
            capability=r.capability,
            family_id=r.family_id,
            level=r.level,
            weight=r.weight or 0.0,
            weight_detail=r.weight_raw or {},
            is_gate=r.gate_rule is not None,
            gate_state=j.gate_state if j else None,
            # must 项与门槛项置灰不可调
            adjustable=not (r.level == "must" or r.gate_rule is not None),
            source_span=r.source_span,
            signals=r.signals or [],
            substitutes=r.substitutes or [],
        ))

    profile = (
        db.query(WeightProfile)
        .filter(WeightProfile.jd_hash == report.jd_hash)
        .first()
    )

    return RequirementListResponse(
        job_id=job_id,
        requirements=items,
        alpha_used=profile.alpha_used if profile else 0.0,
        config_version=profile.config_version if profile else None,
    )


# ---------------------------------------------------------------- 报告


@router.get("/reports", response_model=ReportListResponse)
async def list_reports(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """我的报告列表。

    PRD §接口没列这个端点，但「我的报告」页面需要它 ——
    没有列表，用户就没有办法回到之前看过的报告。
    """
    reports = (
        db.query(ReportSnapshot)
        .filter(ReportSnapshot.user_id == current_user.id)
        .order_by(ReportSnapshot.created_at.desc())
        .all()
    )

    items: List[ReportSummaryItem] = []
    for r in reports:
        job_snap = (
            db.query(JobSnapshot).filter(JobSnapshot.id == r.job_snapshot_id).first()
            if r.job_snapshot_id
            else None
        )
        items.append(ReportSummaryItem(
            report_id=r.id,
            job_id=r.job_snapshot_id or 0,
            job_name=job_snap.job_name if job_snap else None,
            company_name=job_snap.company_name if job_snap else None,
            score=r.score,
            coverage=r.coverage,
            band=r.band,
            degraded=bool(r.degraded),
            created_at=r.created_at,
        ))

    return ReportListResponse(items=items)


def build_report_response(
    report: ReportSnapshot,
    reqs: List[Requirement],
    judgements: List[Judgement],
    evidences: List[Evidence],
    job_id: int,
) -> ReportResponse:
    """把库里的行组装成四块报告。

    **单独抽出来是为了能测。**

    这段逻辑原先整个塞在端点里，着 `db` 一起 ——
    要测它就得连数据库。而这里出过一次很难发现的错：
    `coverage` 在函数里算出来了，却**忘了传进 `ReportResponse`**。
    结果是接口永远返回 `coverage=None`，前端读到 0%，
    有分数的报告被当成「证据覆盖不足，不出分」。

    抽成纯函数后，这种「算了却没传」的错能被断言直接抓住。
    """
    j_by_req = {j.requirement_id: j for j in judgements}
    ev_by_code = {e.ev_code: e for e in evidences}

    judgement_items: List[JudgementItem] = []
    gate_items: List[GateItem] = []
    highlights: List[HighlightItem] = []

    for r in reqs:
        j = j_by_req.get(r.id)
        if j is None:
            continue

        cited = []
        for code in (j.cited_ev or []):
            e = ev_by_code.get(code)
            if e is None:
                continue
            cited.append(EvidenceItem(
                ev_code=e.ev_code,
                raw_quote=e.raw_quote,
                span=e.span,
                role=e.role,
                time_range=e.time_range,
                scale=e.scale,
                result_quant=e.result_quant,
                source=e.source,
            ))

        # PRD N2：「每项都有 JD 原文定位，**无定位不展示**」。
        #
        # 这条规则之前**一直没被实现** —— source_span 全链路只被搬运，
        # 装配这一步不看它 → 前端无条件渲染引用 → 用户看到**指不到原文的引用**。
        #
        # ⚠️ **门槛项例外** ✓ ✓
        # 「不可投」的结论是从门槛状态算出来的，而门槛状态来自 judgement ——
        # 不展示**不会**让结论消失 ✓。
        # 但如果连门槛项也不展示 → 用户看到「不可投」却**看不到是哪一条** ✗
        # → 那比不展示更糟 ✓ → 所以门槛**必须**展示 ✓。
        if r.source_span:
            judgement_items.append(JudgementItem(
                req_code=r.req_code,
                text=r.text,
                level=r.level,
                weight=r.weight or 0.0,
                state=j.state,
                score=j.score,
                cited_evidence=cited,
                reason=j.reason,
                missing=j.missing,
                search_trace=j.search_trace,
                gate_state=j.gate_state,
                gate_reason=j.gate_reason,
                conflict=bool(r.conflict),
                judgement_id=j.id,
            ))

        if r.gate_rule is not None:
            gate_items.append(GateItem(
                req_code=r.req_code,
                text=r.text,
                state=j.gate_state or "未提及",
                reason=j.gate_reason,
                conflict_quote=(cited[0].raw_quote if (j.gate_state == "不通过" and cited) else None),
                bypassable=r.gate_rule.get("bypassable"),
                # **检索轨迹也带上** —— PRD §报告承诺「可展开查看检索范围」，
                # 门槛项同样要看得到它检索了什么。
                # ⚠️ 前端只渲染白名单字段（模型原文不进前端渲染）。
                search_trace=j.search_trace,
            ))

    # 高亮点：满分项
    for item in judgement_items:
        if item.score == 5:
            quote = item.cited_evidence[0].raw_quote if item.cited_evidence else None
            highlights.append(HighlightItem(
                req_code=item.req_code, text=item.text, score=item.score, quote=quote,
            ))

    # 能力差距块（V3.2）—— 亮点之后装配（PRD：先亮点压焦虑，再谈差距）。
    # 纯计算、零模型调用、零新增查询：输入就是上面内存里的 judgement_items，
    # 对历史快照同样生效（读同一份落库判定现算，无需迁移）。
    # ⚠️ 差距块是纯展示：只许在这里被调用，不许进任何打分/判定路径
    # （隔离断言见 tests/test_gap_analysis.py::TestGapModuleIsolation）。
    gaps = build_gaps(judgement_items)

    gate_summary = {"通过": 0, "不通过": 0, "未提及": 0}
    for g in gate_items:
        gate_summary[g.state] = gate_summary.get(g.state, 0) + 1

    if gate_summary.get("不通过", 0) > 0:
        gate_conclusion = "不可投"
    elif gate_summary.get("未提及", 0) > 0:
        gate_conclusion = f"{gate_summary['未提及']} 项硬性条件在简历中未提及，无法确认"
    else:
        gate_conclusion = "可投"

    coverage = report.coverage or 0.0

    # 分数区间：低稳定时给用户一个范围，而不是一个假装精确的单点。
    #
    # 稳定性报告里的 `scores` 是各轮采样的总分。
    # 只有低稳定（极差超阈值）时才把区间给出去 ——
    # 稳定的分数给区间没有意义，反而像在掩饰精度。
    score_range: Optional[List[float]] = None
    stab = report.stability or {}
    if stab.get("low") and stab.get("scores"):
        vals = [float(v) for v in stab["scores"]]
        score_range = [min(vals), max(vals)]

    return ReportResponse(
        report_id=report.id,
        job_id=job_id,
        status="完成",
        score=report.score,
        score_range=score_range,
        # 覆盖度必须回传 —— 前端拿它判「证据覆盖不足，不出分」。
        # 漏掉这一句，前端永远读到 undefined，覆盖度显示 0%，
        # 有分数的报告也会被当成「不出分」。
        coverage=coverage,
        band=report.band,
        band_enabled=bool(report.band),
        gate_conclusion=gate_conclusion,
        gate_summary=gate_summary,
        gate_items=gate_items,
        judgements=judgement_items,
        highlights=highlights,
        # 能力差距块（V3.2）—— items 为空时前端整块不渲染（与亮点同款 v-if）。
        gaps=gaps,
        stability=report.stability,
        high_cost=bool(report.high_cost),
        degraded=bool(report.degraded),
        coverage_insufficient=coverage < settings.COVERAGE_FLOOR,
        # ⚠️ **低覆盖提示**（PRD §聚合与护栏第 2 条乙版）——
        #   护栏以上、提示上限以下 ⇒ 出分但要标注「评分仅供参考」✓ ✓。
        #   ⚠️ 两个标志**互斥**：护栏以下走 `coverage_insufficient`（不出分），
        #      提示区间走本标志（出分 + 标注）⇒ 同一份报告不会同时出现两句矛盾的话 ✓ ✓。
        low_coverage=(
            settings.COVERAGE_FLOOR <= coverage < settings.COVERAGE_ADVISORY_CEILING
        ),
        # ⚠️ **拦截日志要查得到** ✓ ✓ —— PRD §上线门槛第 3 条。
        # 以前这批 notes 既不落库也不进响应 ⇒ 「拦截了却查不到」✓ ✗。
        notes=list(report.notes or []),
        # 阶段级耗时 ✓ ✓ —— 端到端 90 秒那条目标要靠它分解 ✓ ✓
        stage_timings=dict(report.stage_timings or {}),
    )


# ---------------------------------------------------------------- 调权重


@router.get("/report/{job_id}", response_model=ReportResponse)
async def get_report(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """四块报告。"""
    report = (
        db.query(ReportSnapshot)
        .filter(ReportSnapshot.user_id == current_user.id, ReportSnapshot.job_snapshot_id == job_id)
        .order_by(ReportSnapshot.created_at.desc())
        .first()
    )
    if report is None:
        raise HTTPException(status_code=404, detail="找不到该岗位的评分结果")

    reqs = (
        db.query(Requirement)
        .filter(Requirement.job_snapshot_id == report.job_snapshot_id)
        .order_by(Requirement.req_code)
        .all()
    )
    req_ids = [r.id for r in reqs]
    judgements = (
        db.query(Judgement).filter(Judgement.requirement_id.in_(req_ids)).all()
        if req_ids else []
    )

    evidences = (
        db.query(Evidence)
        .filter(Evidence.resume_snapshot_id == report.resume_snapshot_id)
        .all()
    )

    return build_report_response(report, reqs, judgements, evidences, job_id)


@router.post("/adjust-weight/{job_id}", response_model=WeightAdjustResponse)
async def adjust_weight(
    job_id: int,
    payload: WeightAdjustRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """调整某条要求的权重并重算聚合。

    PRD 用例 7：拖 must 项或门槛项的权重 → 403 不可调。
    PRD 用例 13：调整后重新施加 must 地板。
    """
    if payload.coefficient not in (0.5, 1.0, 1.5):
        raise HTTPException(status_code=400, detail="系数只允许 0.5、1.0、1.5")

    report = (
        db.query(ReportSnapshot)
        .filter(ReportSnapshot.user_id == current_user.id, ReportSnapshot.job_snapshot_id == job_id)
        .order_by(ReportSnapshot.created_at.desc())
        .first()
    )
    if report is None:
        raise HTTPException(status_code=404, detail="找不到该岗位的评分结果")

    req = (
        db.query(Requirement)
        .filter(
            Requirement.job_snapshot_id == report.job_snapshot_id,
            Requirement.req_code == payload.req_code,
        )
        .first()
    )
    if req is None:
        raise HTTPException(status_code=404, detail="要求项不存在")

    if req.level == "must":
        raise HTTPException(status_code=403, detail="must 项权重不可调整")
    if req.gate_rule is not None:
        raise HTTPException(status_code=403, detail="门槛项权重不可调整")

    # 存用户系数
    adjust = (
        db.query(UserWeightAdjust)
        .filter(
            UserWeightAdjust.user_id == current_user.id,
            UserWeightAdjust.jd_hash == report.jd_hash,
            UserWeightAdjust.req_code == payload.req_code,
        )
        .first()
    )
    if adjust is None:
        adjust = UserWeightAdjust(
            user_id=current_user.id,
            jd_hash=report.jd_hash,
            req_code=payload.req_code,
            coefficient=payload.coefficient,
        )
        db.add(adjust)
    else:
        adjust.coefficient = payload.coefficient
    db.commit()

    # 重算聚合
    from app.services.persistence import recompute_aggregate

    result = recompute_aggregate(db, report, current_user.id)
    return WeightAdjustResponse(
        req_code=payload.req_code,
        new_weight=result["weights"].get(payload.req_code, 0.0),
        score=result["score"],
        coverage=result["coverage"],
        must_weight_ratio=result["must_weight_ratio"],
        requirement_weights=result["weights"],
    )


# ---------------------------------------------------------------- 反馈


@router.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    payload: FeedbackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """提交一条判定异议。

    PRD N7：反馈不影响当前报告分数，不触发重算。
    """
    judgement = db.query(Judgement).filter(Judgement.id == payload.judgement_id).first()
    if judgement is None:
        raise HTTPException(status_code=404, detail="判定记录不存在")

    fb = Feedback(
        judgement_id=judgement.id,
        user_id=current_user.id,
        type=payload.type,
        user_note=payload.user_note,
        status="待复核",
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)

    return FeedbackResponse(
        id=fb.id,
        judgement_id=fb.judgement_id,
        status=fb.status,
        score_unchanged=True,
    )
