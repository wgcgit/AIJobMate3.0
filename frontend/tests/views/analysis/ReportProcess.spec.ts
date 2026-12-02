import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import ReportProcess from '@/views/analysis/ReportProcess.vue'

vi.mock('@/api/analysis', () => ({
  getProgress: vi.fn(),
  createAnalysis: vi.fn(),
  getReport: vi.fn(),
  adjustWeight: vi.fn(),
  submitFeedback: vi.fn(),
  retryAnalysis: vi.fn()
}))

const mockRouter = { push: vi.fn(), back: vi.fn() }

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: '7' }, query: { key: 'abc123' } }),
  useRouter: () => mockRouter
}))

/** 可控的 EventSource 替身 */
class FakeEventSource {
  static instances: FakeEventSource[] = []
  onmessage: ((ev: any) => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  constructor(public url: string) {
    FakeEventSource.instances.push(this)
  }
  close() { this.closed = true }
  emit(data: any) {
    this.onmessage?.({ data: JSON.stringify(data) })
  }
  fail() { this.onerror?.() }
}

vi.stubGlobal('EventSource', FakeEventSource)

const stubs = {
  NCard: { props: ['title'], template: '<div class="n-card"><span class="card-title">{{ title }}</span><slot /></div>' },
  NResult: { template: '<div class="n-result"><slot name="footer" /></div>' },
  NProgress: { props: ['percentage', 'indicatorText'], template: '<div class="n-progress">{{ percentage }}</div>' },
  NSteps: { template: '<div class="n-steps" />' },
  NStep: { template: '<div class="n-step" />' },
  NTag: { template: '<span class="n-tag"><slot /></span>' },
  NButton: { template: '<button><slot /></button>' },
  NAlert: { template: '<div class="n-alert"><slot /></div>' },
  NSkeleton: true
}

async function mountProcess() {
  const wrapper = mount(ReportProcess, { global: { stubs } })
  await new Promise(r => setTimeout(r, 0))
  return wrapper
}

describe('进度页', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    FakeEventSource.instances = []
  })

  it('SSE 连接应带上 idempotent_key 与 token', async () => {
    await mountProcess()
    const es = FakeEventSource.instances[0]
    expect(es.url).toContain('idempotent_key=abc123')
    expect(es.url).toContain('token=fake-token')
  })

  it('收到 progress 事件应更新阶段与进度', async () => {
    const wrapper = await mountProcess()
    const es = FakeEventSource.instances[0]

    es.emit({ type: 'progress', stage: 'judging', completed: 3, total: 10, message: '正在核对第 3 项' })
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).toContain('正在核对第 3 项')
    expect(wrapper.find('.n-progress').text()).toBe('30')
  })

  it('收到 done 事件应进入完成态', async () => {
    const wrapper = await mountProcess()
    const es = FakeEventSource.instances[0]

    es.emit({ type: 'done', status: '完成', report_id: 7 })
    await wrapper.vm.$nextTick()

    expect((wrapper.vm as any).state).toBe('done')
    expect(es.closed).toBe(true)
  })

  it('收到 error 事件应进入失败态并带出消息', async () => {
    const wrapper = await mountProcess()
    const es = FakeEventSource.instances[0]

    es.emit({ type: 'error', message: '模型调用超时' })
    await wrapper.vm.$nextTick()

    expect((wrapper.vm as any).state).toBe('error')
    expect(wrapper.text()).toContain('模型调用超时')
  })

  it('SSE 断开应降级为轮询并提示', async () => {
    const { getProgress } = await import('@/api/analysis')
    ;(getProgress as any).mockResolvedValue({
      job_id: 7, status: '完成', completed: 1, total: 1, stage: 'aggregating', message: '结论已生成'
    })

    const wrapper = await mountProcess()
    const es = FakeEventSource.instances[0]
    es.fail()
    await wrapper.vm.$nextTick()

    expect((wrapper.vm as any).fellBack).toBe(true)
    expect(wrapper.text()).toContain('已改用轮询')
  })

  it('超时失败应带出错误码', async () => {
    const wrapper = await mountProcess()
    const es = FakeEventSource.instances[0]

    es.emit({ type: 'error', message: '端到端超时', code: 'E_TIMEOUT' })
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).toContain('E_TIMEOUT')
  })

  it('点重试应调重试接口并回到运行态', async () => {
    /** ⚠️ **变异复现** ✓ —— 把重试改回「router.back()」，这里就红 ✓ */
    const { retryAnalysis } = await import('@/api/analysis')
    ;(retryAnalysis as any).mockResolvedValue({
      job_id: 7, idempotent_key: 'abc123', cached: false, status: '排队中'
    })

    const wrapper = await mountProcess()
    const es = FakeEventSource.instances[0]
    es.emit({ type: 'error', message: '端到端超时', code: 'E_TIMEOUT' })
    await wrapper.vm.$nextTick()
    expect((wrapper.vm as any).state).toBe('error')

    await (wrapper.vm as any).retry()
    await wrapper.vm.$nextTick()

    expect(retryAnalysis).toHaveBeenCalledWith('abc123')
    expect((wrapper.vm as any).state).toBe('running')
    expect((wrapper.vm as any).errorCode).toBe('')
    // 重试后要重新订阅进度 ✓
    expect(FakeEventSource.instances.length).toBe(2)
  })

  it('重试失败要如实说，不能装作成功', async () => {
    const { retryAnalysis } = await import('@/api/analysis')
    ;(retryAnalysis as any).mockRejectedValue({ detail: '重试次数已达上限（3 次），请返回重新提交' })

    const wrapper = await mountProcess()
    const es = FakeEventSource.instances[0]
    es.emit({ type: 'error', message: '端到端超时', code: 'E_TIMEOUT' })
    await wrapper.vm.$nextTick()

    await (wrapper.vm as any).retry()
    await wrapper.vm.$nextTick()

    expect((wrapper.vm as any).state).toBe('error')
    expect(wrapper.text()).toContain('重试次数已达上限')
  })
})
