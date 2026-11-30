import { expect, test, type Locator, type Page } from '@playwright/test'
import { collectConsoleErrors, expectNoConsoleErrors, login, readSeed } from './helpers'

/**
 * 报告页的三处渲染 —— **必须真浏览器** ✓ ✓
 *
 * ## 为什么这个 spec 单独一个文件 ✓ ✓
 *
 * ⚠️ **jsdom 测不出「生效了但看不见」** ✓ ✗ —— `.judge-reason` 的
 * `white-space: pre-line` 写在 SFC 的 `<style>` 里 ✓ ✓
 * → jsdom **不加载**它 ✓ ✗ → `getComputedStyle` 断言**假绿** ✓ ✗
 * → vitest 也测不了 ✓ ✗。
 *
 * → 所以这里用 Playwright 的**真浏览器** ✓ ✓
 * → 断言的是**渲染出来的行数** ✓ ✓（`Range.getClientRects()` ✓ ✓）
 * → 不是「样式写没写」✓ ✓ —— **看不到分行就算没生效** ✓ ✓。
 *
 * ## 三个档 ✓ ✓
 *
 * | 档 | 怎么跑 | 验什么 |
 * |---|---|---|
 * | `normal` | `npm run test:e2e`（默认） | 多行 reason 分行 ✓ + 没有降级标记 ✓ |
 * | `judging-fail` | `STUB_JUDGING_FAIL=1 npx playwright test e2e/report-render.spec.ts` | 降级标记看得见 ✓ + 告警**含**「已标注受影响的条目」✓ |
 * | `structuring-fail` | `STUB_STRUCTURING_FAIL=1 npx playwright test e2e/report-render.spec.ts` | **没有**逐条标记 ✓ + 告警**不含**那半句 ✓ |
 *
 * ⚠️ **失败开关默认全关** ✓ ✓ —— 不设环境变量时，桩模型跟以前一模一样 ✓ ✓
 * → 快档 e2e 与 CI 的行为**一个字都不变** ✓ ✓。
 */

/**
 * ⚠️ **这一档是「真模型」还是「桩模型」** ✓ ✓ —— 看环境变量 ✓ ✓
 *
 * → 判定阶段失败 → 判定阶段失败 → 退化成纯计算 → reason 是**单行** ✓ ✗
 * → 那一档验不了分行 ✓ ✗ → 所以跳过 ✓ ✓。
 */
const MODE: 'normal' | 'judging-fail' | 'structuring-fail' = process.env.STUB_JUDGING_FAIL
  ? 'judging-fail'
  : process.env.STUB_STRUCTURING_FAIL
    ? 'structuring-fail'
    : 'normal'

/**
 * 一份够长的 JD（后端要求 ≥ 100 字 ✓）✓ ✓
 *
 * ⚠️ **必须用桩模型那份 JD 的正文** ✓ ✓ —— 桩模型返回的固定要求里带着
 * `quote`（JD 原文引用）✓ ✓ → 后端按 quote **在 JD 里定位** ✓ ✓
 * → 定位不到 → `source_span` 为空 ✓ ✗ → 报告**不展示那一条** ✓ ✗（PRD N2「无定位不展示」）✓ ✗
 * → 结果只剩 1 条判定出现在报告里 ✓ ✗ → **降级标记只看得见一条** ✓ ✗ → 验得太弱 ✓ ✗。
 *
 * → 所以正文照抄 `backend/exp/stub_fixtures.py` 的 `JD` ✓ ✓
 * → 末尾加一行时间戳，避开 24 小时重跑窗口 ✓ ✓（那句不在任何 quote 里 ✓ ✓）。
 */
const STUB_JD_BODY =
  '负责公司核心交易系统的后端研发，工作内容包括：\n' +
  '1. 使用 Java 与 Spring Boot 开发高并发订单系统，支撑日均千万级请求；\n' +
  '2. 设计 MySQL 分库分表方案，解决单表千万级数据的写入瓶颈；\n' +
  '3. 基于 Redis 做热点缓存与分布式锁，支撑秒杀场景下的库存一致性；\n' +
  '4. 主导 Kafka 消息队列接入，实现订单与履约的异步解耦。\n\n' +
  '任职要求：\n' +
  '1. 本科及以上学历，计算机相关专业，五年以上服务端开发经验；\n' +
  '2. 必须熟练掌握 Java、JVM 调优与 Spring 生态；\n' +
  '3. 熟悉 MySQL、Redis、Kafka，有高并发系统设计经验者优先；\n' +
  '4. 熟悉 Kubernetes 与 Docker，了解 CI/CD 流程者优先；\n' +
  '5. 有大促保障、容量规划相关经验者优先。\n'

function makeJd(stamp: string): string {
  return `${STUB_JD_BODY}\n（本条用于 e2e 验收 · ${stamp}）\n`
}

/**
 * 简历 —— 照抄 `backend/exp/stub_fixtures.py` 的 `RESUME` ✓ ✓
 *
 * → 桩模型返回的证据原文出自这份简历 ✓ ✓
 * → 纯计算路径（兜底那条）按**简历正文**找信号 ✓ ✓
 * → 用别的简历会让兜底条目全是「简历未证明」✓ ✗ → 验不到什么 ✓ ✗。
 */
const RESUME =
  '张工，资深后端工程师，2024.03 - 至今，某电商平台 高级后端工程师。\n' +
  '主导订单系统的重构，使用 Java 与 Spring Boot 搭建核心下单链路，日均支撑千万级请求，P99 延迟从 320ms 降到 90ms。\n' +
  '负责 MySQL 分库分表改造，将单表 12 亿数据拆为 64 张分表，查询耗时下降 70%。\n' +
  '使用 Redis 缓存商品热点数据并引入分布式锁，秒杀场景下零超卖。\n' +
  '参与 Kafka 消息队列接入，把履约流程改为异步处理，接口响应时间下降 40%。\n' +
  '2019.06 - 2024.02，某金融科技公司 后端工程师。\n' +
  '参与支付网关开发，使用 Java 对接多家渠道接口，日处理流水 200 万笔。\n' +
  '负责 Redis 集群扩容与缓存击穿治理，通过空值缓存加互斥锁把缓存命中率从 82% 提升到 96%。\n' +
  '本科毕业于某大学 计算机科学与技术专业。\n'

/** 提交一份 JD + 简历 → 进度页 → 报告页 ✓ ✓ */
async function submitAndOpenReport(page: Page): Promise<void> {
  await page.goto('/analysis')
  await page.waitForLoadState('networkidle')
  const areas = page.locator('textarea')
  await expect(areas).toHaveCount(2)
  await areas.nth(0).fill(makeJd(new Date().toISOString()))
  await areas.nth(1).fill(RESUME)

  const submit = page.getByRole('button', { name: '开始评分' })
  await expect(submit).toBeEnabled()
  await submit.click()

  await page.waitForURL(/\/process/, { timeout: 30_000 })
  await page.waitForSelector('button:has-text("查看报告")', { timeout: 120_000 })
  await page.getByRole('button', { name: '查看报告' }).click()
  await page.waitForURL(/\/report\/\d+/, { timeout: 20_000 })
  await page.waitForLoadState('networkidle')

  // ⚠️ **`networkidle` 不等于「报告渲染完了」** ✓ ✗ —— 报告是**挂载后**才发的那次请求 ✓ ✗
  // → `networkidle` 可能**先**满足 ✓ ✗ → 后面 `count()` 拿到 0 ✓ ✗
  // → **断言「没有降级标记」会假绿** ✓ ✗（页面还没画出来，当然是 0 ✓ ✗）。
  // → 所以这里**显式等判定行出现** ✓ ✓ —— 渲染完了，「没有」才是真的没有 ✓ ✓。
  await expect(page.locator('.judge-row').first()).toBeVisible({ timeout: 30_000 })
}

/**
 * **这个元素渲染成了几行** ✓ ✓
 *
 * ⚠️ **怎么数行** ✓ ✓ —— `Range.getClientRects()` **一个行盒一个矩形** ✓ ✓
 * → 这是**浏览器实际排版**的结果 ✓ ✓
 * → 比 `getComputedStyle` 可靠 ✓ ✓（样式写了 ≠ 看得见 ✓ ✗）。
 */
async function renderedLineCount(locator: Locator): Promise<number> {
  return locator.evaluate((node) => {
    const range = document.createRange()
    range.selectNodeContents(node)
    return range.getClientRects().length
  })
}

/** 顶部那条降级告警 ✓ ✓ —— 按文案认，不靠 class 顺序 ✓ ✓ */
function degradedAlert(page: Page): Locator {
  return page.locator('.block-alert', { hasText: '本次部分结论基于规则匹配' })
}

test.describe('报告页：多行 reason 分行 + 降级标记 + 顶部告警文案', () => {
  test('多行 reason 真的分行显示（真浏览器量行盒 ✓ ✓）', async ({ page }) => {
    test.skip(
      MODE === 'judging-fail',
      '判定全失败 → 走纯计算路径 → reason 是单行的 —— 分行不在这一档验'
    )
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)
    await submitAndOpenReport(page)

    const reasons = page.locator('.judge-reason')
    await expect(reasons.first()).toBeVisible({ timeout: 20_000 })
    const total = await reasons.count()
    expect(total, '报告里一条 judge-reason 都没有').toBeGreaterThan(0)

    // ---- 找一条**文本里带换行**的 reason ✓ ✓
    let multi: Locator | null = null
    let multiText = ''
    for (let i = 0; i < total; i++) {
      const t = (await reasons.nth(i).textContent()) ?? ''
      if (t.includes('\n')) {
        multi = reasons.nth(i)
        multiText = t
        break
      }
    }
    expect(
      multi,
      '报告里一条**多行**的 judge-reason 都没有 —— 后端这次没给出带换行的 reason'
    ).not.toBeNull()

    const el = multi as Locator

    // ---- ① 样式是 pre-line ✓ ✓
    const whiteSpace = await el.evaluate((node) => getComputedStyle(node).whiteSpace)
    expect(whiteSpace, '.judge-reason 的 white-space 不是 pre-line').toBe('pre-line')

    // ---- ② **真的排成了多行** ✓ ✓ —— 这是「看得见」的那一步 ✓ ✓
    const lines = await renderedLineCount(el)
    expect(lines, '`.judge-reason` 只排成了一行 —— 换行没生效').toBeGreaterThanOrEqual(2)

    // ---- ③ 高度大于一行 ✓ ✓
    const box = await el.boundingBox()
    const lineHeight = await el.evaluate((node) => parseFloat(getComputedStyle(node).lineHeight))
    expect(box, '.judge-reason 没有 boundingBox').not.toBeNull()
    expect(
      box!.height,
      `.judge-reason 高度 ${box!.height} 不大于一行（${lineHeight}）—— 没分行`
    ).toBeGreaterThan(lineHeight * 1.5)

    // ---- ④ **换行符真的另起一行** ✓ ✓ —— 这条才是决定性的 ✓ ✓
    //
    // ⚠️ **光看「行数 ≥ 2」不够** ✓ ✗ —— 文字**太长自己折行**也是好几行 ✓ ✗
    // → 那种折行跟 `white-space` 没关系 ✓ ✗ → 证明不了 pre-line 生效了 ✓ ✗。
    //
    // → 所以看**换行符后面那个字的位置** ✓ ✓：
    //    pre-line → 它在**下一行的行首**（x ≈ 内容区左边）✓ ✓
    //    没 pre-line → 换行符被**折成空格** ✓ ✗ → 它在**上一行中间** ✓ ✗
    const afterBreak = await el.evaluate((node) => {
      const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT)
      const first = walker.nextNode() as Text | null
      if (!first) return null
      const nl = first.data.indexOf('\n')
      if (nl < 0) return null
      // 取换行符后**第一个非空白字符** ✓ ✓
      let i = nl + 1
      while (i < first.data.length && /\s/.test(first.data[i])) i++
      if (i >= first.data.length) return null
      const range = document.createRange()
      range.setStart(first, i)
      range.setEnd(first, i + 1)
      const style = getComputedStyle(node)
      const boxLeft = node.getBoundingClientRect().left
      const paddingLeft = parseFloat(style.paddingLeft || '0') || 0
      return {
        x: range.getBoundingClientRect().left,
        contentLeft: boxLeft + paddingLeft,
        char: first.data[i]
      }
    })
    expect(afterBreak, '这条 reason 里没有换行符').not.toBeNull()
    expect(
      afterBreak!.x,
      `换行符后面的字「${afterBreak!.char}」落在 x=${afterBreak!.x}，` +
      `内容区左边是 x=${afterBreak!.contentLeft} —— 换行没生效（被折成空格了）`
    ).toBeLessThan(afterBreak!.contentLeft + 5)

    console.log(
      `  ✓ 多行 reason：${lines} 行 / 高 ${box!.height}px（单行 ${lineHeight}px）` +
      ` / white-space=${whiteSpace} / 文本首行：${multiText.split('\n')[0]}`
    )
    // ⚠️ **截图落在 `test-results/`** ✓ ✓ —— 那个目录**被 gitignore** ✓ ✓
    // → 不会混进提交 ✓ ✓（提交前再扫一遍 `shots/` `.png` ✓ ✓）。
    await page.screenshot({ path: test.info().outputPath('judge-reason-multiline.png') })
    expectNoConsoleErrors(errors)
  })

  test('正常路径：没有降级标记，也没有顶部降级告警 ✓ ✓', async ({ page }) => {
    test.skip(MODE !== 'normal', '这一条只跑默认档（桩模型一切正常）')
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)
    await submitAndOpenReport(page)

    await expect(page.locator('.judge-fallback')).toHaveCount(0)
    await expect(degradedAlert(page)).toHaveCount(0)
    expectNoConsoleErrors(errors)
  })

  test('判定失败：降级标记看得见 ✓ ✓ + 告警**含**「已标注受影响的条目」✓ ✓', async ({ page }) => {
    test.skip(MODE !== 'judging-fail', '要判定阶段真的失败 —— 用 STUB_JUDGING_FAIL=1 跑')
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)
    await submitAndOpenReport(page)

    // ---- 降级标记 ✓ ✓ —— 兜底那条判定下面得有「降级」两个字 ✓ ✓
    const rows = page.locator('.judge-row')
    const rowCount = await rows.count()
    const marks = page.locator('.judge-fallback')
    await expect(marks.first()).toBeVisible({ timeout: 20_000 })
    const n = await marks.count()
    expect(n, '一条降级标记都没有 —— 后端没写 fallback_error').toBeGreaterThan(0)
    // ⚠️ **判定阶段**全失败 → **每一条**都该有标记 ✓ ✓
    expect(
      n,
      `报告里有 ${rowCount} 条判定，但只有 ${n} 条带降级标记 —— 标记漏了`
    ).toBe(rowCount)
    const markText = (await marks.first().textContent()) ?? ''
    expect(markText).toContain('降级')
    console.log(`  ✓ 降级标记 ${n} 条（判定 ${rowCount} 条），首条：${markText.trim()}`)

    // ---- 顶部告警**含**那半句 ✓ ✓
    const alert = degradedAlert(page)
    await expect(alert).toBeVisible()
    const alertText = (await alert.textContent()) ?? ''
    expect(alertText).toContain('本次部分结论基于规则匹配')
    expect(alertText, '顶部告警**没有**「已标注受影响的条目」那半句').toContain(
      '已标注受影响的条目'
    )
    console.log(`  ✓ 降级告警：${alertText.trim()}`)
    await page.screenshot({ path: test.info().outputPath('fallback-markers.png') })
    expectNoConsoleErrors(errors)
  })

  test('一条都没被标记：告警**不含**「已标注受影响的条目」✓ ✓', async ({ page }) => {
    test.skip(
      MODE !== 'structuring-fail',
      '要「降级了但一条都没被标记」—— 用 STUB_STRUCTURING_FAIL=1 跑'
    )
    const errors = collectConsoleErrors(page)
    const seed = readSeed()
    await login(page, seed)
    await submitAndOpenReport(page)

    // ---- 逐条降级标记：一条都没有 ✓ ✓
    await expect(page.locator('.judge-fallback')).toHaveCount(0)

    // ---- 告警在 ✓ ✓，但**不含**那半句 ✓ ✓
    const alert = degradedAlert(page)
    await expect(alert).toBeVisible()
    const alertText = (await alert.textContent()) ?? ''
    expect(alertText).toContain('本次部分结论基于规则匹配')
    expect(alertText, '一条都没被标记，告警却说了「已标注受影响的条目」').not.toContain(
      '已标注受影响的条目'
    )
    console.log(`  ✓ 降级告警（无标记）：${alertText.trim()}`)
    await page.screenshot({ path: test.info().outputPath('fallback-alert-no-marks.png') })
    expectNoConsoleErrors(errors)
  })
})
