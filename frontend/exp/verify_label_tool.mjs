/**
 * 真机验「锚定集标注工具」—— 单文件 HTML，双击就开的那种。
 *
 * **为什么要真机看**：jsdom 没有布局、没有字体、没有 CSS 渲染。
 * 「左右两栏没并排」「下拉框被挤没了」「文字看不见」这类问题，
 * jsdom 一个都测不出来 —— 视觉反馈类的问题必须真机看。
 *
 * 用法：node exp/verify_label_tool.mjs
 */
import { chromium } from 'playwright'
import { mkdirSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const TOOL = resolve(
  process.cwd(),
  '../backend/exp/label_tool/anchor50.html')
const OUT = resolve(process.cwd(), 'exp/shots')
mkdirSync(OUT, { recursive: true })

const browser = await chromium.launch({ channel: 'msedge' })
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } })
const errors = []
page.on('pageerror', (e) => errors.push(String(e)))
page.on('console', (m) => {
  if (m.type() === 'error') errors.push(m.text())
})

await page.goto(pathToFileURL(TOOL).href)
await page.waitForTimeout(400)

// ---- 1. 首屏：三栏都在吗 ✓ ✓
const jd = await page.locator('#jd').innerText()
const cv = await page.locator('#cv').innerText()
const cnt = await page.locator('#cnt').innerText()
console.log('标题计数:', cnt)
console.log('JD 首行:', jd.split('\n')[0])
console.log('简历首行:', cv.split('\n')[0])

// ---- 2. 切到走查模式，逐条判定要展开 ✓ ✓
await page.check('#review')
await page.waitForTimeout(200)
const rowCount = await page.locator('#rows .req').count()
console.log('走查模式下的逐条数:', rowCount)

// ---- 3. 标一组档位，看状态与落库 ✓ ✓
await page.selectOption('#band', '优秀')
await page.fill('#why', '核心栈逐条命中')
await page.waitForTimeout(200)
const saved = await page.evaluate(() =>
  localStorage.getItem('aijm_anchor50_labels_v1'))
console.log('localStorage 落库:', saved ? '有 ✓' : '没有 ✗')
console.log('已标计数:', await page.locator('#cnt').innerText())

// ---- 4. 切组 ⇒ 上一组的标注要还在 ✓ ✓
await page.selectOption('#picker', '1')
await page.waitForTimeout(200)
const band2 = await page.locator('#band').inputValue()
console.log('切到第 2 组时的档位:', band2 || '(空 ✓ 正常)')
await page.selectOption('#picker', '0')
await page.waitForTimeout(200)
console.log('切回第 1 组时的档位:', await page.locator('#band').inputValue())

// ---- 5. 三栏真的并排吗（不许叠在一起）✓ ✓
const boxes = await page.evaluate(() => {
  const pick = (sel) => {
    const el = document.querySelector(sel)
    const r = el.getBoundingClientRect()
    return { x: Math.round(r.x), y: Math.round(r.y),
             w: Math.round(r.width), h: Math.round(r.height) }
  }
  return {
    jd: pick('#jd'), cv: pick('#cv'),
    band: pick('#band'), rows: pick('#rows'),
    vw: window.innerWidth,
  }
})
console.log('三栏位置:', JSON.stringify(boxes))
const sideBySide = boxes.jd.x + boxes.jd.w <= boxes.cv.x + 2 &&
                   boxes.cv.x + boxes.cv.w <= boxes.band.x + 2
console.log('JD / 简历 / 标注 三栏并排:', sideBySide ? '是 ✓' : '否 ✗')
console.log('三栏不重叠:', (boxes.jd.x + boxes.jd.w <= boxes.cv.x + 2) ? '是 ✓' : '否 ✗')
console.log('标注栏没被挤没:', boxes.band.w > 200 ? '是 ✓' : `否 ✗ (w=${boxes.band.w})`)

// ---- 5b. 键盘快捷键：1~4 打档位、→ 切组、N 跳下一个未标 ✓ ✓
await page.evaluate(() => localStorage.removeItem('aijm_anchor50_labels_v1'))
await page.reload()
await page.waitForTimeout(300)
await page.locator('#band').focus()
await page.evaluate(() => document.getElementById('band').blur())
await page.keyboard.press('2')
await page.waitForTimeout(150)
const kbBand = await page.locator('#band').inputValue()
console.log('按 2 之后的档位:', kbBand || '(空 ✗)')
const cntAfter = await page.locator('#cnt').innerText()
console.log('按 2 之后的计数:', cntAfter)
const barW = await page.evaluate(() =>
  document.getElementById('barfill').style.width)
console.log('进度条宽度:', barW)
await page.keyboard.press('n')
await page.waitForTimeout(150)
const jumped = await page.evaluate(() => {
  const i = Number(document.getElementById('picker').value)
  return document.getElementById('picker').options[i].textContent
})
console.log('按 N 之后跳到:', jumped)
const kbBand2 = await page.locator('#band').inputValue()
console.log('跳过去那组是空的（该是空 ✓）:', kbBand2 === '' ? '是 ✓' : `否 ✗ (${kbBand2})`)
// 在输入框里打字不该触发快捷键 ✓ ✓
await page.locator('#why').click()
await page.keyboard.type('12')
const whyTxt = await page.locator('#why').inputValue()
console.log('输入框里敲 12 会不会变成档位:', whyTxt === '12' ? '不会 ✓' : `会 ✗ (${whyTxt})`)

// ---- 6. 导出的 JSON 是不是「能直接喂给指标脚本」的格式 ✓ ✓
const [download] = await Promise.all([
  page.waitForEvent('download'),
  page.evaluate(() => exportJson()),
])
const dlPath = resolve(OUT, 'exported_labels.json')
await download.saveAs(dlPath)
const exported = JSON.parse(readFileSync(dlPath, 'utf-8'))
console.log('导出文件名:', download.suggestedFilename())
console.log('导出条数:', exported.labels.length)
console.log('第一条:', JSON.stringify(exported.labels[0]))

// ---- 7. 并排截图 ✓ ✓
await page.screenshot({ path: resolve(OUT, 'label_tool_blind.png'), fullPage: false })
await page.check('#review')
await page.waitForTimeout(200)
await page.screenshot({ path: resolve(OUT, 'label_tool_review.png'), fullPage: false })

console.log('页面报错:', errors.length ? errors : '无 ✓')
await browser.close()
