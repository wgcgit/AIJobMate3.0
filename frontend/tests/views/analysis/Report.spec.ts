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
    low_coverage: false,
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
        NTag: { props: ['type'], template: '<span class="n-tag" :data-type="type"><slot /></span>' },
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

  it('低覆盖但过了护栏时出分，并标注「评分仅供参考」', async () => {
    const report = makeReport({ score: 50.6, coverage: 0.5, low_coverage: true })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).not.toContain('不出分')
    expect(text).toContain('证据覆盖不足')
    expect(text).toContain('评分仅供参考')
  })

  it('覆盖度充足时不出现「仅供参考」提示', async () => {
    const report = makeReport({ score: 72.5, coverage: 0.86 })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).not.toContain('评分仅供参考')
  })

  it('「不出分」与「仅供参考」互斥：不出分时只说前者', async () => {
    const report = makeReport({
      score: null,
      coverage: 0.3,
      coverage_insufficient: true,
      low_coverage: true,
    })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).toContain('只给证据矩阵')
    expect(text).not.toContain('评分仅供参考')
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

describe('报告页档位配色', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  /** 取档位标签的 data-type（n-tag 的 type 属性） */
  async function bandTypeOf(band: string) {
    const wrapper = await mountReport(makeReport({ band, band_enabled: true }))
    const tag = wrapper.findAll('.n-tag').find(t => t.text() === band)
    expect(tag, `没找到档位标签「${band}」`).toBeTruthy()
    return tag!.attributes('data-type')
  }

  it('「不匹配」应该是 error 色，不能和「一般」同色', async () => {
    // 2026-12-15 修：原先最差档与中间档一起落到 warning
    expect(await bandTypeOf('不匹配')).toBe('error')
    expect(await bandTypeOf('一般')).toBe('warning')
  })

  it('「优秀」「良好」分别走 success / info', async () => {
    expect(await bandTypeOf('优秀')).toBe('success')
    expect(await bandTypeOf('良好')).toBe('info')
  })

  it('档位开关关着时不该出档位标签', async () => {
    const wrapper = await mountReport(makeReport({ band_enabled: false }))
    // 页面上还有别的 n-tag（如门槛计数），所以只查「档位名」这一个
    const bandTags = wrapper.findAll('.n-tag').filter(t => t.text() === '良好')
    expect(bandTags.length).toBe(0)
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

// ---------------------------------------------------------------- 能力差距（V3.2 区块五）

/**
 * V3.2「能力差距与补料建议」块 —— 规格见
 * docs/superpowers/specs/2026-12-13-v32-能力差距报告块-design.md §5。
 *
 * ⚠️ ask 是后端模板生成的补料反问（条件句），**前端原样展示，不改写**
 * —— 这里用逐字匹配钉住这条红线。
 * 分类 / 严重度 / 排序都由后端算好，前端只渲染：
 * 前三条卡片 + 其余进折叠面板 + 空块不渲染。
 */

/** 造一组差距 —— 5 条：前 3 条出卡片，后 2 条进折叠面板（hidden_count=2） */
function makeGaps() {
  return {
    items: [
      {
        req_code: 'R02',
        category: '核心栈缺证',
        severity: 'P1',
        text: '必须有 Kubernetes 经验',
        ask: '这份 JD 要求 必须有 Kubernetes 经验。如果简历里确实做过，请在对应经历里补一段：用了什么、什么角色、什么结果。',
        evidence_hint: [],
        weight: 0.5
      },
      {
        req_code: 'R03',
        category: '时效过期',
        severity: 'P2',
        text: '熟悉 Scala',
        ask: '熟悉 Scala 的证据停在 2019 年。如果近 3 年内还在用，请补最近一次使用的场景与结果。',
        evidence_hint: ['E02'],
        weight: 0.3
      },
      {
        req_code: 'R04',
        category: '角色旁观',
        severity: 'P3',
        text: '主导过微服务拆分',
        ask: '这条要求看到你参与过某项目。如果你其实是主导或深度参与，请补上你的具体职责与产出。',
        evidence_hint: ['E01'],
        weight: 0.2
      },
      {
        req_code: 'R05',
        category: '缺量化',
        severity: 'P4',
        text: '熟悉 Java 后端开发',
        ask: '这条已经算满足。若有 QPS、转化率或规模数字，补一句量化结果，这条能到满分。',
        evidence_hint: ['E01'],
        weight: 0.3
      },
      {
        req_code: 'R06',
        category: '年限门槛未达',
        severity: 'P2',
        text: '5 年以上后端经验',
        ask: 'JD 要求 5 年相关经验，简历可确认的相关时长为 3 年。如有更早的相关经历未写出，请补充起止年份。',
        evidence_hint: [],
        weight: 0.5
      }
    ],
    hidden_count: 2
  }
}

describe('能力差距块（V3.2 区块五）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('应该渲染前三条差距卡片，其余进折叠面板', async () => {
    const report = makeReport({ gaps: makeGaps() })
    const wrapper = await mountReport(report)
    const text = wrapper.text()

    expect(text).toContain('能力差距与补料建议')
    // 前三条：卡片数量钉死为 3（排序由后端定，前端按 items 顺序取前三）
    expect(wrapper.findAll('.gap-top').length).toBe(3)
    expect(text).toContain('核心栈缺证')
    expect(text).toContain('时效过期')
    expect(text).toContain('角色旁观')
    expect(text).toContain('P1')
    // 折叠面板里恰好是剩下的 2 条
    expect(wrapper.findAll('.gaps-collapse .gap-item').length).toBe(2)
  })

  it('反问句要原样展示，前端不许改写', async () => {
    const report = makeReport({ gaps: makeGaps() })
    const wrapper = await mountReport(report)

    // 逐字匹配 —— 前端一旦改写文案，这个断言就红
    expect(wrapper.text()).toContain(
      '这份 JD 要求 必须有 Kubernetes 经验。如果简历里确实做过，请在对应经历里补一段：用了什么、什么角色、什么结果。'
    )
  })

  it('折叠面板标题要写清 hidden_count', async () => {
    const report = makeReport({ gaps: makeGaps() })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).toContain('其余 2 条差距')
  })

  it('恰好三条时不出现折叠面板', async () => {
    const gaps = makeGaps()
    gaps.items = gaps.items.slice(0, 3)
    gaps.hidden_count = 0
    const report = makeReport({ gaps })
    const wrapper = await mountReport(report)

    expect(wrapper.findAll('.gaps-collapse').length).toBe(0)
    expect(wrapper.text()).not.toContain('其余')
  })

  it('差距为空时整块不渲染', async () => {
    const report = makeReport({ gaps: { items: [], hidden_count: 0 } })
    const wrapper = await mountReport(report)

    expect(wrapper.text()).not.toContain('能力差距与补料建议')
  })

  it('旧快照没有 gaps 字段时不渲染也不报错', async () => {
    // G1 约定：旧快照 gaps=None —— 前端兼容 null / undefined 两种
    const report = makeReport({ gaps: null })
    const wrapper = await mountReport(report)
    expect(wrapper.text()).not.toContain('能力差距与补料建议')

    const report2 = makeReport()
    delete (report2 as any).gaps
    const wrapper2 = await mountReport(report2)
    expect(wrapper2.text()).not.toContain('能力差距与补料建议')
  })

  it('ev_code 引用要展示，点击后证据矩阵里对应原文要聚焦', async () => {
    // R04 的 evidence_hint 指到 E01；矩阵里 R01 引用的正是 E01
    const report = makeReport({ gaps: makeGaps() })
    const wrapper = await mountReport(report)

    expect(wrapper.findAll('.quote-focus').length).toBe(0)

    const evChip = wrapper.findAll('.gap-top .gap-ev').find(w => w.text() === 'E01')
    expect(evChip).toBeTruthy()
    await evChip!.trigger('click')

    const focused = wrapper.findAll('.quote-focus')
    expect(focused.length).toBe(1)
    expect(focused[0].text()).toContain('使用 Java 开发订单系统')
  })

  it('时效条目的年份在 ask 文案里（hint 恒为 ev_code 列表，2026-12-14 仲裁）', async () => {
    const report = makeReport({ gaps: makeGaps() })
    const wrapper = await mountReport(report)

    // evidence_hint 不再有数字形状——年份由后端 ask 承载，原样展示：
    expect(wrapper.text()).toContain('熟悉 Scala 的证据停在 2019 年')
    // 且 hint 里的 E02 照常渲染为可点引用：
    const evChip = wrapper.findAll('.gap-top .gap-ev').find(w => w.text() === 'E02')
    expect(evChip).toBeTruthy()
  })
})
