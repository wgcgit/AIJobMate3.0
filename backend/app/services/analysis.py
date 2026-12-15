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
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence

from app.core.config import settings
from app.services.alignment import align_requirements
from app.services.deadline import Deadline
from app.services.degradation import plan_degradation
from app.services.evidence import EvidenceBlock, extract_evidence
from app.services.judging import (
    JudgementOutcome,
    build_candidates,
    degrade_to_unproven,
    judge_requirement,
)
from app.services.llm import LLMClient, CallMeter
from app.services.model_judging import (
    judge_many_with_model,
    judge_requirement_with_model,
)
from app.services.scoring import (
    STATE_SCORE_RANGE,
    JudgementResult,
    aggregate,
    apply_must_floor,
    apply_user_coefficients,
    assign_band,
    must_ratio,
    normalize,
    validate_state_score,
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

    **读 `scoring.STATE_SCORE_RANGE`，不要自己再写一遍映射**（终审 I-4）。

    以前这里手写着 `score >= 3 → 满足`，
    与 `anchors.apply_anchor_table`、`scoring.STATE_SCORE_RANGE`
    是**三处手写重复** —— 改其中一处，另外两处不会有人拦。
    现在只有一份映射（`scoring` 那份），这里是读它。

    `score=0` 是采样轮「未证明」的哨兵值（采样用 0，落库用 None），
    它不属于任何合法分数区间，按未证明处理。
    """
    if not score:
        return "简历未证明"
    for state, allowed in STATE_SCORE_RANGE.items():
        if score in allowed:
            return state
    raise ValueError(f"分数 {score} 不在任何状态的合法区间里：{STATE_SCORE_RANGE}")


def _enforce_state_score(
    judgements: Sequence[JudgementOutcome], result: "AnalysisResult",
) -> None:
    """state ↔ score 一一对应 —— 不匹配的降级为「简历未证明」并记一条 note。

    PRD §三态判定：「state 与 score 一一对应，落库校验器强制检查」。

    **为什么不抛异常**：抛异常会让整份分析失败，用户什么都看不到；
    降级丢掉分数但保住报告（终审 I-4 的取舍）。

    **为什么在聚合之前也做一遍**：落库校验器（`persistence`）是最后一道，
    但**聚合用的就是这些 state/score** —— 不匹配的话，
    分数与分档是按一份自相矛盾的数据算出来的。
    """
    for j in judgements:
        try:
            validate_state_score(j.state, j.score)
        except ValueError:
            if len(result.notes) < 20:
                result.notes.append(
                    f"{j.req_code}：状态与分数不匹配"
                    f"（{j.state}/{j.score}），已降级为「简历未证明」"
                )
            # **文案跟着一起降**（终审复审 N-1）——
            # 只改状态不改文案，报告页会出现
            # 「简历未证明」配「有明确证据支持：主导，命中 4 项信号」，
            # 同一页三处自相矛盾。降级文案只有一份（`judging.degrade_to_unproven`）。
            j.state, j.score, j.reason, j.missing = degrade_to_unproven(
                j.state, j.score, j.reason, j.missing)


def _merge_search_trace(
    main_trace: Optional[Dict], chosen_trace: Optional[Dict],
) -> Optional[Dict]:
    """采样轮的检索轨迹 + 主判定路径的降级标记。

    **降级标记不许丢** —— 那是编排层写在主判定结果上的
    （「这条是降级判的」「采样轮退回过规则匹配」），
    采样轮的轨迹里没有。丢了，报告里就看不出这条被降级过。
    """
    merged = dict(chosen_trace or {})
    for key in ("judge_path", "fallback_error", "sampling_fallback_error"):
        value = (main_trace or {}).get(key)
        if value is not None:
            merged[key] = value
    return merged


def _adopt_sampled_outcome(
    j: JudgementOutcome, chosen: JudgementOutcome,
) -> None:
    """把采样轮那一轮的完整判定结果**整套**搬过来（终审 I-3）。

    **整套替换，不只是换分数。**

    只换分数会留下三处自相矛盾（终审实测）：
    状态「部分满足 1 分」配满足档的文案、
    状态「部分满足 1 分」配未证明档的文案、
    前端「命中口径：…」显示的还是上一轮数出来的命中数。

    分数、状态、理由、缺失点、命中数、引用、门槛三态、检索轨迹 —— 一起换。
    """
    j.state = chosen.state
    j.score = chosen.score
    j.reason = chosen.reason
    j.missing = chosen.missing
    j.hit_signal_count = chosen.hit_signal_count
    j.cited_ev = list(chosen.cited_ev)
    j.gate_state = chosen.gate_state
    j.gate_reason = chosen.gate_reason
    j.search_trace = _merge_search_trace(j.search_trace, chosen.search_trace)


def _mark_sampling_fallback(judgements: Sequence[JudgementOutcome], req_code: str) -> None:
    """给「采样轮退回规则匹配」的那条判定打上标记。

    **与主判定兜底分成两个键** —— 这是同一件事的两面：

    - `fallback_error`：主判定失败，**整条**退回规则匹配；
    - `sampling_fallback_error`：采样轮有结论退回规则匹配，
      这条的分数**可能**来自规则匹配那一轮。

    混成一个键就分不清是哪一种降级，报告里也就说不清哪条被降级了。
    """
    for j in judgements:
        if j.req_code != req_code:
            continue
        j.search_trace = {
            **(j.search_trace or {}),
            "sampling_fallback_error": "采样轮有结论退回规则匹配",
        }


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
    # ⚠️ **要求集快照（「对齐前」）** ✓ ✓ ——
    # 缓存要求集**必须**用对齐前的那一份 ✓ ✓：
    # 对齐会改写 `capability` 与 `signals`，
    # 而对齐的检索查询串是 `retrieval_query(r.capability, r.text)`
    # ⇒ 缓存对齐后的结果 ⇒ 再对齐时挂靠到**另一个标签** ⇒ 分数变了 ✓ ✗。
    # （见 `app/services/input_cache.py` 的模块说明 ✓ ✓）
    structured_requirements: List[Dict[str, Any]] = field(default_factory=list)
    # **这两份能不能进缓存** ✓ ✓ ——
    # 结构化/抽证**降级**兜底出来的结果**不进缓存** ✓ ✓：
    # 兜底是模型调用失败时的临时结果，缓存它 ⇒ 以后永远不再重试模型 ✓ ✗。
    structure_cacheable: bool = False
    evidence_cacheable: bool = False
    # ⚠️ **阶段级耗时** ✓ ✓ —— PRD §性能与成本要求「逐阶段上报真实完成进度」，
    # 而端到端 95 分位 ≤90 秒这条目标**没有分解就优化不了** ✓ ✗
    # （以前只有总耗时 ⇒ 不知道时间花在哪 ⇒ 只能猜）✓ ✓
    stage_timings: Dict[str, float] = field(default_factory=dict)


@contextmanager
def _stage_timer(timings: Dict[str, float], name: str) -> Iterator[None]:
    """**记一段耗时** ✓ ✓ —— 阶段名 → 秒 ✓ ✓

    ⚠️ **用 `finally`** ✓ ✓ —— 抛异常也要记 ✓ ✓
    → 否则「某阶段崩了」这件事**恰好没有耗时** ✓ ✗ → 正好是最该看的时候看不见 ✓ ✗。

    ⚠️ **记的是墙钟时间** ✓ ✓ —— 判定那一段是并行的 ✓ ✓，
    记 CPU 时间会把并行白算成串行 ✓ ✗ ⇒ 优化会被引到错的地方 ✓ ✗。
    """
    t0 = time.perf_counter()
    try:
        yield
    finally:
        timings[name] = round(time.perf_counter() - t0, 3)


def resume_hash(text: str) -> str:
    """简历哈希，与 jd_hash 同规则"""
    norm = "".join((text or "").split())
    norm = norm.replace("（", "(").replace("）", ")")
    norm = norm.replace("，", ",").replace("。", ".")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


# **正本发布钩子** ✓ ✓ —— 编排层（API）把「发布正本 + 采用正本」这件事交给本层 ✓ ✓
# 本服务本身**不碰数据库** ✓ ✓（保持纯函数内核 ✓ ✓）。
RequirementsPublisher = Callable[
    [List[StructuredRequirement]], List[StructuredRequirement]
]
EvidencesPublisher = Callable[
    [List[EvidenceBlock]], List[EvidenceBlock]
]


def _same_requirement_set(
    a: Sequence[StructuredRequirement],
    b: Sequence[StructuredRequirement],
) -> bool:
    """两份要求集**是不是同一套** ✓ ✓（只看编号与文案 ✓ ✓）"""
    if len(a) != len(b):
        return False
    return all(
        x.req_code == y.req_code and x.text == y.text
        for x, y in zip(a, b)
    )


def run_analysis(
    jd_text: str,
    resume_text: str,
    llm: LLMClient,
    index: Optional[VocabularyIndex] = None,
    user_coefficients: Optional[Dict[str, float]] = None,
    alpha: float = 0.0,
    band_thresholds: Optional[Dict[str, float]] = None,
    band_enabled: bool = False,
    stability_enabled: bool = False,
    progress: Optional[ProgressFn] = None,
    stored_weights: Optional[Dict[str, float]] = None,
    stored_requirement_set_hash: Optional[str] = None,
    stored_requirements: Optional[List[StructuredRequirement]] = None,
    stored_evidences: Optional[List[EvidenceBlock]] = None,
    requirements_publisher: Optional[RequirementsPublisher] = None,
    evidences_publisher: Optional[EvidencesPublisher] = None,
    deadline: Optional[Deadline] = None,
) -> AnalysisResult:
    """跑完整条评分链路。

    参数：
    - user_coefficients: {req_code: 系数}，用户对权重的调整（只作用于非门槛非 must）
    - alpha: 岗位族先验的混入系数。锚定集未达标时恒为 0（PRD §权重第 1 条）
    - band_enabled: 分档开关。锚定集达标前必须为 False
    - stability_enabled: 是否跑稳定性采样（PRD §稳定性）。
      ⚠️ **默认关掉** ✓ ✓ —— 口径 ③ 之后判定层按候选集落档 ⇒ 分数**逐位可复现** ✓ ✓
      ⇒ 生产路径每次都采样**买不到任何东西**（那 18 次调用占预算 97%）✓ ✗
      ⇒ 主理人 2026-12-02 拍板「生产不采样，采样挪到回归台子当哨兵」✓ ✓
      ⇒ **能力没删** ✓ ✓（台子用 `--with-stability` 打开 ✓ ✓）。
    - stored_weights / stored_requirement_set_hash: 已落库的权重档案。
      PRD §权重第 4 条：「同一 jd_hash 只允许一条记录，重复提交命中即返回既有权重，
      **不重算**」。命中且要求集没变，就直接用档案里的权重 ——
      否则用户甲乙评同一份 JD，权重会随各自那次模型输出的细微差别而不同。
    - stored_requirements / stored_evidences: 已落库的**要求集**与**证据集**
      （`app/services/input_cache.py`）。命中即复用 ⇒ **不重跑那两次模型调用** ✓ ✓
      ⇒ 上游方差归零 ✓ ✓（`docs/V3.1-稳定性实测报告.md` §2.1）。
      ⚠️ **要求集是「对齐前」的** ✓ ✓ —— 对齐每次都重跑（纯检索、零模型调用）✓ ✓。
    - requirements_publisher / evidences_publisher: **正本发布钩子** ✓ ✓ ——
      结构化/抽证**一跑完**就把结果发布成这份 JD / 简历的**正本** ✓ ✓，
      并**采用正本**（返回的可能是别人抢先发布的正本）✓ ✓。
      ⚠️ **为什么要有它** ✓ ✓：并发提交同一份 JD 时，几条分析会**同时**未命中缓存
      （缓存是分析**结束**才写的）✓ ✗ ⇒ 各跑各的结构化 ⇒ **三套不同的要求集** ✓ ✗
      ⇒ 权重档案永远对不上 ⇒ **同一份 JD 的分数会飘** ✓ ✗
      （2026-12-16 实跑取证，见 `docs/V3.2-判定层改造-抽证绑定实跑报告-v0.md` §12）✓ ✓。
      ⚠️ **发布必须在「对齐之前」** ✓ ✓ —— 对齐会改写要求项 ⇒ 发了就废 ✓ ✗。
      不给钩子（单测 / 离线脚本）⇒ 行为不变 ✓ ✓。
    - deadline: 端到端时限 ✓ ✓（PRD §性能：「超时按失败处理并允许重试」✓ ✓）。
      不给就按 `settings.ANALYSIS_END_TO_END_TIMEOUT` 建一个 ✓ ✓。
      **超时抛 `AnalysisTimeout` ⇒ 整次评分失败、不落库** ✓ ✓
      （PRD §失败处理：「解析失败或关键节点超时 | 允许重试，**不写缓存**」✓ ✓ ——
      指的是**评分结果缓存** ✓ ✓；**要求集/证据集的正本**若在结构化/抽证之后已发布，
      会**留在库里** ⇒ 下次重试直接复用 ⇒ **省 2 次调用**、**结果一致** ✓ ✓）
      详见 `app/services/deadline.py` ✓ ✓。
    """
    def report(stage: str, done: int, total: int, msg: str = ""):
        if progress:
            progress(stage, done, total, msg)

    if deadline is None:
        deadline = Deadline.from_settings()

    def guard(stage: str) -> None:
        """**超时就在这儿炸** ✓ ✓ —— 炸在阶段边界上，
        这样「已经超了却还在调模型」不会发生 ✓ ✓
        （每次模型调用自己还有 90 秒的单次超时 ✓ ✓ —— 那是另一道闸 ✓ ✓）。"""
        deadline.check(stage)

    result = AnalysisResult()
    result.alpha_used = alpha

    # ---- 1. 结构化 JD
    guard("structuring")
    report("structuring", 0, 1, "正在拆解 JD 要求")
    with _stage_timer(result.stage_timings, "structuring"):
        if stored_requirements:
            # **命中缓存 ⇒ 不调模型** ✓ ✓
            requirements = list(stored_requirements)
            notes = []
            result.notes.append(
                f"已复用该 JD 的结构化要求集（{len(requirements)} 条），"
                "本次不重跑结构化"
            )
        else:
            try:
                requirements, notes = structure_jd(jd_text, llm)
                # **模型跑出来的才进缓存** ✓ ✓ ——
                # 兜底（规则匹配）出来的结果不进 ✓ ✓
                result.structure_cacheable = True
                # ---- 正本发布 + 采用正本 ✓ ✓
                #
                # ⚠️ **必须在「对齐之前」** ✓ ✓ —— 对齐会改写要求项 ✓ ✗
                # ⇒ 发布的是「对齐前」的那一份 ✓ ✓（与缓存的约定一致）✓ ✓
                #
                # ⚠️ **发布失败不许拖垮整次评分** ✓ ✓ ——
                # 发布只是「登记正本」✓ ✓；发不出去就用自己的这一份跑完 ✓ ✓
                # （只是这次没收敛到正本 ⇒ 下次再收敛 ✓ ✓）。
                if requirements_publisher is not None:
                    try:
                        canonical = requirements_publisher(requirements)
                    except Exception as e:  # noqa: BLE001
                        canonical = None
                        notes.append(f"要求集正本发布失败（{e}），本次用自己的结果")
                    if canonical and not _same_requirement_set(requirements, canonical):
                        notes.append(
                            "本次结构化结果与库中正本不一致，已采用正本"
                            "（同一份 JD 的要求集全局一致）"
                        )
                    if canonical:
                        requirements = list(canonical)
            except Exception as e:  # noqa: BLE001
                # PRD §错误码 E_SCHEMA_INVALID：「无需操作，系统降级」
                # 模型输出不合契约不是用户的错，不该把错误甩回给用户。
                requirements, notes = structure_jd_by_rules(jd_text)
                notes.append(f"结构化失败（{e}），已降级为规则匹配")
                result.degraded = True
    result.requirements = requirements
    result.notes.extend(notes)
    report("structuring", 1, 1, f"已拆出 {len(requirements)} 条要求")

    # ⚠️ **要求集快照必须在「对齐之前」取** ✓ ✓ ——
    # 对齐会改写 `capability` 与 `signals`（`alignment.align_requirements`），
    # 而对齐的检索查询串是 `retrieval_query(r.capability, r.text)`
    # ⇒ 存对齐后的 ⇒ 再对齐时挂靠到另一个标签 ⇒ 分数变了 ✓ ✗。
    result.structured_requirements = [asdict(r) for r in requirements]

    # ---- 2. 计算权重（纯计算，可复现）
    with _stage_timer(result.stage_timings, "weights"):
        weights, details, wnotes = compute_weights(requirements)
    result.notes.extend(wnotes)
    for r, d in zip(requirements, details):
        r.weight_detail = d
        r.weight = d.get("normalized_weight", 0.0)

    # ---- 2.5 能力对齐：挂靠标准标签，回填证据信号
    with _stage_timer(result.stage_timings, "alignment"):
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
    with _stage_timer(result.stage_timings, "conflicts"):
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
    guard("evidence")
    report("evidence", 0, 1, "正在抽取简历证据")
    with _stage_timer(result.stage_timings, "evidence"):
        if stored_evidences:
            # **命中缓存 ⇒ 不调模型** ✓ ✓
            evidences = list(stored_evidences)
            enotes = []
            result.notes.append(
                f"已复用该简历的证据集（{len(evidences)} 条），本次不重跑抽证"
            )
        else:
            try:
                evidences, enotes = extract_evidence(resume_text, llm)
                # **模型跑出来的才进缓存** ✓ ✓ ——
                # 抽取失败兜底出来的空集不进 ✓ ✓
                # （空集缓存下去 ⇒ 以后永远不再抽证 ✓ ✗）
                result.evidence_cacheable = True
                # ---- 正本发布 + 采用正本 ✓ ✓（同要求集那套语义 ✓ ✓）
                if evidences_publisher is not None:
                    try:
                        canonical = evidences_publisher(evidences)
                    except Exception as e:  # noqa: BLE001
                        canonical = None
                        enotes.append(f"证据集正本发布失败（{e}），本次用自己的结果")
                    if canonical:
                        evidences = list(canonical)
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
    #
    # PRD §三态判定：「判定按项独立执行，不合并成一次调用。
    # 先写证据与推理，再落状态与分数。」
    #
    # 模型裁决哪些证据算数，锚定表落状态与分数。
    # 模型挂了的那条退回纯计算 —— 整次评分不能因为一条判定失败就崩。
    total = len(requirements)
    guard("judging")
    report("judging", 0, total, "正在逐项核对")
    judgements: List[JudgementOutcome] = []
    model_failures: List[Dict[str, str]] = []

    if settings.PER_ITEM_MODEL_JUDGING:
        with _stage_timer(result.stage_timings, "judging"):
            judgements, model_failures = judge_many_with_model(
                requirements, evidences, llm,
                required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
                on_progress=lambda done, tot: report(
                    "judging", done, tot, f"正在核对第 {done} 项，共 {tot} 项"),
                deadline=deadline,
            )
    else:
        with _stage_timer(result.stage_timings, "judging"):
            for i, r in enumerate(requirements):
                # **逐项也看时限** ✓ ✓ —— 纯计算路径没有模型调用，
                # 但要求条数多时照样会跑很久 ✓ ✓。
                guard("judging")
                judgements.append(judge_requirement(
                    r, evidences,
                    required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
                ))
                report("judging", i + 1, total, f"正在核对第 {i + 1} 项，共 {total} 项")
    result.judgements = judgements
    guard("judging")

    if model_failures:
        # **notes 要有上限** —— 报告里看不到 notes，但 notes 是排查的第一手材料，
        # 无限追加会把内存吃满。前 5 条，与采样轮的兜底说明同一个口径。
        result.notes.extend(
            f"{f['req_code']}：{f['error']}" for f in model_failures[:5]
        )

        # **兜底的条目要在报告里看得见**（PRD §失败处理表：
        # 「降级完成 | 顶部灰条说明部分结论基于规则匹配 | 标注受影响的条目」）。
        #
        # 用 `search_trace` 落这条标记 —— 它本来就是每条判定都有的 JSON 列，
        # 不必加数据库字段。
        failed_codes = {f["req_code"] for f in model_failures}
        for j in judgements:
            if j.req_code not in failed_codes:
                continue
            j.search_trace = {
                **(j.search_trace or {}),
                "judge_path": "pure_fallback",
                # 用户可读的那句 —— 技术细节（异常类型、消息）留在 notes 里
                "fallback_error": "模型判定失败，本条按规则匹配得出",
            }

        # 超过半数退回才算「这次结果不可信」。
        # 少数几条失败只记 notes —— 用户看到的是那几条的判定仍然给出来了。
        if len(model_failures) * 2 > total:
            result.degraded = True
            result.notes.append(
                f"{len(model_failures)}/{total} 条要求的模型判定失败，"
                f"本次部分结论基于降级判定"
            )

    # ---- 6. 稳定性采样（PRD §稳定性）
    # must 项与权重前三项采样三次取中位数；分数近档位线时加采到五次；
    # 极差超 8 分标低稳定、档位改区间。
    if stability_enabled:
        guard("stability")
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
            a = aggregate(jr, weights, levels, coverage_floor=settings.COVERAGE_FLOOR,
                          scale_recal_variant=settings.SCALE_RECAL_VARIANT)
            return a.score if a.score is not None else 0.0

        sampled_codes = select_sampled_codes(requirements, weights)

        # 采样轮里模型判定失败的兜底说明 ——
        # **采样层没有 notes，只有编排层有**，所以兜底要冒到编排层再记。
        sampling_notes: List[str] = []

        round_judge_fn = None
        if settings.PER_ITEM_MODEL_JUDGING:
            def round_judge_fn(r, evs, order):
                """采样轮：按扰动后的证据顺序重新调模型。

                模型失败就退回纯计算 —— 采样轮失败不能毁掉整次稳定性分析。
                但**不能静默**：异常冒到编排层兜底，并记进 notes。
                """
                cands = build_candidates(r, evs)
                try:
                    return judge_requirement_with_model(
                        r, cands, evs, llm,
                        required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
                        anchor_order=order,
                    )
                except Exception:  # noqa: BLE001
                    # notes 要有上限（跟主判定路径一样，前 5 条）
                    if len(sampling_notes) < 5:
                        sampling_notes.append(
                            f"采样轮第 {r.req_code} 条退回规则匹配"
                        )
                    # **逐条标记**（PRD §失败处理表：「标注受影响的条目」）。
                    # 这条的分数可能来自规则匹配那一轮 → 报告里要看得见。
                    _mark_sampling_fallback(judgements, r.req_code)
                    return judge_requirement(
                        r, evs,
                        required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
                        anchor_order=order,
                    )

        # ---- PRD §性能与成本：降级阶梯（超预算时按序执行）
        # ① 关闭边界加采；② 稳定性采样从 must+前三项缩到 must 项；
        # ③ 仍超限则 degraded=true。
        #
        # **逐项判定不许合并调用来降级**（PRD §性能与成本明写）——
        # 阶梯只许缩采样。
        #
        # **阶梯只在采样轮真的会调模型时才生效** ——
        # 采样回调是 None（模型路径整条关掉）时，采样轮**一次模型调用都没有**，
        # 这时候按 2×K 投影预算、缩采样、标降级全是假的：
        # 可能白白缩了采样，甚至误标 degraded。
        #
        # 采样轮的边界加采开关 —— 与「报告要不要给档位」是**两件事**：
        # 预算紧的时候只该关加采（省调用），不该撤档位（那是用户看的东西）。
        #
        # ⚠️ **阶梯只有一份实现** ✓ ✓ —— 在 `app/services/degradation.py` ✓ ✓
        # （原先是内联在这儿的 if ⇒ 看不见、测不到、① 是死代码 ✓ ✗）。
        sampling_band_enabled = band_enabled
        meter = getattr(llm, "meter", None)
        if meter is not None and round_judge_fn is not None:
            plan = plan_degradation(
                budget=meter.budget,
                used=meter.calls,
                sampled_codes=sampled_codes,
                must_codes=[
                    r.req_code for r in requirements if r.level == "must"
                ],
                band_enabled=sampling_band_enabled,
                has_band_thresholds=bool(band_thresholds),
                enabled=settings.DEGRADATION_LADDER_ENABLED,
            )
            sampling_band_enabled = plan.band_enabled
            sampled_codes = plan.sampled_codes
            # ⚠️ **触发了哪几步要看得见** ✓ ✓ —— 报告里写清楚 ✓ ✓
            result.notes.extend(plan.notes)
            if plan.degraded:
                result.degraded = True

        # 基线分数 = 刚跑完的逐项判定结果。
        # 采样第 1 轮直接复用它 —— 于是额外调用正好 2×K
        # （PRD §成本预算：「三次采样即额外 2 次」）。
        base_scores = {j.req_code: (j.score or 0) for j in judgements}

        # **中位数那一轮的完整判定结果**（终审 I-3）——
        # 采样层把「采用哪一轮」的结果交回来，落档时整套替换。
        median_outcomes: Dict[str, JudgementOutcome] = {}

        with _stage_timer(result.stage_timings, "stability"):
            stab_report, median_scores = run_stability(
                requirements,
                evidences,
                aggregate_fn=aggregate_fn,
                sampled_codes=sampled_codes,
                band_thresholds=band_thresholds,
                band_enabled=sampling_band_enabled,
                required_signals_hit=settings.REQUIRED_SIGNALS_HIT,
                base_scores=base_scores,
                round_judge_fn=round_judge_fn,
                outcome_sink=median_outcomes,
            )        # 采样轮的兜底说明（最多 5 条）也要进 notes
        result.notes.extend(sampling_notes)
        result.stability = stab_report
        result.notes.append(stab_report.note)

        # 用采样后的结果替换判定结果 —— 这才是「实际采用」的那一份。
        # 只替换 PRD 点名的项：must 项与权重前三项。
        #
        # **整套替换，不只是换分数**（终审 I-3）。
        # 采样轮换了分数却留着基线轮的文案，报告里会同时出现
        # 「部分满足 1 分」配满足档文案、「部分满足 1 分」配未证明档文案，
        # 以及与新分数对不上的命中口径 —— 三处自相矛盾。
        for j in judgements:
            if j.req_code not in set(sampled_codes):
                continue
            m = median_scores.get(j.req_code)
            if m is None or m == j.score:
                continue
            chosen = median_outcomes.get(j.req_code)
            if chosen is None:
                # 拿不到那一轮的完整结果（老数据/老路径）→
                # 退而求其次：只换分数与状态（分数与状态必须一起换，
                # 否则 state↔score 对不上，落库校验器会拦下）。
                j.score = m if m > 0 else None
                j.state = _state_from_score(m)
                continue
            _adopt_sampled_outcome(j, chosen)
    else:
        result.stability = StabilityReport(note="未启用稳定性采样")

    # ---- 6.5 state ↔ score 一一对应（PRD §三态判定：落库校验器强制检查）
    #
    # **在聚合之前先修好** —— 聚合用的就是这些 state/score，
    # 不匹配的话分数与分档是按一份自相矛盾的数据算出来的。
    # 落库时还会再校验一次（`persistence`），那是最后一道。
    _enforce_state_score(judgements, result)

    # ---- 7. 聚合
    guard("aggregating")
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
    with _stage_timer(result.stage_timings, "aggregating"):
        agg = aggregate(jresults, weights, levels, coverage_floor=settings.COVERAGE_FLOOR,
                        scale_recal_variant=settings.SCALE_RECAL_VARIANT)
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
