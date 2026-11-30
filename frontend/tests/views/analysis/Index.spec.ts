import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import Index from '@/views/analysis/Index.vue'

vi.mock('@/api/analysis', () => ({
  createAnalysis: vi.fn(),
  getProgress: vi.fn(),
  getReport: vi.fn(),
  adjustWeight: vi.fn(),
  submitFeedback: vi.fn()
}))

vi.mock('@/api/client', () => ({
  default: { get: vi.fn().mockResolvedValue([]) }
}))

const mockMessage = {
  success: vi.fn(),
  error: vi.fn(),
  info: vi.fn(),
  warning: vi.fn()
}

vi.mock('naive-ui', async () => {
  const actual = await vi.importActual<any>('naive-ui')
  return { ...actual, useMessage: () => mockMessage }
})

const mockRouter = { push: vi.fn() }

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: {}, query: {} }),
  useRouter: () => mockRouter
}))

const stubs = {
  NAlert: { template: '<div class="n-alert"><slot /></div>' },
  NButton: { template: '<button :disabled="disabled"><slot /></button>', props: ['disabled', 'loading'] },
  NCard: { props: ['title'], template: '<div class="n-card"><span class="card-title">{{ title }}</span><slot name="header-extra" /><slot /></div>' },
  NInput: { template: '<textarea />', props: ['value', 'maxlength'] },
  NSpace: { template: '<div><slot /></div>' },
  NModal: { template: '<div class="n-modal"><slot /><slot name="action" /></div>' },
  NList: { template: '<div><slot /></div>' },
  NListItem: { template: '<div><slot /></div>' },
  NThing: { template: '<div><slot name="title" /><slot name="description" /></div>' },
  NIcon: { template: '<i><slot /></i>' }
}

/** 一段够长的 JD（PRD 要求不少于 100 字） */
const LONG_JD = '负责后端服务的设计与开发，要求熟悉 Java、Spring Boot、MySQL、Redis，' +
  '熟悉分布式系统与微服务架构，具备高并发场景下的性能优化经验，' +
  '本科及以上学历，三年以上相关工作经验，有团队协作与跨部门沟通能力者优先。'

async function mountIndex() {
  const { useDraftStore } = await import('@/stores/draft')
  const draft = useDraftStore()
  draft.jobContent = ''
  draft.resumeContent = ''

  const wrapper = mount(Index, {
    global: { stubs }
  })
  await new Promise(r => setTimeout(r, 0))
  return wrapper
}

describe('提交页输入规格', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  it('JD 与简历都为空时不应能提交', async () => {
    const wrapper = await mountIndex()
    const btn = wrapper.findAll('button').find(b => b.text().includes('开始评分'))
    expect(btn?.attributes('disabled')).toBeDefined()
  })

  it('JD 少于 100 字时应给出提示且不能提交', async () => {
    const wrapper = await mountIndex()
    const vm = wrapper.vm as any
    vm.jobContent = 'Java 后端开发'
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).toContain('JD 不少于 100 字')
    const btn = wrapper.findAll('button').find(b => b.text().includes('开始评分'))
    expect(btn?.attributes('disabled')).toBeDefined()
  })

  it('JD 与简历都足够时才能提交', async () => {
    const wrapper = await mountIndex()
    const vm = wrapper.vm as any
    vm.jobContent = LONG_JD
    vm.resumeContent = '五年 Java 后端开发经验，负责过订单系统。'
    await wrapper.vm.$nextTick()

    const btn = wrapper.findAll('button').find(b => b.text().includes('开始评分'))
    expect(btn?.attributes('disabled')).toBeUndefined()
  })
})

describe('提交页行为', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  it('未命中重跑窗口时应该跳到进度页', async () => {
    const { createAnalysis } = await import('@/api/analysis')
    ;(createAnalysis as any).mockResolvedValue({
      job_id: 42,
      idempotent_key: 'abc123',
      cached: false,
      status: '排队中',
      rerun_remaining_seconds: null
    })

    const wrapper = await mountIndex()
    const vm = wrapper.vm as any
    vm.jobContent = LONG_JD
    vm.resumeContent = '五年 Java 后端开发经验。'
    await wrapper.vm.$nextTick()

    await vm.handleAnalyze()

    expect(mockRouter.push).toHaveBeenCalledWith({
      path: '/report/42/process',
      query: { key: 'abc123' }
    })
  })

  it('命中重跑窗口时应该直接跳报告页，不重新计费', async () => {
    const { createAnalysis } = await import('@/api/analysis')
    ;(createAnalysis as any).mockResolvedValue({
      job_id: 42,
      idempotent_key: 'abc123',
      cached: true,
      status: '完成',
      rerun_remaining_seconds: 3600
    })

    const wrapper = await mountIndex()
    const vm = wrapper.vm as any
    vm.jobContent = LONG_JD
    vm.resumeContent = '五年 Java 后端开发经验。'
    await wrapper.vm.$nextTick()

    await vm.handleAnalyze()

    expect(mockRouter.push).toHaveBeenCalledWith({ path: '/report/42' })
    expect(mockMessage.info).toHaveBeenCalled()
  })

  it('提交失败时应提示错误', async () => {
    const { createAnalysis } = await import('@/api/analysis')
    ;(createAnalysis as any).mockRejectedValue({ detail: '服务暂不可用' })

    const wrapper = await mountIndex()
    const vm = wrapper.vm as any
    vm.jobContent = LONG_JD
    vm.resumeContent = '五年 Java 后端开发经验。'
    await wrapper.vm.$nextTick()

    await vm.handleAnalyze()

    expect(mockMessage.error).toHaveBeenCalledWith('服务暂不可用')
  })
})
