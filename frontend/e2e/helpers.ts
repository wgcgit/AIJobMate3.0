import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, type Page } from '@playwright/test'

/**
 * e2e 共用的几样东西 ✓ ✓
 *
 * ## 选择器从哪来 ✓ ✓
 *
 * ⚠️ **全部照抄 `exp/verify_ui.mjs`** ✓ ✓ —— 那些是**真机上跑通过的选择器** ✓ ✓
 * → 不重新发明 ✓ ✓ → 少踩一类「测试自己写错」的坑 ✓ ✓。
 */

/** 种子数据（`global-setup.ts` 写的）✓ ✓ */
export interface SeedData {
  username: string
  password: string
  user_id: number
  report_id: number
  job_id: number
  score: number
  coverage: number
  // ⚠️ **候选词的 id** ✓ ✓ —— 词表治理的写操作用例要用 ✓ ✓
  candidate_for_approve: number
  candidate_for_reject: number
  candidate_name_for_approve: string
  candidate_name_for_reject: string
}

export function readSeed(): SeedData {
  const file = path.resolve(__dirname, '.seed.json')
  return JSON.parse(readFileSync(file, 'utf8')) as SeedData
}

/**
 * 登录 ✓ ✓
 *
 * ⚠️ **等的是「离开登录页」** ✓ ✓ —— 不是等某个元素出现 ✓ ✓
 * → 元素出现**不代表**登录成功了 ✓ ✗（那只是页面画出来了 ✓ ✗）
 * → 离开 `/login` 才是真的进去了 ✓ ✓。
 */
export async function login(page: Page, seed: SeedData): Promise<void> {
  await page.goto('/login')
  await page.getByPlaceholder('请输入用户名').fill(seed.username)
  await page.getByPlaceholder('请输入密码').fill(seed.password)
  await page.getByRole('button', { name: '登录' }).click()
  await page.waitForURL((u) => !u.pathname.includes('/login'), { timeout: 20_000 })
  await page.waitForLoadState('networkidle')
}

/**
 * 收集控制台报错 ✓ ✓
 *
 * ⚠️ **页面白屏往往就是这里报的错** ✓ ✓ —— 页面看着「空的」✓ ✗
 * → 光断言文案**不够** ✓ ✗ → **控制台干净**也得断言 ✓ ✓。
 *
 * ⚠️ **只收 error** ✓ ✓ —— 警告不算 ✓ ✓（第三方库偶尔会 warn ✓ ✗ → 红了很难看 ✓ ✗）。
 */
export function collectConsoleErrors(page: Page): string[] {
  const errors: string[] = []
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
  return errors
}

/**
 * 断言「控制台干净」✓ ✓
 *
 * ⚠️ **要给出是哪几条** ✓ ✓ —— 只说「有报错」等于没说 ✓ ✗
 * → 排查的人还得自己再跑一遍抓一遍 ✓ ✗ → 白跑一趟 ✓ ✗。
 */
export function expectNoConsoleErrors(errors: string[]): void {
  expect(errors, `页面有控制台报错：\n${errors.slice(0, 10).join('\n')}`).toEqual([])
}
