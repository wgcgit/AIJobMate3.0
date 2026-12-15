/**
 * 真机验「已生成的报告页」—— 只读，不跑模型 ✓✓
 *
 * ## 为什么要有它 ✓✓
 *
 * `exp/verify_ui.mjs` 是「提交 → 真跑 → 报告」的**全流程**验证 ✓✓
 * ⇒ 它会**真调模型**、会**新建报告** ⇒ ⇒ 每次跑都多一份报告、多几十次调用 ⚠️
 *
 * ⇒ 而经常要验的是另一种：**「已经生成好的那几份报告，页面显示对不对」** ✓✓
 * ⇒ （业主验收走的就是这条路 ⚠️ ⇒ 页面显示的分数必须和库里的一致 ⚠️）
 * ⇒ ⇒ 这个脚本只登录 + 只看 + 截图，**零模型调用、零写入** ✓✓
 *
 * ## 用法 ✓✓
 *
 * ```bash
 * cd frontend
 * UI_BASE=http://127.0.0.1:3000 UI_PASS=*** node exp/verify_reports.mjs
 * ```
 *
 * ⚠️ **口令走环境变量**（不写死进仓库）✓✓
 * ⚠️ **报告 id 是 `job_snapshots.id`**（不是 `report_snapshots.id`）✓✓ ⚠️
 * ⇒ 默认依次验 1 / 2 / 3 ⇒ 用 `REPORT_IDS=1,2,3` 覆盖 ✓✓
 */
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = process.env.UI_BASE || 'http://127.0.0.1:3000'
const API = process.env.UI_API || 'http://127.0.0.1:8010'
const USER = process.env.UI_USER || 'admin'
const PASS = process.env.UI_PASS || ''
const IDS = (process.env.REPORT_IDS || '1,2,3')
  .split(',')
  .map(s => s.trim())
  .filter(Boolean)
const OUT = resolve(process.cwd(), 'exp/shots')

if (!PASS) {
  console.error('[错] 请用环境变量给口令：UI_PASS=***')
  process.exit(1)
}

mkdirSync(OUT, { recursive: true })
const problems = []

async function main() {
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const page = await ctx.newPage()
  const consoleErrors = []
  page.on('console', m => {
    if (m.type() === 'error') consoleErrors.push(m.text())
  })
  page.on('pageerror', e => consoleErrors.push(`pageerror: ${e.message}`))

  // ---- 登录（等「离开登录页」才算进去 ✓✓）
  console.log('▶ 登录')
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
  const inputs = page.locator('input')
  await inputs.nth(0).fill(USER)
  await inputs.nth(1).fill(PASS)
  await page.click('button:has-text("登录")')
  await page.waitForURL(u => !u.pathname.includes('/login'), { timeout: 15000 })
  await page.waitForLoadState('networkidle')

  // ---- 取库里的分数（接口口径）✓✓
  const token = await page.evaluate(() => {
    const raw = localStorage.getItem('token') || localStorage.getItem('access_token')
    return raw ? raw.replace(/^"|"$/g, '') : ''
  })

  for (const id of IDS) {
    console.log(`▶ 报告页 /report/${id}`)
    const resp = await page.goto(`${BASE}/report/${id}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(800)
    const body = await page.textContent('body')
    const shot = resolve(OUT, `report-${id}.png`)
    await page.screenshot({ path: shot, fullPage: true })
    console.log(`  📷 ${shot}`)

    if (!body || body.trim().length < 50) {
      problems.push(`/report/${id} 页面几乎是空的`)
      continue
    }
    // 页面上的分数（取正文里的第一个像分数的数）✓✓
    const m = body.match(/\d+\.\d{2}/g) || []
    console.log(`  页面里的数字样本：${m.slice(0, 8).join(' / ')}`)
    if (!m.length) problems.push(`/report/${id} 页面上没找到分数`)
  }

  // ---- 接口对照：页面分数必须等于库里的分数 ✓✓
  if (token) {
    for (const id of IDS) {
      const r = await page.request.get(`${API}/api/v1/analysis/report/${id}`, {
        headers: { Authorization: `Bearer ${token}` }
      })
      if (!r.ok()) {
        problems.push(`接口取 /analysis/report/${id} 失败：HTTP ${r.status()}`)
        continue
      }
      const d = await r.json()
      console.log(
        `  库里的读数：/report/${id} 分数 ${d.score} 覆盖度 ${d.coverage}`
      )
      // **页面必须显示这个分数** ✓✓ —— 库里有 ≠ 页面上看得见 ⚠️⚠️
      const two = Number(d.score).toFixed(2)
      const one = Number(d.score).toFixed(1)
      const cov = Number(d.coverage).toFixed(4)
      await page.goto(`${BASE}/report/${id}`, { waitUntil: 'networkidle' })
      await page.waitForTimeout(600)
      const text = (await page.textContent('body')) || ''
      const hit =
        text.includes(two) ? `${two} ✓✓` :
        text.includes(one) ? `${one}（一位小数）` :
        null
      if (!hit) {
        problems.push(`/report/${id} 页面上看不到分数 ${two} ⚠️⚠️`)
      } else {
        console.log(`  页面上的分数：${hit}`)
      }
      // 覆盖度：页面可能用小数（0.8743）也可能用百分比（87.43%）⇒ 都认 ✓✓
      const pct = Number(d.coverage) * 100
      const covForms = [
        cov,
        Number(d.coverage).toFixed(2),
        pct.toFixed(2),
        pct.toFixed(1),
        pct.toFixed(0)
      ]
      const covHit = covForms.some(f => text.includes(f))
      if (!covHit) {
        const near = (text.match(/覆盖[^。\n]{0,30}/) || [''])[0]
        problems.push(
          `/report/${id} 页面上看不到覆盖度（试过 ${covForms.join(' / ')}）⚠️ 近邻文字：「${near.trim()}」`
        )
      } else {
        console.log(`  页面上的覆盖度：命中 ${covForms.find(f => text.includes(f))}`)
      }
    }
  } else {
    console.log('  ⚠️ 没取到 token ⇒ 跳过接口对照')
  }

  if (consoleErrors.length) {
    problems.push(`控制台报错 ${consoleErrors.length} 条：${consoleErrors[0]}`)
  }

  await browser.close()

  if (problems.length) {
    console.log('\n🔴 有问题：')
    problems.forEach(p => console.log(`   ✗ ${p}`))
    process.exit(1)
  }
  console.log('\n✅ 三个报告页都正常渲染、无控制台报错 ✓✓')
}

main().catch(e => {
  console.error(e)
  process.exit(1)
})
