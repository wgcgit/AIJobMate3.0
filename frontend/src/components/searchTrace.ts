/**
 * 「检索范围」面板的**白名单** —— 只有这些字段可以渲染出去。
 *
 * ## 为什么要有白名单
 *
 * `search_trace` 里同时住着两样东西：
 *
 * 1. **检索轨迹**（`query` / `candidates` / `notes` …）—— 给用户看的；
 * 2. **模型原文与内部细节**（`model_reasoning_raw`、`accepted_detail[].why`、
 *    `dropped_signals`、`model_verdict` …）—— 给排障看的。
 *
 * 第 2 类**可能含禁词**（模型被拦下的原文就是这么进来的）。
 * 报告页只渲染第 1 类 → 所以这里是**白名单**，不是黑名单：
 * 以后 `search_trace` 多加一个键，**默认不渲染**，要显示得往这里加。
 *
 * PRD §报告：「**可展开查看检索范围**」——
 * 这个面板就是那句话的兑现，所以白名单不能少也不能多。
 */

/** 顶层白名单 —— 顺序即展示顺序 */
export const TRACE_SCALAR_FIELDS = [
  'query',
  'family_filter',
  'total_in_family',
  'total_in_table',
  'fallback_used',
  'counting_basis',
  'state_score_degraded',
  'notes'
] as const

/** 候选标签的白名单 —— 候选是列表，每一项也只渲染这几个键 */
export const TRACE_CANDIDATE_FIELDS = [
  'tag_name',
  'match_type',
  'matched_on',
  'synonyms_checked',
  'synonym_hits'
] as const

export interface TraceCandidateView {
  tag_name?: string
  match_type?: string
  matched_on?: string
  synonyms_checked?: number
  synonym_hits?: number
}

export interface TraceView {
  query?: string
  family_filter?: string | null
  total_in_family?: number
  total_in_table?: number
  fallback_used?: boolean
  counting_basis?: string
  state_score_degraded?: string
  notes?: string[]
  candidates: TraceCandidateView[]
}

/** 面板里每一行的标签 —— 显示给人看的名字 */
export const TRACE_FIELD_LABELS: Record<string, string> = {
  query: '检索词',
  family_filter: '限定岗位族',
  total_in_family: '同族标签数',
  total_in_table: '全表标签数',
  fallback_used: '是否回退全表',
  counting_basis: '计数口径',
  state_score_degraded: '一致性降级',
  notes: '检索说明'
}

/**
 * **值的**显示名 —— 有些键的值是内部代号，要翻成人话。
 *
 * `counting_basis` 的三个值对应「细项这批命中是从哪来的」：
 *
 * | 值 | 含义 |
 * |---|---|
 * | `vocab_groups` | 细项 = 词表条目的 `required_signals` |
 * | `derived_groups` | 细项 = 要求原文派生的短语（**偏松**：同一条要求挂上词表与挂不上会差一档） |
 * | `legacy_flat_count` | 读不到计数分组 → 旧口径（命中数 = 命中条数） |
 *
 * ⚠️ 这三个值**不是同一件事的三个档位** ——
 * 「计数规则只有一份」，但**命中的细项批次各有来源**。
 */
export const TRACE_VALUE_LABELS: Record<string, string> = {
  vocab_groups: '词表细项',
  derived_groups: '派生细项（要求原文）',
  legacy_flat_count: '旧口径（读不到分组）'
}

export const TRACE_CANDIDATE_FIELD_LABELS: Record<string, string> = {
  tag_name: '标签',
  match_type: '匹配方式',
  matched_on: '命中词',
  synonyms_checked: '查过同义词',
  synonym_hits: '同义词命中'
}

/**
 * 把原始 `search_trace` 削成**只有白名单字段**的视图。
 *
 * 没有可展示内容时返回 `null`（面板就不该出现）。
 */
export function buildTraceView(trace: unknown): TraceView | null {
  if (!trace || typeof trace !== 'object') return null
  const src = trace as Record<string, any>
  const out: TraceView = { candidates: [] }

  for (const key of TRACE_SCALAR_FIELDS) {
    const value = src[key]
    if (value === undefined || value === null) continue
    if (key === 'notes') {
      // notes 是字符串数组 —— 只留字符串，别把别的东西塞进来
      out.notes = Array.isArray(value)
        ? value.filter(n => typeof n === 'string')
        : []
      continue
    }
    ;(out as any)[key] = value
  }

  const rawCandidates = Array.isArray(src.candidates) ? src.candidates : []
  for (const c of rawCandidates) {
    if (!c || typeof c !== 'object') continue
    const item: TraceCandidateView = {}
    for (const key of TRACE_CANDIDATE_FIELDS) {
      const value = (c as any)[key]
      if (value === undefined || value === null) continue
      ;(item as any)[key] = value
    }
    if (Object.keys(item).length === 0) continue
    out.candidates.push(item)
  }

  return hasTraceContent(out) ? out : null
}

/** 有没有值得展示的内容 —— 没有就不渲染面板 */
export function hasTraceContent(view: TraceView | null): boolean {
  if (!view) return false
  for (const key of TRACE_SCALAR_FIELDS) {
    if (key === 'notes') {
      if ((view.notes || []).length > 0) return true
      continue
    }
    const v = (view as any)[key]
    if (v !== undefined && v !== null && v !== '') return true
  }
  return view.candidates.length > 0
}
