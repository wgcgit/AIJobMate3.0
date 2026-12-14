import { expect, test, type Page } from '@playwright/test'
import { collectConsoleErrors, expectNoConsoleErrors, login, readSeed } from './helpers'

/**
 * 低覆盖**提示**的真浏览器验收 ✓ ✓（2026-12-15，PRD §聚合与护栏第 2 条乙版）
 *
 * ## 为什么必须真浏览器 ✓ ✓
 *
 * ⚠️ **jsdom 测不出「生效了但看不见」** ✓ ✗ —— 这正是本项目的硬规矩 ✓ ✓
 * → vitest 里那条 `toContain('评分仅供参考')` **假绿**也不假绿都说明不了问题 ✓ ✗
 * → 「这句文案用户到底看不看得见」**只有真浏览器说了算** ✓ ✓
 *
 * ## 为什么用路由拦截而不是改种子数据 ✓ ✓
 *
 * ⚠️ 种子那份报告的覆盖度是 **0.81** ⇒ 落在提示区间（0.40–0.60）**之外** ✓ ✗
 * → 改种子数据去凑覆盖度 = **为了测试改产品数据** ✓ ✗ ⇒ 不好 ✓ ✓
 * → 拦截接口 = **只改这一个响应**，其余全是真链路 ✓ ✓。
 *
 * ## 这条 spec 验什么 ✓ ✓
 *
 * ① 覆盖度 0.50 + `low_coverage=true` ⇒ 页面**看得见**「评分仅供参考」✓ ✓；
 * ② 覆盖度 0.86（提示区间外）⇒ 页面**看不见**那句 ✓ ✓；
 * ③ 覆盖度 0.30 + `coverage_insufficient=true` ⇒ 只说「只给证据矩阵」，
 *    **不**说「评分仅供参考」（两个标志互斥）✓ ✓；
 * ④ 控制台干净 ✓ ✓。
 */

const REPORT_API = '**/api/v1/analysis/report/**'

interface FakeReport {
  coverage: number
  low_coverage: boolean
  coverage_insufficient: boolean
  score: number | null
}

/** 造一份最小可渲染的报告响应 ✓ ✓（只给结论条要用的字段）✓ ✓ */
function fakeReport(o: FakeReport) {
  return {
    report_id: 1,
    job_id: 1,
    status: '完成',
    score: o.score,
    score_range: null,
    coverage: o.coverage,
    band: null,
    band_enabled: false,
    gate_conclusion: null,
    gate_summary: {},
    gate_items: [],
    judgements: [],
    highlights: [],
    gaps: null,
    stability: null,
    high_cost: false,
    degraded: false,
    coverage_insufficient: o.coverage_insufficient,
    low_coverage: o.low_coverage,
    unparsed_note: null,
    notes: [],
    stage_timings: {},
    created_at: '2026-12-15T00:00:00',
  }
}

async function openReportWith(page: Page, o: FakeReport) {
  await login(page, readSeed())
  await page.route(REPORT_API, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(fakeReport(o)),
    }),
  )
  await page.goto(`/report/${readSeed().job_id}`)
  await page.waitForLoadState('networkidle')
}

test.describe('低覆盖提示（PRD 乙版）', () => {
  test('覆盖度 0.50：出分，但看得见「评分仅供参考」', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    await openReportWith(page, {
      coverage: 0.5,
      low_coverage: true,
      coverage_insufficient: false,
      score: 42,
    })

    await expect(page.getByText('评分仅供参考')).toBeVisible()
    await expect(page.getByText('证据覆盖 50%')).toBeVisible()
    expectNoConsoleErrors(errors)
  })

  test('覆盖度 0.86：没有那句提示', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    await openReportWith(page, {
      coverage: 0.86,
      low_coverage: false,
      coverage_insufficient: false,
      score: 62,
    })

    await expect(page.getByText('评分仅供参考')).toHaveCount(0)
    expectNoConsoleErrors(errors)
  })

  test('覆盖度 0.30（护栏以下）：只说「只给证据矩阵」，不说「仅供参考」', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    await openReportWith(page, {
      coverage: 0.3,
      low_coverage: false,
      coverage_insufficient: true,
      score: null,
    })

    await expect(page.getByText('只给证据矩阵')).toBeVisible()
    await expect(page.getByText('评分仅供参考')).toHaveCount(0)
    expectNoConsoleErrors(errors)
  })
})
