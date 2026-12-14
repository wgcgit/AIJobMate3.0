import api from './client'

/**
 * 匹配度评分接口 —— 对应后端 `/api/v1/analysis/*`。
 *
 * 类型定义跟后端 `app/schemas/analysis.py` 一一对应。
 * 改后端 schema 时这里要跟着改 —— 前端不校验运行时形状，
 * 字段名对不上时表现是「页面上一片 undefined」，很难查。
 */

// ---------------------------------------------------------------- 提交任务

export interface AnalysisRequest {
  jd_content: string
  resume_content: string
  job_id?: number | null
  resume_id?: number | null
  job_name?: string | null
  company_name?: string | null
  resume_name?: string | null
}

export interface TaskCreatedResponse {
  job_id: number
  idempotent_key: string
  /** true 表示命中重跑窗口，直接返回既有报告，没有重新计费 */
  cached: boolean
  status: string
  /** 重跑窗口剩余秒数 */
  rerun_remaining_seconds?: number | null
}

export async function createAnalysis(payload: AnalysisRequest): Promise<TaskCreatedResponse> {
  return api.post('/v1/analysis', payload)
}

// ---------------------------------------------------------------- 进度

export interface ProgressResponse {
  job_id: number
  status: string
  completed: number
  total: number
  stage?: string | null
  message?: string | null
  /** PRD §错误码表：`E_TIMEOUT` = 关键节点超时（可重试） */
  error_code?: string | null
  error?: string | null
  /** 失败的这次什么都没写 ⇒ 重试是干净的 */
  retryable?: boolean
}

export async function getProgress(idempotentKey: string): Promise<ProgressResponse> {
  return api.get('/v1/analysis/progress', { params: { idempotent_key: idempotentKey } })
}

// ---------------------------------------------------------------- 重试

/**
 * 重跑一次失败的任务 ✓ ✓
 *
 * PRD §性能：「超时按失败处理并允许重试」✓ ✓
 * ⇒ 不用重新发一遍 JD 与简历全文 —— 服务端从任务上下文里取原文重跑 ✓ ✓。
 */
export async function retryAnalysis(idempotentKey: string): Promise<TaskCreatedResponse> {
  return api.post('/v1/analysis/retry', null, { params: { idempotent_key: idempotentKey } })
}

// ---------------------------------------------------------------- 要求清单

export interface RequirementItem {
  req_code: string
  text: string
  capability?: string | null
  family_id?: string | null
  level: string
  weight: number
  weight_detail: Record<string, any>
  is_gate: boolean
  gate_state?: string | null
  /** must 项与门槛项为 false，滑杆置灰 */
  adjustable: boolean
  source_span?: { start?: number; end?: number; quote?: string } | null
  signals: string[]
  substitutes: string[]
}

export interface RequirementListResponse {
  job_id: number
  requirements: RequirementItem[]
  alpha_used: number
  config_version?: string | null
}

export async function getRequirements(jobId: number): Promise<RequirementListResponse> {
  return api.get(`/v1/analysis/requirements/${jobId}`)
}

// ---------------------------------------------------------------- 报告

export interface EvidenceItem {
  ev_code: string
  raw_quote: string
  span?: { start?: number; end?: number } | null
  role?: string | null
  time_range?: Record<string, any> | null
  scale?: Record<string, any> | null
  result_quant?: string | null
  source?: string | null
}

export interface JudgementItem {
  req_code: string
  text: string
  level: string
  weight: number
  state: string
  /** 1–5；「简历未证明」为 null */
  score?: number | null
  cited_evidence: EvidenceItem[]
  reason?: string | null
  missing?: string | null
  search_trace?: Record<string, any> | null
  gate_state?: string | null
  gate_reason?: string | null
  /** JD 内部矛盾标记 —— 两条都保留，但要让用户看见它们打架 */
  conflict?: boolean
  /** 反馈接口要的是判定记录的数据库主键 */
  judgement_id?: number | null
}

export interface GateItem {
  req_code: string
  text: string
  /** 通过 / 不通过 / 未提及 */
  state: string
  reason?: string | null
  conflict_quote?: string | null
  bypassable?: boolean | null
  /**
   * 检索轨迹 —— PRD §报告「可展开查看检索范围」。
   * ⚠️ 里面混着模型原文，**只渲染白名单字段**（见 `@/components/searchTrace.ts`）。
   */
  search_trace?: Record<string, any> | null
}

export interface HighlightItem {
  req_code: string
  text: string
  score?: number | null
  quote?: string | null
}

// ------------------------------------------------- 能力差距（V3.2 §5）

/** 差距五类 —— 与规格 §3 / 后端 gap_analysis.py 的分类逐字一致 */
export type GapCategory = '核心栈缺证' | '时效过期' | '角色旁观' | '缺量化' | '年限门槛未达'

/** 严重度：数字小 = 更急（P1 最急），排序键见规格 §4 */
export type GapSeverity = 'P1' | 'P2' | 'P3' | 'P4'

export interface GapItem {
  req_code: string
  category: GapCategory
  severity: GapSeverity
  /** JD 要求原文 */
  text: string
  /** 补料反问 —— 后端模板生成，前端原样展示，不改写 */
  ask: string
  /** 引用的 ev_code 列表；时效类给证据最后年份（end_year） */
  evidence_hint: string[]
  weight: number
}

export interface GapBlock {
  items: GapItem[]
  /** 折叠面板收起的条数（items 前 3 条之外的其余条数） */
  hidden_count: number
}

export interface StabilityReport {
  low: boolean
  range: number
  samples: number
  scores: number[]
  band_range?: string[] | null
  note: string
}

export interface ReportResponse {
  report_id: number
  job_id: number
  status: string
  score?: number | null
  /** 低稳定时给出的分数区间 [min, max] */
  score_range?: number[] | null
  coverage?: number | null
  band?: string | null
  band_enabled: boolean
  gate_conclusion?: string | null
  gate_summary: Record<string, number>
  gate_items: GateItem[]
  judgements: JudgementItem[]
  highlights: HighlightItem[]
  /**
   * 能力差距与补料建议（V3.2 区块五）。
   * 旧快照没有这个字段 ⇒ null，整块不渲染。
   */
  gaps?: GapBlock | null
  stability?: StabilityReport | null
  high_cost: boolean
  degraded: boolean
  coverage_insufficient: boolean
  /**
   * 低覆盖提示 ✓ ✓（PRD §聚合与护栏第 2 条乙版，2026-12-15）——
   *
   * 覆盖度介于护栏（0.40）与提示上限（0.60）之间 ⇒ **出了分，但要标注**
   * 「证据覆盖不足，评分仅供参考」✓ ✓。
   * ⚠️ 与 `coverage_insufficient` 是**两件事**：那个「不出分」，这个「出了但打折」✓ ✓。
   * ⚠️ 旧快照没有这个字段 ⇒ undefined ⇒ 不提示（向后兼容）✓ ✓。
   */
  low_coverage?: boolean
  unparsed_note?: string | null
  /**
   * 拦截与降级记录 ✓ ✓
   *
   * PRD §上线门槛第 3 条：「编造证据进入报告的数量为零，**拦截日志可查**」。
   * → 以前这批记录只活在服务端内存里 ⇒ **查不到** ✓ ✗。
   */
  notes?: string[]
  /**
   * 阶段级耗时（秒）✓ ✓ —— 端到端 90 秒那条目标要靠它分解 ✓ ✓
   * ⚠️ **只给排查用，不给用户看** ✓ ✓ → 前端不渲染 ✓ ✓。
   */
  stage_timings?: Record<string, number>
  created_at?: string | null
}

export async function getReport(jobId: number): Promise<ReportResponse> {
  return api.get(`/v1/analysis/report/${jobId}`)
}

// ---------------------------------------------------------------- 报告列表

export interface ReportSummaryItem {
  report_id: number
  job_id: number
  job_name?: string | null
  company_name?: string | null
  score?: number | null
  coverage?: number | null
  band?: string | null
  degraded: boolean
  created_at?: string | null
}

export interface ReportListResponse {
  items: ReportSummaryItem[]
}

export async function getReports(): Promise<ReportListResponse> {
  return api.get('/v1/analysis/reports')
}

// ---------------------------------------------------------------- 调权重

export interface WeightAdjustRequest {
  req_code: string
  /** 只允许 0.5 / 1.0 / 1.5 */
  coefficient: number
}

export interface WeightAdjustResponse {
  req_code: string
  new_weight: number
  score?: number | null
  coverage: number
  must_weight_ratio: number
  requirement_weights: Record<string, number>
}

export async function adjustWeight(
  jobId: number,
  payload: WeightAdjustRequest
): Promise<WeightAdjustResponse> {
  return api.post(`/v1/analysis/adjust-weight/${jobId}`, payload)
}

// ---------------------------------------------------------------- 反馈

export interface FeedbackRequest {
  judgement_id: number
  type: string
  user_note?: string | null
}

export interface FeedbackResponse {
  id: number
  judgement_id: number
  status: string
  /** 反馈不触发重算，所以分数不变 */
  score_unchanged: boolean
}

export async function submitFeedback(payload: FeedbackRequest): Promise<FeedbackResponse> {
  return api.post('/v1/analysis/feedback', payload)
}
