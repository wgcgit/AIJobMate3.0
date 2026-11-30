/**
 * 真机验页面 —— 用本机 Edge 打开 V3.1 前端，把关键页面截下来。
 *
 * **为什么不用 vitest 里的 jsdom**
 * jsdom 没有布局、没有字体、没有 CSS 渲染。
 * 「块没对齐」「文字被截断」「颜色太浅看不见」「按钮叠在一起」这类问题，
 * jsdom 一个都测不出来 —— 它只看得见 DOM 节点在不在。
 * 视觉反馈类的问题必须真机看。
 *
 * 用法：node exp/verify_ui.mjs
 */
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = process.env.UI_BASE || 'http://localhost:3100'
const API = process.env.UI_API || 'http://127.0.0.1:8010'
const USER = process.env.UI_USER || 'admin'
const PASS = process.env.UI_PASS || 'LocalDev_2026!'
const OUT = resolve(process.cwd(), 'exp/shots')

mkdirSync(OUT, { recursive: true })

const problems = []

async function shoot(page, name) {
  await page.screenshot({ path: resolve(OUT, `${name}.png`), fullPage: true })
  console.log(`  📷 ${name}.png`)
}

async function main() {
  const browser = await chromium.launch({
    channel: 'msedge',
    headless: true
  })
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const page = await ctx.newPage()

  // 收集控制台报错 —— 页面白屏往往就是这里报的错
  const consoleErrors = []
  page.on('console', m => {
    if (m.type() === 'error') consoleErrors.push(m.text())
  })
  page.on('pageerror', e => consoleErrors.push(`pageerror: ${e.message}`))

  // ---- 1. 登录页
  console.log('▶ 登录页')
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
  await shoot(page, '01-login')
  const loginText = await page.textContent('body')
  if (!loginText || !loginText.includes('登录')) {
    problems.push('登录页没有出现「登录」字样')
  }

  // ---- 2. 登录
  console.log('▶ 登录')
  const inputs = page.locator('input')
  await inputs.nth(0).fill(USER)
  await inputs.nth(1).fill(PASS)
  await page.click('button:has-text("登录")')
  await page.waitForURL(u => !u.pathname.includes('/login'), { timeout: 15000 })
  await page.waitForLoadState('networkidle')
  await shoot(page, '02-after-login')
  console.log(`  → ${page.url()}`)

  // ---- 3. 提交页
  console.log('▶ 提交页')
  await page.goto(`${BASE}/analysis`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(600)
  await shoot(page, '03-submit')

  const areas = page.locator('textarea')
  const areaCount = await areas.count()
  if (areaCount < 2) {
    problems.push(`提交页只找到 ${areaCount} 个输入框，应有 2 个（JD / 简历）`)
  }

  // ---- 4. 报告页
  console.log('▶ 报告页')
  const listRes = await page.request.get(`${API}/api/v1/analysis/reports`, {
    headers: { Authorization: `Bearer ${await tokenOf(page)}` }
  })
  let reportId = null
  if (listRes.ok()) {
    const body = await listRes.json()
    const items = body.items || body.reports || []
    if (items.length) reportId = items[0].report_id ?? items[0].id
  }
  if (!reportId) {
    problems.push('没取到任何报告，无法验证报告页')
  } else {
    await page.goto(`${BASE}/report/${reportId}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(900)
    await shoot(page, '04-report')

    const body = await page.textContent('body')
    const required = ['硬性条件', '证据矩阵', '亮点']
    for (const kw of required) {
      if (!body || !body.includes(kw)) {
        problems.push(`报告页缺少「${kw}」这一块`)
      }
    }
    // 门槛「未提及」不能写成「不可投」
    const gateSummary = await page.textContent('body')
    if (gateSummary && gateSummary.includes('不可投')) {
      console.log('  · 报告里出现了「不可投」，检查是否确实是门槛不通过')
    }
  }

  // ---- 5. 我的报告 / 词表治理
  console.log('▶ 我的报告')
  await page.goto(`${BASE}/my/reports`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(600)
  await shoot(page, '05-my-reports')

  console.log('▶ 词表治理')
  await page.goto(`${BASE}/admin/tags`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(900)
  await shoot(page, '06-admin-tags')

  // ---- 收尾
  await browser.close()

  console.log('\n=== 控制台报错 ===')
  if (consoleErrors.length === 0) {
    console.log('  无')
  } else {
    for (const e of consoleErrors.slice(0, 15)) console.log(`  ✗ ${e}`)
  }

  console.log('\n=== 观察到的问题 ===')
  if (problems.length === 0) {
    console.log('  无')
  } else {
    for (const p of problems) console.log(`  ✗ ${p}`)
  }

  process.exit(problems.length || consoleErrors.length ? 1 : 0)
}

async function tokenOf(page) {
  return page.evaluate(() => localStorage.getItem('token') || '')
}

main().catch(e => {
  console.error(e)
  process.exit(2)
})
