from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime


class AnalysisRequest(BaseModel):
    """创建匹配任务入参

    PRD 输入规格：JD 不少于 100 字、不超过 5000 字；简历不超过 10 页或 2 万字；文件不超过 10MB。
    """

    jd_content: str
    resume_content: str
    job_id: Optional[int] = None
    resume_id: Optional[int] = None
    job_name: Optional[str] = None
    company_name: Optional[str] = None
    resume_name: Optional[str] = None


class TaskCreatedResponse(BaseModel):
    job_id: int
    idempotent_key: str
    cached: bool
    status: str
    rerun_remaining_seconds: Optional[int] = None


class ProgressResponse(BaseModel):
    job_id: int
    status: str
    completed: int
    total: int
    stage: Optional[str] = None
    message: Optional[str] = None
    # ⚠️ **失败要带错误码** ✓ ✓（PRD §错误码表：`E_TIMEOUT` | 关键节点超时 | 重试）✓ ✓
    error_code: Optional[str] = None
    error: Optional[str] = None
    # **能不能重试** ✓ ✓ —— 失败的这次**什么都没写** ✓ ✓ ⇒ 重试是干净的 ✓ ✓
    retryable: bool = False


class RequirementItem(BaseModel):
    """要求清单项（权重可见可调）"""

    req_code: str
    text: str
    capability: Optional[str] = None
    family_id: Optional[str] = None
    level: str
    weight: float
    weight_detail: Dict[str, Any] = {}
    is_gate: bool = False
    gate_state: Optional[str] = None       # 通过 / 不通过 / 未提及
    adjustable: bool = True                # must 与门槛项不可调
    source_span: Optional[Dict[str, Any]] = None
    signals: List[str] = []
    substitutes: List[str] = []


class RequirementListResponse(BaseModel):
    job_id: int
    requirements: List[RequirementItem]
    alpha_used: float = 0.0
    config_version: Optional[str] = None


class WeightAdjustRequest(BaseModel):
    req_code: str
    coefficient: float          # 0.5 / 1.0 / 1.5


class WeightAdjustResponse(BaseModel):
    req_code: str
    new_weight: float
    score: Optional[float]      # 覆盖度不足时为 null
    coverage: float
    must_weight_ratio: float
    requirement_weights: Dict[str, float]


class EvidenceItem(BaseModel):
    ev_code: str
    raw_quote: str
    span: Optional[Dict[str, Any]] = None
    role: Optional[str] = None
    time_range: Optional[Dict[str, Any]] = None
    scale: Optional[Dict[str, Any]] = None
    result_quant: Optional[str] = None
    source: Optional[str] = None


class JudgementItem(BaseModel):
    req_code: str
    text: str
    level: str
    weight: float
    state: str
    score: Optional[int] = None
    cited_evidence: List[EvidenceItem] = []
    reason: Optional[str] = None
    missing: Optional[str] = None
    search_trace: Optional[Dict[str, Any]] = None
    gate_state: Optional[str] = None
    gate_reason: Optional[str] = None
    # JD 内部矛盾标记（PRD §分支与失败处理：两条都保留并标冲突）
    conflict: bool = False
    # 反馈接口要的是判定记录的数据库主键，不是 req_code。
    # 报告接口不返回它，前端就无从提交反馈。
    judgement_id: Optional[int] = None


class GateItem(BaseModel):
    req_code: str
    text: str
    state: str              # 通过 / 不通过 / 未提及
    reason: Optional[str] = None
    conflict_quote: Optional[str] = None
    bypassable: Optional[bool] = None
    # **检索轨迹** —— PRD §报告：「可展开查看检索范围」。
    #
    # 判定项早就有这个字段了，门槛项没有 → 用户点开「不可投」那条，
    # **看不到这条到底检索了什么**（PRD 的承诺落空了一半）。
    #
    # ⚠️ **里面混着模型原文**（`model_reasoning_raw`）与
    # `accepted_detail[].why` —— **前端只渲染白名单里的字段**，
    # 不许整个渲染出来（`app/schemas` 只负责传，不负责筛）。
    search_trace: Optional[Dict[str, Any]] = None


class HighlightItem(BaseModel):
    req_code: str
    text: str
    score: Optional[int] = None
    quote: Optional[str] = None


class GapItem(BaseModel):
    """能力差距条目 —— 「最该补的三条」的一行（V3.2 差距块，规格 §5）

    分类判据与反问模板见 `app/services/gap_analysis.py`（纯计算、零模型调用）。
    """

    req_code: str
    # 核心栈缺证 / 时效过期 / 角色旁观 / 缺量化 / 年限门槛未达
    category: str
    # P1–P4（数字小=更急；must 未证明与年限门槛未达 → P1）
    severity: str
    text: str                     # JD 要求原文
    ask: str                      # 补料反问（一律条件句，不断言用户事实）
    # 引用的 ev_code 列表；时效过期类在尾部追加 end_year（str）
    evidence_hint: List[str] = []
    weight: float


class GapBlock(BaseModel):
    """能力差距块 —— 前 3 条展示，其余 hidden_count 进折叠面板（规格 §4）"""

    items: List[GapItem] = []
    hidden_count: int = 0


class ReportResponse(BaseModel):
    report_id: int
    job_id: int
    status: str
    score: Optional[float] = None
    score_range: Optional[List[float]] = None
    coverage: Optional[float] = None
    band: Optional[str] = None
    band_enabled: bool = False
    gate_conclusion: Optional[str] = None      # 不可投 / 可投 / N 项硬性条件在简历中未提及，无法确认
    gate_summary: Dict[str, int] = {}
    gate_items: List[GateItem] = []
    judgements: List[JudgementItem] = []
    highlights: List[HighlightItem] = []
    # 能力差距块（V3.2）—— 报告装配时现算（build_report_response），
    # 默认 None：旧快照 / 不带差距块的构造方不用动（规格 §5）。
    gaps: Optional[GapBlock] = None
    stability: Optional[Dict[str, Any]] = None
    high_cost: bool = False
    degraded: bool = False
    coverage_insufficient: bool = False
    # ⚠️ **低覆盖提示**（PRD §聚合与护栏第 2 条乙版，2026-12-15）——
    #   覆盖度介于护栏（0.40）与提示上限（0.60）之间 ⇒ **出了分，但要标注**
    #   「证据覆盖不足，评分仅供参考」✓ ✓。
    #   ⚠️ 与 `coverage_insufficient` 是**两件事**：那个是「不出分」，这个是「出了但打折」✓ ✓。
    low_coverage: bool = False
    unparsed_note: Optional[str] = None
    # ⚠️ **拦截与降级日志** ✓ ✓ —— PRD §上线门槛第 3 条：「拦截日志可查」。
    # → 「引用回查失败被剔除」这类事以前**只活在内存里** ✓ ✗ ⇒ 查不到 ✓ ✗。
    notes: List[str] = []
    # 阶段级耗时 —— 端到端 90 秒那条目标要靠它分解 ✓ ✓
    stage_timings: Dict[str, float] = {}
    created_at: Optional[datetime] = None


class FeedbackRequest(BaseModel):
    judgement_id: int
    type: str
    user_note: Optional[str] = None

class FeedbackResponse(BaseModel):
    id: int
    judgement_id: int
    status: str
    score_unchanged: bool = True


class ReportSummaryItem(BaseModel):
    """报告列表项 —— 只放列表页需要的字段"""
    report_id: int
    job_id: int
    job_name: Optional[str] = None
    company_name: Optional[str] = None
    score: Optional[float] = None
    coverage: Optional[float] = None
    band: Optional[str] = None
    degraded: bool = False
    created_at: Optional[datetime] = None


class ReportListResponse(BaseModel):
    items: List[ReportSummaryItem] = []
