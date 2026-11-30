import { expect, test } from '@playwright/test'
import { collectConsoleErrors, expectNoConsoleErrors, login, readSeed } from './helpers'

/**
 * 八个页面逐个过一遍 ✓ ✓
 *
 * ## 这一档在验什么 ✓ ✓
 *
 * ① **页面能打开** ✓ ✓（路由对、组件没炸 ✓ ✓）；
 * ② **关键文案在** ✓ ✓（不是白屏 ✓ ✓）；
 * ③ **控制台干净** ✓ ✓（jsdom 测不出这一层 ✓ ✓ —— 真机才有 ✓ ✓）。
 *
 * ## 报告页用哪个 id ✓ ✓
 *
 * ⚠️ **用 `job_id`（= job_snapshot_id）** ✓ ✓ —— 后端 `get_report` 按它查 ✓ ✓
 * → **不是 `report_id`** ✓ ✗（那两个是**不同的 id 空间** ✓ ✗）。
 */

/** 八个页面 —— 路由 + 一眼能认出来的文案 ✓ ✓ */
const PAGES = [
  { path: '/login', text: '求职助手', name: '登录页' },
  { path: '/analysis', text: '职位描述', name: '提交页' },
  { path: '/my/jobs', text: '我的JD', name: '我的JD' },
  { path: '/my/resumes', text: '我的简历', name: '我的简历' },
  { path: '/my/reports', text: '我的报告', name: '我的报告' }
] as const

test.describe('八个页面都能打开', () => {
  test('未登录访问受保护页面 → 跳登录页', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    await page.goto('/analysis')
    await page.waitForURL(/\/login/, { timeout: 15_000 })
    await expect(page.getByText('求职助手')).toBeVisible()
    expectNoConsoleErrors(errors)
  })

  for (const p of PAGES) {
    test(`${p.name}：能打开、文案在、控制台干净`, async ({ page }) => {
      const errors = collectConsoleErrors(page)

      if (p.path !== '/login') {
        await login(page, readSeed())
        await page.goto(p.path)
      } else {
        await page.goto(p.path)
      }
      await page.waitForLoadState('networkidle')

      await expect(page.getByText(p.text).first()).toBeVisible()
      expectNoConsoleErrors(errors)
    })
  }

  test('词表治理页：能打开（要 admin 权限）', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)
    await page.goto('/admin/tags')
    await page.waitForLoadState('networkidle')

    // ⚠️ **断言没被踢走** ✓ ✓ —— 非 admin 会被路由守卫送回 `/` ✓ ✓
    // → 只看「页面画出来了」不够 ✓ ✗ → **得看 URL 还在原地** ✓ ✓
    await expect(page).toHaveURL(/\/admin\/tags/)
    // ⚠️ **naive-ui 的 tab 不是 `role=tab`** ✓ ✓ —— 它渲染成普通 div ✓ ✓
    // → 按 role 找**找不到** ✓ ✗ → 按文字找 ✓ ✓
    await expect(page.getByText('标准标签').first()).toBeVisible()
    await expect(page.getByText('候选池').first()).toBeVisible()
    expectNoConsoleErrors(errors)
  })

  test('报告页：四块结构都在', async ({ page }) => {
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)
    await page.goto(`/report/${seed.job_id}`)
    await page.waitForLoadState('networkidle')

    // ⚠️ **四块里「硬性条件」「证据矩阵」是无条件的** ✓ ✓
    // → 「亮点」是 `v-if` 的 ✓ ✓（这份数据有 → 有）✓ ✓
    await expect(page.getByText('硬性条件').first()).toBeVisible()
    await expect(page.getByText('证据矩阵').first()).toBeVisible()
    await expect(page.getByText('亮点').first()).toBeVisible()
    expectNoConsoleErrors(errors)
  })
})
