import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import Report from '@/views/analysis/Report.vue'

vi.mock('@/api/analysis', () => ({
  getReport: vi.fn(),
  adjustWeight: vi.fn(),
  submitFeedback: vi.fn()
}))

// useMessage 需要 <n-message-provider /> 祖先，测试里直接 mock 掉。
// 组件用的是组合式 API（useMessage() / useRoute()），
// global.mocks 只对 Options API 的 this.$xxx 生效，挂不上。
const mockMessage = {
  success: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
  warning: vi.fn()
}

vi.mock('naive-ui', async () => {
  const actual = await vi.importActual<any>('naive-ui')
  return {
    ...actual,
    useMessage: () => mockMessage
  }
})

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: '7' }, query: {} }),
  useRouter: () => ({ push: vi.fn(), back: vi.fn() })
}))

/** 构造一份完整的报告，覆盖四块结构 */
function makeReport(overrides: any = {}) {
  return {
    report_id: 1,
    job_id: 7,
    status: '完成',
    score: 69,
    score_range: null,
    coverage: 0.86,
    band: '良好',
    band_enabled: true,
    gate_conclusion: '可投',
    gate_summary: { 通过: 3, 不通过: 0, 未提及: 0 },
    gate_items: [
      { req_code: 'G01', text: '本科学历', state: '通过', reason: '命中 1 项正向信号', conflict_quote: null, bypassable: null }
    ],
    judgements: [
      {
        req_code: 'R01',
        text: '熟悉 Java 后端开发',
        level: 'core',
        weight: 0.3,
        state: '满足',
        score: 4,
        cited_evidence: [
          { ev_code: 'E01', raw_quote: '使用 Java 开发订单系统', role: '主导', source: '工作经历', time_range: { start_year: 2024, end_year: 2025 }, result_quant: null }
        ],
        reason: '有明确证据支持：主导，命中 2 项信号',
        missing: '',
        search_trace: null,
        gate_state: null,
        gate_reason: null,
        judgement_id: 101
      },
      {
        req_code: 'R02',
        text: '必须有 Kubernetes 经验',
        level: 'must',
        weight: 0.5,
        state: '简历未证明',
        score: null,
        cited_evidence: [],
        reason: '简历中未找到相关描述，可展开查看检索范围',
        missing: '',
        search_trace: null,
        gate_state: null,
        gate_reason: null,
        judgement_id: 102
      }
    ],
    highlights: [
      { req_code: 'R01', text: '熟悉 Java 后端开发', score: 5, quote: '使用 Java 开发订单系统' }
    ],
    stability: null,
    high_cost: false,
    degraded: false,
    coverage_insufficient: false,
    unparsed_note: null,
    created_at: '2026-11-30T10:00:00',
    ...overrides
  }
}

async function mountReport(report = makeReport()) {
  const { getReport } = await import('@/api/analysis')
  ;(getReport as any).mockResolvedValue(report)
  const wrapper = mount(Report, {
    global: {
      stubs: {
        NCard: {
          props: ['title'],
          template: '<div class="n-card"><div class="card-header"><span class="card-title">{{ title }}</span><slot name="header" /><slot name="header-extra" /></div><slot /></div>'
        },
        NButton: { template: '<button><slot /></button>' },
        NTag: { template: '<span class="n-tag"><slot /></span>' },
        NAlert: { template: '<div class="n-alert"><slot /></div>' },
        NResult: { template: '<div class="n-result"><slot name="footer" /></div>' },
        NSkeleton: true,
        NList: { template: '<div><slot /></div>' },
        NListItem: { template: '<div class="n-list-item"><slot /></div>' },
        NThing: { template: '<div><div class="thing-header"><slot name="header" /></div><div class="thing-desc"><slot name="description" /></div></div>' },
        NSpace: { template: '<div><slot /></div>' },
        NEmpty: { template: '<div class="n-empty" />' },
        NInput: { template: '<input />' },
        NSelect: { template: '<select />' },
        NIcon: { template: '<i><slot /></i>' },
        NModal: { template: '<div class="n-modal"><slot /><slot name="action" /></div>' },
        NForm: { template: '<form><slot /></form>' },
        NFormItem: { template: '<div><slot /></div>' },
        NSlider: { template: '<input type="range" />' },
        NCollapse: { template: '<div class="n-collapse"><slot /></div>' },
        NCollapseItem: {
          props: ['title'],
          template:
            '<div class="n-collapse-item"><div class="collapse-title">{{ title }}</div><slot /></div>'
        },
        NSpin: true,
        NPagination: true
      }
    }
  })
  await new Promise(r => setTimeout(r, 0))
  return wrapper
}

describe('报告页四块结构', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('应该渲染结论条：分数、覆盖度、门槛结论', async () => {
    const wrapper = await mountReport()
    const text = wrapper.text()

    expect(text).toContain('69')
    expect(text).toContain('证据覆盖 86%')
    expect(text).toContain('可投')
  })

  it('应该渲染门槛清单，含三态计数', async () => {
    const wrapper = await mountReport()
    const text = wrapper.text()

    expect(text).toContain('硬性条件')
    expect(text).toContain('通过 3')
    expect(text).toContain('本科学历')
  })

  it('应该渲染证据矩阵：判定、分数、引用原文', async () => {
    const wrapper = await mountReport()
    const text = wrapper.text()

    expect(text).toContain('证据矩阵')
    expect(text).toContain('满足')
    expect(text).toContain('使用 Java 开发订单系统')
    expect(text).toContain('权重 30%')
  })

  it('应该渲染亮点块', async () => {
    const wrapper = await mountReport()
    const text = wrapper.text()

    expect(text).toContain('亮点')
    expect(text).toContain('这几条是你简历里最有力的部分')
  })
})

describe('报告页异常态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('门槛不通过时应该置顶不可投', async () => {
    const report = makeReport({
      gate_summary: { 通过: 2, 不通过: 1, 未提及: 0 },
      gate_conclusion: '不可投',
      gate_items: [
        { req_code: 'G01', text: '全日制本科', state: '不通过', reason: '简历中的表述与硬性要求冲突', conflict_quote: '自考本科', bypassable: true }
      ]
    })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).toContain('不可投')
    expect(text).toContain('自考本科')
    expect(text).toContain('可绕过')
  })

  it('门槛未提及时只提示，不说不可投', async () => {
    const report = makeReport({
      gate_summary: { 通过: 2, 不通过: 0, 未提及: 1 },
      gate_conclusion: '1 项硬性条件在简历中未提及，无法确认',
      gate_items: [
        { req_code: 'G02', text: '持有 AWS 认证', state: '未提及', reason: '简历中未找到相关描述，可展开查看检索范围', conflict_quote: null, bypassable: null }
      ]
    })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).toContain('1 项硬性条件在简历中未提及，无法确认')
    expect(text).not.toContain('不可投')
  })

  it('覆盖度不足时不出分数，改为「不出分」', async () => {
    const report = makeReport({ score: null, coverage: 0.4, coverage_insufficient: true })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).toContain('不出分')
    expect(text).toContain('证据覆盖不足')
  })

  it('降级时应说明部分结论基于规则匹配', async () => {
    const report = makeReport({ degraded: true })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).toContain('规则匹配')
  })

  it('低稳定时档位应显示为区间', async () => {
    const report = makeReport({
      score_range: [66, 73],
      stability: {
        low: true,
        range: 12,
        samples: 3,
        scores: [66, 70, 73],
        band_range: ['一般', '良好'],
        note: '3 次采样的分数极差 12.0 分，超过 8 分阈值，判定为低稳定。建议复核后再做决定。'
      }
    })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).toContain('66—73')
    expect(text).toContain('低稳定')
    expect(text).toContain('一般—良好')
  })
})

describe('报告页权重调整', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('must 项不应该出现可调滑杆', async () => {
    const wrapper = await mountReport()
    // R02 是 must 项 —— 不应有滑杆
    expect(wrapper.findAll('input[type="range"]').length).toBe(1)
  })

  it('must 项应显示不可调的原因', async () => {
    const wrapper = await mountReport()
    expect(wrapper.text()).toContain('必须项不可调权重')
  })
})

// ---------------------------------------------------------------- 降级可见性

/** 造一条带 search_trace 的判定 —— 降级标记就落在这一层 */
function judgementWithTrace(trace: any) {
  return {
    req_code: 'R01',
    text: '熟悉 Java 后端开发',
    level: 'core',
    weight: 0.3,
    state: '满足',
    score: 4,
    cited_evidence: [],
    reason: '有明确证据支持',
    missing: '',
    search_trace: trace,
    gate_state: null,
    gate_reason: null,
    judgement_id: 101
  }
}

describe('报告页降级标记', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('主判定兜底的条目应标出降级', async () => {
    const report = makeReport({
      degraded: true,
      judgements: [
        judgementWithTrace({
          judge_path: 'pure_fallback',
          fallback_error: '模型判定失败，本条按规则匹配得出'
        })
      ]
    })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).toContain('降级：模型判定失败，本条按规则匹配得出')
  })

  it('采样轮兜底的条目也应标出降级', async () => {
    const report = makeReport({
      degraded: true,
      judgements: [
        judgementWithTrace({
          judge_path: 'model',
          sampling_fallback_error: '采样轮有结论退回规则匹配'
        })
      ]
    })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).toContain('降级：采样轮有结论退回规则匹配')
  })

  it('没有被标记的条目时不应出现降级标记', async () => {
    const report = makeReport({
      degraded: true,
      judgements: [judgementWithTrace(null)]
    })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).not.toContain('降级：')
  })

  it('有被标记的条目时顶部告警应说明已标注', async () => {
    const report = makeReport({
      degraded: true,
      judgements: [
        judgementWithTrace({
          judge_path: 'model',
          sampling_fallback_error: '采样轮有结论退回规则匹配'
        })
      ]
    })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).toContain('已标注受影响的条目')
  })

  it('没有被标记的条目时顶部告警不该说已标注', async () => {
    const report = makeReport({
      degraded: true,
      judgements: [judgementWithTrace(null)]
    })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).not.toContain('已标注受影响的条目')
  })
})

describe('报告页命中口径', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('应把命中数是怎么来的说清楚', async () => {
    // hits_basis 是「命中 0 项」的两种成因（检索为空 / 模型全否）的唯一说明
    const report = makeReport({
      judgements: [
        judgementWithTrace({
          judge_path: 'model',
          hits_basis: '检索范围内找到 2 条候选证据，模型一条都没采纳，命中数按 0 项计'
        })
      ]
    })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).toContain('命中口径：')
    expect(wrapper.text()).toContain('模型一条都没采纳')
  })

  it('没有轨迹的条目不该出现命中口径', async () => {
    const report = makeReport({ judgements: [judgementWithTrace(null)] })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).not.toContain('命中口径：')
  })

  it('不许把整个 search_trace 渲染出来', async () => {
    // search_trace 里还有模型原文（model_reasoning_raw）与 accepted_detail[].why
    const report = makeReport({
      judgements: [
        judgementWithTrace({
          judge_path: 'model',
          hits_basis: '模型采纳 1 条证据，按词表细项口径命中 2 项信号',
          model_reasoning_raw: '这段模型原文不许出现在报告里'
        })
      ]
    })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).toContain('模型采纳 1 条证据')
    expect(wrapper.text()).not.toContain('这段模型原文不许出现在报告里')
  })
})

// ---------------------------------------------------------------- 检索范围

/**
 * PRD §报告承诺了三处「**可展开查看检索范围**」——
 * 报告页一个都没有（终审 I-6）。
 *
 * 这里钉住：门槛项与证据矩阵**都要有**这个折叠面板，
 * 而且面板里**不许出现模型原文**。
 */
describe('报告页检索范围', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  const trace = {
    query: 'Scala 函数式',
    family_filter: '后端开发',
    total_in_family: 12,
    total_in_table: 340,
    fallback_used: false,
    notes: ['同义词命中 1 个'],
    candidates: [
      {
        tag_id: 'T-007',
        tag_name: 'Scala',
        score: 0.93,
        match_type: '字面',
        matched_on: 'Scala',
        detail: '内部细节',
        synonyms_checked: 2,
        synonym_hits: 1
      }
    ],
    model_reasoning_raw: '这段模型原文不许出现在报告里',
    accepted_detail: [{ ev_code: 'E01', hit_signals: ['Java'], why: '模型逐条解释' }]
  }

  it('证据矩阵里每一条都要能展开查看检索范围', async () => {
    const report = makeReport({ judgements: [judgementWithTrace(trace)] })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    // **面板本身要在**（折叠面板的标题）
    expect(wrapper.findAll('.n-collapse').length).toBe(1)
    expect(text).toContain('检索范围')
    // 面板里的内容（用不会与别的文案撞上的值）
    expect(text).toContain('Scala 函数式')
    expect(text).toContain('同义词命中 1 个')
  })

  it('门槛项也要能展开查看检索范围', async () => {
    const report = makeReport({
      gate_items: [
        {
          req_code: 'G01',
          text: '本科学历',
          state: '未提及',
          reason: '简历中未找到相关描述，可展开查看检索范围',
          conflict_quote: null,
          bypassable: null,
          search_trace: trace
        }
      ]
    })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(wrapper.findAll('.n-collapse').length).toBe(1)
    expect(text).toContain('Scala 函数式')
  })

  it('检索范围面板里不许出现模型原文', async () => {
    const report = makeReport({
      judgements: [judgementWithTrace(trace)],
      gate_items: [
        {
          req_code: 'G01',
          text: '本科学历',
          state: '未提及',
          reason: '简历中未找到相关描述',
          conflict_quote: null,
          bypassable: null,
          search_trace: trace
        }
      ]
    })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).not.toContain('这段模型原文不许出现在报告里')
    expect(text).not.toContain('模型逐条解释')
    expect(text).not.toContain('内部细节')
  })

  it('没有轨迹的条目不该出现检索范围面板', async () => {
    const report = makeReport({ judgements: [judgementWithTrace(null)] })
    const wrapper = await mountReport(report)

    expect(wrapper.findAll('.n-collapse').length).toBe(0)
  })
})

/**
 * 过程记录（拦截与降级）要看得见 ✓ ✓
 *
 * PRD §上线门槛第 3 条：「编造证据进入报告的数量为零，**拦截日志可查**」。
 * → 以前这批记录只活在服务端内存里 ⇒ **页面查不到** ✓ ✗。
 */
describe('过程记录（拦截与降级）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('有拦截记录时，页面上要出现「过程记录」与那几条记录', async () => {
    const report = makeReport({
      notes: [
        '第 3 条证据的引用未能在简历中回查，已剔除',
        'R07：模型判定失败，本条按规则匹配得出'
      ]
    })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).toContain('过程记录')
    expect(text).toContain('第 3 条证据的引用未能在简历中回查，已剔除')
    expect(text).toContain('R07：模型判定失败，本条按规则匹配得出')
    expect(wrapper.findAll('.notes-collapse').length).toBe(1)
  })

  it('标题上要写清楚有几条', async () => {
    const report = makeReport({ notes: ['一', '二', '三'] })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).toContain('本次共 3 条')
  })

  it('没有记录时，不该出现这一块', async () => {
    const report = makeReport({ notes: [] })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).not.toContain('过程记录')
    expect(wrapper.findAll('.notes-collapse').length).toBe(0)
  })

  it('阶段耗时只给排查用，页面上不许渲染', async () => {
    // ⚠️ 阶段耗时是内部性能数据 ✓ ✓ → 给用户看没有意义 ✓ ✓
    const report = makeReport({ stage_timings: { judging: 42.5 } })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).not.toContain('42.5')
    expect(text).not.toContain('阶段耗时')
  })
})
