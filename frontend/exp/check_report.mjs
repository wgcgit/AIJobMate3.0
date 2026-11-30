/** 单看报告页：某个 report_id 的页面渲染成什么样 */
import { chromium } from 'playwright'

const BASE = process.env.UI_BASE || 'http://localhost:3100'
const API = process.env.UI_API || 'http://127.0.0.1:8010'
const RID = process.env.RID || '12'

const browser = await chromium.launch({ channel: 'msedge', headless: true })
const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
const page = await ctx.newPage()
const errs = []
page.on('console', m => { if (m.type() === 'error') errs.push(m.text()) })
page.on('pageerror', e => errs.push('pageerror: ' + e.message))

await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
const inputs = page.locator('input')
await inputs.nth(0).fill('admin')
await inputs.nth(1).fill('LocalDev_2026!')
await page.click('button:has-text("登录")')
await page.waitForURL(u => !u.pathname.includes('/login'), { timeout: 15000 })

await page.goto(`${BASE}/report/${RID}`, { waitUntil: 'networkidle' })
await page.waitForTimeout(2000)
const body = await page.textContent('body')
console.log('URL:', page.url())
console.log('--- 正文（前 1200 字）---')
console.log((body || '').replace(/\s+/g, ' ').slice(0, 1200))
console.log('\n--- 控制台报错 ---')
console.log(errs.length ? errs.join('\n') : '无')
await browser.close()
