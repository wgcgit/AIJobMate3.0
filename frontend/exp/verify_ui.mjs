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

// 真跑评分用的输入 —— 每次带个时间戳，避开 24 小时重跑窗口
const STAMP = Date.now().toString(36).slice(-4)

const LIVE_JD = `高级后端工程师（交易系统）·${STAMP}

岗位职责：
- 主导订单系统的后端架构设计与开发
- 负责核心链路的性能优化与稳定性建设
- 设计并落地 MySQL 数据库模型与索引方案

任职要求：
- 精通 Java，使用 Spring Boot / Spring Cloud 构建服务
- 熟悉 MySQL 数据库设计与性能优化，具备慢查询治理经验
- 熟悉 Redis 缓存设计，了解分布式锁
- 3 年以上互联网后端开发经验
- 本科及以上学历，计算机相关专业

加分项：
- 有高并发、秒杀场景经验者优先
- 熟悉 Kafka 消息队列
`

const LIVE_RESUME = `张工
高级后端工程师 | 6 年经验
手机 138-0000-0000 | 邮箱 zhang@example.com

工作经历

2023.06 - 至今  某电商平台  高级后端工程师
- 主导订单系统的后端开发，使用 Java 与 Spring Boot 搭建下单链路，
  日订单量 200 万，接口 P99 从 800ms 优化到 120ms
- 负责 MySQL 分库分表改造，慢查询从 1.2 万条降到 30 条
- 引入 Redis 缓存与分布式锁，大促期间库存超卖问题解决

2020.07 - 2023.05  某科技公司  后端工程师
- 参与订单中台开发，负责接口编写与联调
- 使用 MySQL 进行数据建模，编写复杂 SQL 报表

教育背景
2016.09 - 2020.06  XX 大学  软件工程  本科

技能
Java、Spring Boot、MySQL、Redis、Git
`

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

  // ---- 4. 真跑一次评分（要能连上真模型）
  // 这一步是「代码在真机上跑不跑得通」的最终检验：
  // 提交 → SSE 进度 → 报告，全程真模型。
  // 只看已有报告是不够的 —— 那条路不经过结构化与证据抽取。
  //
  // reportId 在这里先声明 —— 真跑这一段会写它，
  // 下面第 5 段也会用。声明写在前面，两段共用同一个变量。
  let reportId = null

  if (process.env.UI_LIVE === '1') {
    console.log('▶ 真跑一次评分（真模型）')
    const jd = LIVE_JD
    const resume = LIVE_RESUME
    await page.goto(`${BASE}/analysis`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(500)
    const areas = page.locator('textarea')
    await areas.nth(0).fill(jd)
    await areas.nth(1).fill(resume)
    await page.click('button:has-text("开始评分")')
    // 进进度页
    try {
      await page.waitForURL(/\/process/, { timeout: 20000 })
      console.log('  → 进到进度页')
      await page.waitForTimeout(2500)
      await shoot(page, '03b-progress')
    } catch {
      problems.push('点了「开始评分」但没进进度页')
    }
    // 等分析完成 —— 真模型要几十秒。
    // 完成后**不会自动跳报告页**，进度页给一个「查看报告」按钮（这是设计如此，
    // 让用户先看到「完成/降级完成」的状态和结论摘要）。
    // 所以这里等按钮出现，然后点它 —— 不是等 URL 变。
    try {
      await page.waitForSelector('button:has-text("查看报告")', { timeout: 180000 })
      console.log('  → 评分完成，进度页出现「查看报告」')
      await page.waitForTimeout(400)
      await shoot(page, '03b-progress')
      await page.click('button:has-text("查看报告")')
      await page.waitForURL(/\/report\/\d+/, { timeout: 20000 })
      console.log('  → 报告页出来了')
      await page.waitForTimeout(1500)
      await shoot(page, '04b-live-report')
      reportId = page.url().match(/\/report\/(\d+)/)?.[1] ?? null
      if (!reportId) problems.push('报告页 URL 里没有报告 id')
    } catch {
      const body = await page.textContent('body')
      problems.push(`分析没跑完就超时了。页面内容：${(body || '').slice(0, 300)}`)
      await shoot(page, '04b-live-timeout')
    }
  }

  // ---- 5. 报告页
  console.log('▶ 报告页')
  const listRes = await page.request.get(`${API}/api/v1/analysis/reports`, {
    headers: { Authorization: `Bearer ${await tokenOf(page)}` }
  })
  if (listRes.ok()) {
    const body = await listRes.json()
    const items = body.items || body.reports || []
    if (items.length && !reportId) reportId = items[0].report_id ?? items[0].id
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
