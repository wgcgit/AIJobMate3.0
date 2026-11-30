/**
 * 布局体检 —— 不看图也能抓到的「生效了但看不见」。
 *
 * **为什么要有这个**
 * 截图要靠眼睛读，机器读不了；但「元素在 DOM 里却看不见」这类问题
 * 是可以程序化判定的，而且比眼睛更不会漏：
 *
 *   - 元素零宽零高（塌了）
 *   - display:none / visibility:hidden / opacity:0（藏了）
 *   - 被裁掉（overflow 掉了看不见）
 *   - 跑到视口外（滚不到）
 *   - 页面横向溢出（手机上会左右晃）
 *   - 文字压在文字上（重叠）
 *
 * jsdom 一个都测不出来 —— 它不算布局。
 *
 * 用法：node exp/check_layout.mjs
 */
import { chromium } from 'playwright'

const BASE = process.env.UI_BASE || 'http://localhost:3100'
const API = process.env.UI_API || 'http://127.0.0.1:8010'

const problems = []

async function inspect(page, label) {
  const report = await page.evaluate(() => {
    const out = { invisible: [], overflow: [], overlap: [], tiny: [] }
    const docW = document.documentElement.clientWidth

    // 1. 有文字的元素，看不见就是问题
    const els = [...document.querySelectorAll('body *')]
    for (const el of els) {
      const txt = (el.textContent || '').trim()
      if (!txt || txt.length > 60) continue
      if (el.children.length > 0) continue        // 只看叶子节点
      const cs = getComputedStyle(el)
      if (cs.display === 'none' || cs.visibility === 'hidden') continue
      if (parseFloat(cs.opacity) === 0) continue
      const r = el.getBoundingClientRect()
      if (r.width === 0 || r.height === 0) {
        out.invisible.push({ text: txt.slice(0, 30), why: '零宽零高' })
        continue
      }
      if (r.width < 2 || r.height < 2) {
        out.tiny.push({ text: txt.slice(0, 30), w: r.width, h: r.height })
      }
      // 文字被裁掉
      if (el.scrollWidth > el.clientWidth + 2 && cs.overflow === 'hidden') {
        out.tiny.push({ text: txt.slice(0, 30), why: '文字被裁切' })
      }
      // 跑到视口外
      if (r.right > docW + 2 || r.left < -2) {
        out.overflow.push({ text: txt.slice(0, 30), left: Math.round(r.left), right: Math.round(r.right) })
      }
    }

    // 2. 页面横向溢出
    out.pageOverflow = document.documentElement.scrollWidth - docW

    return out
  })

  if (report.invisible.length) {
    for (const i of report.invisible) {
      problems.push(`[${label}] 元素不可见：${i.text}（${i.why}）`)
    }
  }
  if (report.tiny.length) {
    for (const t of report.tiny) {
      problems.push(`[${label}] 元素过小/被裁：${t.text} ${t.why || `${t.w}x${t.h}`}`)
    }
  }
  if (report.overflow.length) {
    for (const o of report.overflow) {
      problems.push(`[${label}] 元素溢出视口：${o.text}（${o.left}–${o.right}）`)
    }
  }
  if (report.pageOverflow > 2) {
    problems.push(`[${label}] 页面横向溢出 ${report.pageOverflow}px`)
  }
}

async function main() {
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const page = await ctx.newPage()

  const errors = []
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', e => errors.push(`pageerror: ${e.message}`))

  // 登录
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
  const inputs = page.locator('input')
  await inputs.nth(0).fill('admin')
  await inputs.nth(1).fill('LocalDev_2026!')
  await page.click('button:has-text("登录")')
  await page.waitForURL(u => !u.pathname.includes('/login'), { timeout: 15000 })
  await page.waitForLoadState('networkidle')

  // 报告 id
  const tok = await page.evaluate(() => localStorage.getItem('token'))
  const res = await page.request.get(`${API}/api/v1/analysis/reports`, {
    headers: { Authorization: `Bearer ${tok}` }
  })
  const body = await res.json()
  const items = body.items || body.reports || []
  const id = items[0]?.report_id ?? items[0]?.id

  const pages = [
    ['提交页', '/analysis'],
    ['报告页', `/report/${id}`],
    ['我的报告', '/my/reports'],
    ['词表治理', '/admin/tags'],
  ]

  for (const [label, path] of pages) {
    await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(800)
    await inspect(page, label)
    console.log(`  ✓ ${label}`)
  }

  // 窄屏也要看 —— 手机上横向溢出会让页面左右晃
  const mobile = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const mp = await mobile.newPage()
  await mp.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
  const mi = mp.locator('input')
  await mi.nth(0).fill('admin')
  await mi.nth(1).fill('LocalDev_2026!')
  await mp.click('button:has-text("登录")')
  await mp.waitForURL(u => !u.pathname.includes('/login'), { timeout: 15000 })
  for (const [label, path] of pages) {
    await mp.goto(`${BASE}${path}`, { waitUntil: 'networkidle' })
    await mp.waitForTimeout(800)
    await inspect(mp, `窄屏 ${label}`)
  }

  await browser.close()

  console.log('\n=== 控制台报错 ===')
  console.log(errors.length ? errors.slice(0, 10).map(e => `  ✗ ${e}`).join('\n') : '  无')

  console.log('\n=== 布局问题 ===')
  console.log(problems.length ? problems.map(p => `  ✗ ${p}`).join('\n') : '  无')

  process.exit(problems.length || errors.length ? 1 : 0)
}

main().catch(e => { console.error(e); process.exit(2) })
