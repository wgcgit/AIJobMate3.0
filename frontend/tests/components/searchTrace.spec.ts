/**
 * 「检索范围」面板的**白名单** —— 终审 I-6。
 *
 * PRD §报告承诺了三处「可展开查看检索范围」，报告页一个都没有。
 *
 * 这个用例钉住两件事：
 *
 * 1. **该显示的显示** —— 检索轨迹的字段能被渲染出来；
 * 2. **不该显示的不显示** —— `search_trace` 里混着模型原文
 *    （`model_reasoning_raw`、`accepted_detail[].why`），
 *    **一个字都不许出现在页面上**。
 */

import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import {
  buildTraceView,
  hasTraceContent,
  TRACE_SCALAR_FIELDS,
  TRACE_CANDIDATE_FIELDS
} from '@/components/searchTrace'
import SearchTracePanel from '@/components/SearchTracePanel.vue'

/** 一份「什么都有」的轨迹 —— 含模型原文与内部细节 */
function fullTrace() {
  return {
    query: 'Java 后端开发',
    family_filter: '后端开发',
    total_in_family: 12,
    total_in_table: 340,
    fallback_used: false,
    notes: ['同义词命中 1 个'],
    candidates: [
      {
        tag_id: 'T-007',
        tag_name: 'Java',
        score: 0.93,
        match_type: '字面',
        matched_on: 'Java',
        detail: '内部细节',
        synonyms_checked: 2,
        synonym_hits: 1
      }
    ],
    // ↓↓↓ **不许渲染的东西** ↓↓↓
    judge_path: 'model',
    hits_basis: '模型采纳 2 条证据，命中 2 项',
    hit_signal_count: 2,
    model_reasoning: '模型认为……',
    model_reasoning_raw: '**模型原文，含禁词**',
    model_verdict: '满足',
    model_score: 4,
    accepted: ['E01'],
    accepted_detail: [
      { ev_code: 'E01', hit_signals: ['Java'], why: '**模型逐条解释，含禁词**' }
    ],
    dropped_signals: ['Kotlin'],
    strict_hit: ['E01'],
    similar_recall: []
  }
}

describe('检索范围面板的白名单', () => {
  it('白名单里的字段要留下', () => {
    const view = buildTraceView(fullTrace())
    expect(view).not.toBeNull()
    expect(view!.query).toBe('Java 后端开发')
    expect(view!.family_filter).toBe('后端开发')
    expect(view!.total_in_family).toBe(12)
    expect(view!.total_in_table).toBe(340)
    expect(view!.fallback_used).toBe(false)
    expect(view!.notes).toEqual(['同义词命中 1 个'])
    expect(view!.candidates.length).toBe(1)
    expect(view!.candidates[0].tag_name).toBe('Java')
    expect(view!.candidates[0].match_type).toBe('字面')
    expect(view!.candidates[0].matched_on).toBe('Java')
    expect(view!.candidates[0].synonyms_checked).toBe(2)
    expect(view!.candidates[0].synonym_hits).toBe(1)
  })

  it('**白名单外的字段一个都不许留下**', () => {
    const view = buildTraceView(fullTrace())
    const keys = Object.keys(view!)
    for (const key of keys) {
      if (key === 'candidates') continue
      expect(TRACE_SCALAR_FIELDS).toContain(key)
    }
    const candidateKeys = Object.keys(view!.candidates[0])
    for (const key of candidateKeys) {
      expect(TRACE_CANDIDATE_FIELDS).toContain(key)
    }
  })

  it('候选里的内部字段（tag_id / score / detail）不许留下', () => {
    const view = buildTraceView(fullTrace())
    const c = view!.candidates[0] as any
    expect(c.tag_id).toBeUndefined()
    expect(c.score).toBeUndefined()
    expect(c.detail).toBeUndefined()
  })

  it('没有轨迹时返回 null —— 面板不出现', () => {
    expect(buildTraceView(null)).toBeNull()
    expect(buildTraceView(undefined)).toBeNull()
    expect(buildTraceView({})).toBeNull()
    expect(hasTraceContent(buildTraceView({}))).toBe(false)
  })
})

describe('检索范围面板的渲染', () => {
  const stubs = {
    NCollapse: { template: '<div class="n-collapse"><slot /></div>' },
    NCollapseItem: {
      props: ['title'],
      template:
        '<div class="n-collapse-item"><div class="collapse-title">{{ title }}</div><slot /></div>'
    }
  }

  it('白名单字段要渲染出来', () => {
    const wrapper = mount(SearchTracePanel, {
      props: { trace: fullTrace() },
      global: { stubs }
    })
    const text = wrapper.text()
    expect(text).toContain('检索范围')
    expect(text).toContain('Java 后端开发')
    expect(text).toContain('后端开发')
    expect(text).toContain('同义词命中 1 个')
    expect(text).toContain('Java')
  })

  it('**模型原文一个字都不许出现在页面上**', () => {
    const wrapper = mount(SearchTracePanel, {
      props: { trace: fullTrace() },
      global: { stubs }
    })
    const text = wrapper.text()
    expect(text).not.toContain('模型原文')
    expect(text).not.toContain('含禁词')
    expect(text).not.toContain('模型认为')
    expect(text).not.toContain('模型逐条解释')
    // 内部细节也不许
    expect(text).not.toContain('内部细节')
  })

  it('没有轨迹时不渲染面板', () => {
    const wrapper = mount(SearchTracePanel, {
      props: { trace: null },
      global: { stubs }
    })
    expect(wrapper.text()).not.toContain('检索范围')
    expect(wrapper.find('.n-collapse').exists()).toBe(false)
  })
})
